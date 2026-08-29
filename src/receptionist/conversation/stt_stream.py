"""Push-driven streaming STT session (Priority #1): stream caller audio to the
provider in real time, consume interim transcripts *during* speech, and finalize
the already-streamed transcript at end-of-turn instead of retranscribing the
whole buffered audio.

One :class:`StreamingSTTSession` wraps ``STTProvider.transcribe_stream`` behind a
non-blocking push interface so ``on_media`` never blocks on STT/network. The
session persists across turns within a call: a single worker loops, feeding each
turn's audio until ``finalize`` and re-arming for the next turn. Providers whose
``transcribe_stream`` is the batch fallback (``materialize_stt_stream``) simply
buffer-and-transcribe on ``finalize`` — the exact legacy behavior, so batch is
preserved behind the same session contract.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import suppress
from typing import Any

from receptionist.logging import get_logger
from receptionist.ports.canonical import AudioChunk, TranscribeConfig, Transcript
from receptionist.ports.stt import STTProvider

logger = get_logger()

_EOF: Any = object()  # end-of-turn sentinel pushed by ``finalize``


class StreamingSTTSession:
    """One persistent streaming STT session for a call.

    Lifecycle: :meth:`feed` pushes audio (non-blocking, drops on backpressure),
    :meth:`finalize` marks end-of-turn, :meth:`await_final` blocks (bounded) for
    the turn's final transcript, :meth:`close` tears the session down. Interim
    transcripts are surfaced through an optional ``on_interim`` callback so the
    caller can feed speculation/adaptive-EoT without ever blocking ingestion.
    """

    def __init__(
        self,
        stt: STTProvider,
        cfg: TranscribeConfig,
        *,
        max_queue: int = 512,
        drop_warn_threshold: int = 50,
        on_interim: Callable[[Transcript], None] | None = None,
        on_final: Callable[[Transcript], None] | None = None,
    ) -> None:
        self._stt = stt
        self._cfg = cfg
        self._input: asyncio.Queue[bytes | Any] = asyncio.Queue(maxsize=max_queue)
        self._worker: asyncio.Task[None] | None = None
        self._closed = False
        self._seq = 0
        self._dropped_chunks = 0
        self._drop_warn_threshold = drop_warn_threshold
        self._last_warned_drops = 0
        self._on_interim = on_interim
        self._on_final = on_final
        self._latest_interim = ""
        self._final_segments: list[str] = []
        self._last_final_text = ""
        self._turn_done = asyncio.Event()
        self._turn_done.set()  # no turn in progress until the first finalize
        self._pending_reset = False
        self._failed_turns = 0
        self._last_error: str | None = None
        self._turn_failed = False

    # --- lifecycle ---

    def start(self) -> None:
        """Spawn the worker task (idempotent)."""
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._run())

    async def close(self) -> None:
        """Tear the session down (call termination / reconnect). Idempotent and
        never raises. Awaits the worker task so no task is left pending."""
        self._closed = True
        self._turn_done.set()
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await worker

    # --- ingestion (non-blocking; called from the media receive loop) ---

    def feed(self, data: bytes) -> None:
        """Push one PCM chunk. Never blocks and never raises: if the provider is
        slower than audio, chunks are dropped and counted (backpressure), so
        ingestion latency is unaffected."""
        if self._closed or not data:
            return
        # First audio of a new turn: reset the previous turn's accumulators so a
        # stale final/interim can never leak across turn boundaries.
        if self._pending_reset:
            self._latest_interim = ""
            self._final_segments = []
            self._last_final_text = ""
            self._turn_failed = False
            self._pending_reset = False
        self.start()
        try:
            self._input.put_nowait(data)
        except asyncio.QueueFull:
            self._dropped_chunks += 1
            if self._dropped_chunks - self._last_warned_drops >= self._drop_warn_threshold:
                self._last_warned_drops = self._dropped_chunks
                logger.warning("stt_stream_dropping", dropped=self._dropped_chunks)

    def finalize(self) -> None:
        """Signal end-of-turn: the provider flushes its final transcript for the
        audio streamed so far. Non-blocking. Marks the turn resolved and arms the
        cross-turn reset for the *next* turn's first audio."""
        if self._closed:
            return
        self._turn_done.clear()
        self._pending_reset = True
        try:
            self._input.put_nowait(_EOF)
        except asyncio.QueueFull:
            # Provider is far behind; drop the oldest chunk to make room for the
            # EOF marker (the tail of the utterance is more valuable than the head).
            try:
                self._input.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                self._input.put_nowait(_EOF)
            except asyncio.QueueFull:
                self._dropped_chunks += 1

    # --- consumption ---

    async def await_final(self, timeout_s: float = 2.0) -> str:
        """Await the turn's final transcript (bounded). Returns the final text,
        falling back to the latest interim when no final arrives (never an empty
        wait forever). Returns ``""`` when the turn's stream failed (so the
        caller falls back to batch) or the session is closed."""
        if self._closed:
            return ""
        try:
            await asyncio.wait_for(self._turn_done.wait(), timeout_s)
        except TimeoutError:
            pass
        if self._turn_failed:
            return ""
        return " ".join(self._final_segments) or self._latest_interim

    # --- introspection ---

    @property
    def latest_interim(self) -> str:
        return self._latest_interim

    @property
    def latest_final(self) -> str:
        return " ".join(self._final_segments)

    @property
    def dropped_chunks(self) -> int:
        return self._dropped_chunks

    @property
    def failed(self) -> bool:
        return self._failed_turns > 0

    @property
    def failed_turns(self) -> int:
        return self._failed_turns

    @property
    def last_error(self) -> str | None:
        return self._last_error

    @property
    def turn_failed(self) -> bool:
        """True when the *current* turn's stream failed (no reliable transcript)."""
        return self._turn_failed

    @property
    def closed(self) -> bool:
        return self._closed

    # --- worker ---

    async def _run(self) -> None:
        while not self._closed:
            try:
                async for tr in self._stt.transcribe_stream(self._turn_source(), self._cfg):
                    if self._closed:
                        return
                    self._handle(tr)
            except Exception as exc:  # noqa: BLE001 - degrade this turn, re-arm next
                self._failed_turns += 1
                self._last_error = str(exc)
                self._turn_failed = True
                logger.warning(
                    "stt_stream_turn_failed", error=str(exc), error_type=type(exc).__name__,
                )
            # transcribe_stream returned (or failed): this turn is resolved. Re-arm
            # for the next turn — a per-turn failure never kills the session.
            self._turn_done.set()

    async def _turn_source(self) -> AsyncIterator[AudioChunk]:
        while True:
            item = await self._input.get()
            if item is _EOF:
                return
            self._seq += 1
            yield AudioChunk(data=item, sequence=self._seq)

    def _handle(self, tr: Transcript) -> None:
        text = tr.text.strip()
        if tr.is_final:
            if text and text == self._last_final_text:
                return  # duplicate final
            if text:
                self._last_final_text = text
                self._final_segments.append(text)
            if self._on_final is not None:
                self._on_final(tr)
            self._turn_done.set()
        elif text:
            self._latest_interim = text
            if self._on_interim is not None:
                self._on_interim(tr)
