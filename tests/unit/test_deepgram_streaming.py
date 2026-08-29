"""Unit tests for the Deepgram streaming STT adapter (Phase 14 P2)."""

from __future__ import annotations

import json

import pytest

from receptionist.adapters.stt.deepgram_streaming import DeepgramStreamingAdapter
from receptionist.ports.canonical import AudioChunk, TranscribeConfig, Transcript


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
async def test_transcribe_stream_yields_partials_and_stops_on_speech_final(monkeypatch):
    import websockets

    ws = _FakeWS([
        json.dumps({"type": "Metadata"}),
        json.dumps({"type": "Results", "is_final": False, "speech_final": False,
                    "channel": {"alternatives": [{"transcript": "hello"}]}}),
        json.dumps({"type": "Results", "is_final": True, "speech_final": True,
                    "channel": {"alternatives": [{"transcript": "hello world"}]}}),
    ])

    monkeypatch.setattr(websockets, "connect", lambda url, additional_headers=None: ws)

    adapter = DeepgramStreamingAdapter(api_key="k")
    results = [t async for t in adapter.transcribe_stream(_chunks(b"a", b"b"), TranscribeConfig())]

    assert [r.text for r in results] == ["hello", "hello world"]
    assert [r.is_final for r in results] == [False, True]


@pytest.mark.asyncio
async def test_send_audio_sends_chunks_then_close_stream():
    adapter = DeepgramStreamingAdapter(api_key="k")
    ws = _FakeWS([])
    await adapter._send_audio(ws, _chunks(b"a", b"b"))
    assert ws.sent == [b"a", b"b", json.dumps({"type": "CloseStream"})]
