"""Deepgram streaming STT adapter (doc §20, Phase 14 P2): native WebSocket with interim results.

Unlike ``DeepgramAdapter`` (one-shot REST), this adapter opens a streaming socket
(``wss://api.deepgram.com/v1/listen``), sends PCM chunks as they arrive, and yields partial
``Transcript`` events (``is_final``) — the partials that feed speculation and adaptive
endpointing. ``TransportCapabilities(streaming_stt=True)``.

The socket is **finalize-driven**: it stays open until the caller exhausts the audio stream
(sending ``CloseStream``), at which point Deepgram flushes the utterance's final result. This
lets one ``StreamingSTTSession`` stream audio *during* speech and finalize at end-of-turn
without retranscribing the buffer. Interim results feed speculation; ``is_final`` results
close the current utterance.

Resilience (rule 9): a circuit breaker gates the socket, connection setup has a timeout and a
bounded retry budget with backoff, and an app-level ``KeepAlive`` ping keeps an idle socket
alive between turns. Mid-stream drops surface as ``ProviderUnavailableError`` so the session
falls back to batch and re-arms streaming on the next turn (audio is never replayed).

The batch ``transcribe`` is kept as the capability-detected fallback. The streaming protocol is
implemented against Deepgram's documented socket contract; it must be verified against a live
key before claiming production readiness (see ``docs/features/latency-streaming-pipeline.md``).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any

from websockets.exceptions import ConnectionClosed

from receptionist.adapters.stt.deepgram import DeepgramAdapter
from receptionist.infrastructure.http import CircuitBreaker
from receptionist.ports.canonical import (
    AudioChunk,
    ProviderUnavailableError,
    TranscribeConfig,
    Transcript,
    TransportCapabilities,
)

_BASE = "wss://api.deepgram.com/v1/listen"


class DeepgramStreamingAdapter:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "nova-3",
        sample_rate: int = 16000,
        connect_retries: int = 3,
        connect_timeout_s: float = 10.0,
        retry_backoff_s: float = 0.5,
        keepalive_interval_s: float = 5.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._sample_rate = sample_rate
        self._connect_retries = max(1, connect_retries)
        self._connect_timeout_s = connect_timeout_s
        self._retry_backoff_s = retry_backoff_s
        self._keepalive_interval_s = keepalive_interval_s
        self._breaker = CircuitBreaker()

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_stt=True)

    @property
    def sample_rate(self) -> int:
        """Declared input sample rate (Hz) the socket is configured for; the live
        path resamples negotiated telephony audio to this rate before feeding."""
        return self._sample_rate

    def _build_url(self, cfg: TranscribeConfig) -> str:
        params = [
            f"model={cfg.model or self._model}",
            "encoding=linear16",
            f"sample_rate={self._sample_rate}",
            "interim_results=true",
            "punctuate=true",
        ]
        if cfg.languages:
            params.append(f"language={cfg.languages[0]}")
        return _BASE + "?" + "&".join(params)

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        """Batch fallback (one-shot REST) — kept for capability-detected degradation."""
        return await DeepgramAdapter(api_key=self._api_key, model=self._model).transcribe(audio, cfg)

    async def transcribe_stream(
        self, audio: AsyncIterator[AudioChunk], cfg: TranscribeConfig
    ) -> AsyncIterator[Transcript]:
        import websockets

        if self._breaker.open:
            raise ProviderUnavailableError("deepgram streaming circuit is open")

        url = self._build_url(cfg)
        last_exc: OSError | None = None
        for attempt in range(self._connect_retries):
            streamed = False
            try:
                async with websockets.connect(
                    url,
                    additional_headers=[("Authorization", f"Token {self._api_key}")],
                    open_timeout=self._connect_timeout_s,
                ) as ws:
                    streamed = True
                    sender = asyncio.create_task(self._send_audio(ws, audio))
                    keepalive = asyncio.create_task(self._keepalive(ws))
                    try:
                        async for raw in ws:
                            transcript = self._parse(raw, cfg)
                            if transcript is not None:
                                yield transcript
                            # Finalize-driven: do NOT break on ``speech_final``. The
                            # caller ends the utterance by exhausting the audio stream
                            # (``finalize`` → ``CloseStream``), which flushes Deepgram's
                            # final result. ``speech_final`` results are still yielded
                            # (and marked final) but the socket stays open for the next
                            # utterance.
                        self._breaker.on_success()
                    finally:
                        sender.cancel()
                        keepalive.cancel()
                        with suppress(asyncio.CancelledError):
                            await sender
                        with suppress(asyncio.CancelledError):
                            await keepalive
                return
            except ConnectionClosed as exc:
                self._breaker.on_failure()
                raise ProviderUnavailableError(f"deepgram streaming error: {exc}") from exc
            except OSError as exc:
                self._breaker.on_failure()
                if streamed or attempt + 1 >= self._connect_retries:
                    raise ProviderUnavailableError(f"deepgram streaming error: {exc}") from exc
                last_exc = exc
                await asyncio.sleep(self._retry_backoff_s * (2 ** attempt))
        raise ProviderUnavailableError(f"deepgram connect failed: {last_exc}") from last_exc

    async def _send_audio(self, ws: Any, audio: AsyncIterator[AudioChunk]) -> None:
        async for chunk in audio:
            await ws.send(chunk.data)
        await ws.send(json.dumps({"type": "CloseStream"}))

    async def _keepalive(self, ws: Any) -> None:
        """App-level keepalive so an idle socket stays open between turns."""
        while True:
            await asyncio.sleep(self._keepalive_interval_s)
            try:
                await ws.send(json.dumps({"type": "KeepAlive"}))
            except Exception:  # noqa: BLE001 - socket closed; stop pinging
                return

    @staticmethod
    def _parse(raw: Any, cfg: TranscribeConfig) -> Transcript | None:
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        if data.get("type") != "Results":
            return None
        channel = data.get("channel") or {}
        alternatives = channel.get("alternatives") or []
        if not alternatives:
            return None
        text = str(alternatives[0].get("transcript") or "")
        return Transcript(
            text=text,
            is_final=bool(data.get("is_final")),
            language=cfg.languages[0] if cfg.languages else None,
        )
