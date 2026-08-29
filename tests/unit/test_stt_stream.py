"""Unit tests for StreamingSTTSession (Priority #1): push-driven streaming STT
behind a non-blocking feed, with finalize-driven turn completion, batch fallback,
backpressure, and failure degradation."""

from __future__ import annotations

import asyncio

import pytest

from receptionist.conversation.stt_stream import StreamingSTTSession
from receptionist.ports.canonical import TranscribeConfig, Transcript, TransportCapabilities
from receptionist.ports.stt import materialize_stt_stream


class _StreamingSTT:
    capabilities = TransportCapabilities(streaming_stt=True)

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        raise AssertionError("batch path must not be used")

    async def transcribe_stream(self, audio, cfg):
        collected: list[bytes] = []
        async for chunk in audio:
            collected.append(chunk.data)
            text = b"".join(collected).decode()
            yield Transcript(text=text, is_final=False, language=cfg.languages[0])
        yield Transcript(text=b"".join(collected).decode(), is_final=True, language=cfg.languages[0])


class _BatchSTT:
    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        return Transcript(text=audio.decode(), is_final=True)

    def transcribe_stream(self, audio, cfg):
        return materialize_stt_stream(self.transcribe, audio, cfg)


class _InterimOnlySTT:
    """Yields interims but never a final; blocks forever on end-of-turn."""

    async def transcribe_stream(self, audio, cfg):
        async for chunk in audio:
            yield Transcript(text=chunk.data.decode(), is_final=False)
        await asyncio.Event().wait()
        yield Transcript(text="never", is_final=True)  # pragma: no cover - unreachable


class _FailingSTT:
    async def transcribe_stream(self, audio, cfg):
        async for _ in audio:  # pragma: no cover
            pass
        raise RuntimeError("provider stream failed")
        yield  # pragma: no cover


class _BlockingSTT:
    async def transcribe_stream(self, audio, cfg):
        await asyncio.Event().wait()
        yield  # pragma: no cover - unreachable


class _FinalThenSilentSTT:
    """Yields a final for the first turn, then silence (no final, no interim)."""

    def __init__(self) -> None:
        self.turns = 0

    async def transcribe_stream(self, audio, cfg):
        self.turns += 1
        async for _ in audio:
            pass
        if self.turns == 1:
            yield Transcript(text="one", is_final=True)
        # subsequent turns yield nothing


class _DuplicateFinalSTT:
    async def transcribe_stream(self, audio, cfg):
        async for _ in audio:
            pass
        yield Transcript(text="hello", is_final=True)
        yield Transcript(text="hello", is_final=True)  # duplicate final


class _FlakyThenOKSTT:
    """Fails the first turn's stream, then recovers."""

    def __init__(self) -> None:
        self.turns = 0

    async def transcribe_stream(self, audio, cfg):
        self.turns += 1
        async for _ in audio:
            pass
        if self.turns == 1:
            raise RuntimeError("provider stream failed")
        yield Transcript(text="recovered", is_final=True)


class _SegmentedFinalSTT:
    """Emits multiple final segments per turn (Deepgram's actual behavior)."""

    async def transcribe_stream(self, audio, cfg):
        async for _ in audio:
            pass
        yield Transcript(text="Namaste.", is_final=True)
        yield Transcript(text="I would like to book an appointment tomorrow,", is_final=True)
        yield Transcript(text="at ten in the morning.", is_final=True)


@pytest.mark.asyncio
async def test_streaming_session_interim_and_final():
    interims: list[str] = []
    session = StreamingSTTSession(
        _StreamingSTT(), TranscribeConfig(languages=["en-IN"]),
        on_interim=lambda tr: interims.append(tr.text),
    )
    session.start()
    session.feed(b"hello")
    session.feed(b" world")
    await asyncio.sleep(0)
    assert session.latest_interim == "hello world"

    session.finalize()
    final = await session.await_final(timeout_s=1.0)
    assert final == "hello world"
    assert interims == ["hello", "hello world"]
    await session.close()


