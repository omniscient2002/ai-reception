"""Unit tests for the Deepgram streaming STT adapter (Phase 14 P2)."""

from __future__ import annotations

import asyncio
import json
from contextlib import suppress

import pytest
from websockets.exceptions import ConnectionClosed

from receptionist.adapters.stt.deepgram_streaming import DeepgramStreamingAdapter
from receptionist.ports.canonical import (
    AudioChunk,
    ProviderUnavailableError,
    TranscribeConfig,
    Transcript,
)


async def _chunks(*parts: bytes):
    for i, p in enumerate(parts):
        yield AudioChunk(data=p, sequence=i)


class _FakeWS:
    def __init__(self, messages: list[str]) -> None:
        self._messages = list(messages)
        self.sent: list[object] = []

    async def __aenter__(self) -> _FakeWS:
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    def __aiter__(self) -> _FakeWS:
        return self

    async def __anext__(self) -> str:
        if not self._messages:
            raise StopAsyncIteration
        return self._messages.pop(0)

    async def send(self, data: object) -> None:
        self.sent.append(data)


class _DropAfterWS(_FakeWS):
    """Yields its messages then raises ConnectionClosed (mid-stream drop)."""

    async def __anext__(self) -> str:
        if not self._messages:
            raise ConnectionClosed(None, None)
        return self._messages.pop(0)


def test_build_url_includes_streaming_params():
    adapter = DeepgramStreamingAdapter(api_key="k", model="nova-3", sample_rate=16000)
    url = adapter._build_url(TranscribeConfig(languages=["te-IN"]))
    assert url.startswith("wss://api.deepgram.com/v1/listen?")
    assert "model=nova-3" in url
    assert "encoding=linear16" in url
    assert "interim_results=true" in url
    assert "language=te-IN" in url


def test_parse_interim_and_final():
    cfg = TranscribeConfig(languages=["en-IN"])
    interim = json.dumps({
        "type": "Results", "is_final": False, "speech_final": False,
        "channel": {"alternatives": [{"transcript": "namaste"}]},
    })
    final = json.dumps({
        "type": "Results", "is_final": True, "speech_final": True,
        "channel": {"alternatives": [{"transcript": "namaste doctor"}]},
    })
    assert DeepgramStreamingAdapter._parse(interim, cfg) == Transcript(text="namaste", is_final=False, language="en-IN")
    assert DeepgramStreamingAdapter._parse(final, cfg) == Transcript(text="namaste doctor", is_final=True, language="en-IN")
    assert DeepgramStreamingAdapter._parse(json.dumps({"type": "Metadata"}), cfg) is None
    assert DeepgramStreamingAdapter._parse("not-json", cfg) is None


@pytest.mark.asyncio
async def test_transcribe_stream_yields_partials_until_audio_exhausted(monkeypatch):
    import websockets

    ws = _FakeWS([
        json.dumps({"type": "Metadata"}),
        json.dumps({"type": "Results", "is_final": False, "speech_final": False,
                    "channel": {"alternatives": [{"transcript": "hello"}]}}),
        json.dumps({"type": "Results", "is_final": True, "speech_final": True,
                    "channel": {"alternatives": [{"transcript": "hello world"}]}}),
    ])

    monkeypatch.setattr(websockets, "connect", lambda url, **kwargs: ws)

    adapter = DeepgramStreamingAdapter(api_key="k")
    results = [t async for t in adapter.transcribe_stream(_chunks(b"a", b"b"), TranscribeConfig())]

    assert [r.text for r in results] == ["hello", "hello world"]
    assert [r.is_final for r in results] == [False, True]


@pytest.mark.asyncio
async def test_transcribe_stream_is_finalize_driven_not_speech_final(monkeypatch):
    """A ``speech_final`` result must NOT close the stream: the caller drives
    finalization by exhausting the audio source (CloseStream)."""
    import websockets

    ws = _FakeWS([
        json.dumps({"type": "Results", "is_final": True, "speech_final": True,
                    "channel": {"alternatives": [{"transcript": "first"}]}}),
        json.dumps({"type": "Results", "is_final": False, "speech_final": False,
                    "channel": {"alternatives": [{"transcript": "first and"}]}}),
        json.dumps({"type": "Results", "is_final": True, "speech_final": True,
                    "channel": {"alternatives": [{"transcript": "first and second"}]}}),
    ])

    monkeypatch.setattr(websockets, "connect", lambda url, **kwargs: ws)

    adapter = DeepgramStreamingAdapter(api_key="k")
    results = [t async for t in adapter.transcribe_stream(_chunks(b"a"), TranscribeConfig())]

    assert [r.text for r in results] == ["first", "first and", "first and second"]


@pytest.mark.asyncio
async def test_send_audio_sends_chunks_then_close_stream():
    adapter = DeepgramStreamingAdapter(api_key="k")
    ws = _FakeWS([])
    await adapter._send_audio(ws, _chunks(b"a", b"b"))
    assert ws.sent == [b"a", b"b", json.dumps({"type": "CloseStream"})]


@pytest.mark.asyncio
async def test_connect_retries_with_backoff(monkeypatch):
    """Connection failure before any audio is streamed retries (bounded), then
    succeeds."""
    import websockets

    calls = {"n": 0}

    def flaky_connect(url, **kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise OSError("connection refused")
        return _FakeWS([
            json.dumps({"type": "Results", "is_final": True, "speech_final": True,
                        "channel": {"alternatives": [{"transcript": "ok"}]}}),
        ])

    monkeypatch.setattr(websockets, "connect", flaky_connect)

    adapter = DeepgramStreamingAdapter(api_key="k", connect_retries=3, retry_backoff_s=0.0)
    results = [t async for t in adapter.transcribe_stream(_chunks(b"a"), TranscribeConfig())]

    assert calls["n"] == 3
    assert [r.text for r in results] == ["ok"]


@pytest.mark.asyncio
async def test_connect_retries_exhausted_raises_unavailable(monkeypatch):
    import websockets

    monkeypatch.setattr(
        websockets, "connect",
        lambda url, **kwargs: (_ for _ in ()).throw(OSError("refused")),
    )
    adapter = DeepgramStreamingAdapter(api_key="k", connect_retries=2, retry_backoff_s=0.0)

    with pytest.raises(ProviderUnavailableError):
        [t async for t in adapter.transcribe_stream(_chunks(b"a"), TranscribeConfig())]


@pytest.mark.asyncio
async def test_keepalive_sends_periodic_pings():
    adapter = DeepgramStreamingAdapter(api_key="k", keepalive_interval_s=0.01)
    ws = _FakeWS([])
    task = asyncio.ensure_future(adapter._keepalive(ws))
    await asyncio.sleep(0.05)
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task
    assert any(json.loads(m) == {"type": "KeepAlive"} for m in ws.sent if isinstance(m, str))


@pytest.mark.asyncio
async def test_midstream_drop_raises_unavailable(monkeypatch):
    """A socket drop mid-utterance surfaces as ProviderUnavailableError (never a
    crash); the session falls back to batch and re-arms next turn."""
    import websockets

    ws = _DropAfterWS([
        json.dumps({"type": "Results", "is_final": False, "speech_final": False,
                    "channel": {"alternatives": [{"transcript": "hel"}]}}),
    ])
    monkeypatch.setattr(websockets, "connect", lambda url, **kwargs: ws)

    adapter = DeepgramStreamingAdapter(api_key="k", connect_retries=1)
    with pytest.raises(ProviderUnavailableError):
        [t async for t in adapter.transcribe_stream(_chunks(b"a"), TranscribeConfig())]
