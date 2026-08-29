"""Unit tests for the Sarvam Realtime STT adapter."""

from __future__ import annotations

import json

import pytest

from receptionist.adapters.stt.sarvam_realtime import SarvamRealtimeAdapter
from receptionist.ports.canonical import AudioChunk, TranscribeConfig, Transcript, TransportCapabilities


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


def test_capabilities_streaming_stt():
    assert SarvamRealtimeAdapter(api_key="k").capabilities == TransportCapabilities(streaming_stt=True)


def test_build_url():
    adapter = SarvamRealtimeAdapter(api_key="k", stream_type="fast")
    url = adapter._build_url(TranscribeConfig(languages=["te-IN"]))
    assert url.startswith("wss://api.sarvam.ai/speech-to-text-realtime/ws?")
    assert "language_code=te-IN" in url
    assert "stream_type=fast" in url
    assert "model=saaras:v3-realtime" in url


def test_parse_partial_and_final():
    adapter = SarvamRealtimeAdapter(api_key="k")
    partial = json.dumps({"event": "transcript.partial", "text": "What are your"})
    final = json.dumps({"event": "transcript.final", "text": "What are your opening hours?"})
    begin = json.dumps({"event": "session.begin"})
    assert adapter._parse(partial, "en-IN") == Transcript(text="What are your", is_final=False, language="en-IN")
    assert adapter._parse(final, "en-IN") == Transcript(text="What are your opening hours?", is_final=True, language="en-IN")
    assert adapter._parse(begin, "en-IN") is None
    assert adapter._parse("not-json", "en-IN") is None


@pytest.mark.asyncio
async def test_transcribe_stream_yields_partials_and_final(monkeypatch):
    import websockets

    ws = _FakeWS([
        json.dumps({"event": "session.begin"}),
        json.dumps({"event": "transcript.partial", "text": "What"}),
        json.dumps({"event": "transcript.partial", "text": "What are your"}),
        json.dumps({"event": "transcript.final", "text": "What are your opening hours?"}),
        json.dumps({"event": "session.end"}),
    ])
    monkeypatch.setattr(websockets, "connect", lambda url, **kwargs: ws)

    adapter = SarvamRealtimeAdapter(api_key="k")
    results = [t async for t in adapter.transcribe_stream(_chunks(b"a", b"b"), TranscribeConfig())]

    assert [r.text for r in results] == ["What", "What are your", "What are your opening hours?"]
    assert [r.is_final for r in results] == [False, False, True]


@pytest.mark.asyncio
async def test_send_audio_base64_and_end():
    adapter = SarvamRealtimeAdapter(api_key="k")
    ws = _FakeWS([])
    await adapter._send_audio(ws, _chunks(b"a", b"b"))
    sent = [json.loads(m) for m in ws.sent]
    assert sent[0]["event"] == "audio_input"
    assert sent[-1]["event"] == "end"