@pytest.mark.asyncio
async def test_streaming_session_persists_across_turns():
    session = StreamingSTTSession(_StreamingSTT(), TranscribeConfig(languages=["en-IN"]))
    session.start()
    session.feed(b"one")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == "one"

    session.feed(b"two")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == "two"
    await session.close()


@pytest.mark.asyncio
async def test_batch_fallback_buffers_and_finalizes():
    session = StreamingSTTSession(_BatchSTT(), TranscribeConfig(languages=["en-IN"]))
    session.start()
    session.feed(b"hello")
    session.feed(b" world")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == "hello world"
    await session.close()


@pytest.mark.asyncio
async def test_await_final_falls_back_to_interim_on_timeout():
    session = StreamingSTTSession(_InterimOnlySTT(), TranscribeConfig())
    session.start()
    session.feed(b"partial")
    await asyncio.sleep(0)
    session.finalize()
    assert await session.await_final(timeout_s=0.05) == "partial"
    await session.close()


@pytest.mark.asyncio
async def test_provider_failure_degrades_and_reports_failed():
    session = StreamingSTTSession(_FailingSTT(), TranscribeConfig())
    session.start()
    session.feed(b"x")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == ""
    assert session.failed is True
    await session.close()


@pytest.mark.asyncio
async def test_feed_is_non_blocking_and_drops_on_backpressure():
    session = StreamingSTTSession(_BlockingSTT(), TranscribeConfig(), max_queue=1)
    # No awaits between feeds: the worker never runs, so the bounded queue fills
    # and later chunks are dropped instead of blocking the caller.
    session.feed(b"a")
    session.feed(b"b")
    session.feed(b"c")
    assert session.dropped_chunks == 2
    await session.close()


@pytest.mark.asyncio
async def test_stale_final_does_not_leak_across_turns():
    """A turn that produces no transcript must not return the previous turn's
    final (cross-turn staleness regression)."""
    session = StreamingSTTSession(_FinalThenSilentSTT(), TranscribeConfig())
    session.start()
    session.feed(b"a")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == "one"

    session.feed(b"b")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == ""  # not "one"
    await session.close()


@pytest.mark.asyncio
async def test_close_awaits_worker_task():
    session = StreamingSTTSession(_StreamingSTT(), TranscribeConfig())
    session.start()
    worker = session._worker
    assert worker is not None and not worker.done()

    await session.close()
    assert session.closed is True
    assert session._worker is None
    assert worker.done()  # cancelled and awaited — no pending task leak


@pytest.mark.asyncio
async def test_duplicate_final_is_deduplicated():
    finals: list[str] = []
    session = StreamingSTTSession(
        _DuplicateFinalSTT(), TranscribeConfig(), on_final=lambda tr: finals.append(tr.text),
    )
    session.start()
    session.feed(b"a")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == "hello"
    assert finals == ["hello"]  # duplicate final not re-emitted
    await session.close()


@pytest.mark.asyncio
async def test_session_recovers_after_turn_failure():
    """A per-turn stream failure degrades to empty (batch fallback) but the
    session re-arms and recovers on the next turn (reconnect)."""
    session = StreamingSTTSession(_FlakyThenOKSTT(), TranscribeConfig())
    session.start()
    session.feed(b"a")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == ""  # turn 1 failed
    assert session.failed_turns == 1

    session.feed(b"b")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == "recovered"  # recovered
    await session.close()


@pytest.mark.asyncio
async def test_final_segments_are_accumulated():
    """Deepgram finalizes each utterance segment; the turn transcript is the
    concatenation of all final segments, not just the last one."""
    session = StreamingSTTSession(_SegmentedFinalSTT(), TranscribeConfig())
    session.start()
    session.feed(b"a")
    session.finalize()
    assert await session.await_final(timeout_s=1.0) == (
        "Namaste. I would like to book an appointment tomorrow, at ten in the morning."
    )
    await session.close()
