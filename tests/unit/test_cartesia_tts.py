"""Unit tests for the Cartesia streaming TTS adapter (Phase 14)."""

from __future__ import annotations

import base64
import json

import httpx
import pytest
import respx

from receptionist.adapters.tts.cartesia import CartesiaTTSAdapter
from receptionist.ports.canonical import TransportCapabilities, VoiceSpec


async def _text(*parts: str):
    for p in parts:
        yield p


class _FakeWS:
    def __init__(self, audio: bytes = b"pcm") -> None:
        self.sent: list[dict] = []
        self._pending: list[str] = []
        self._audio = audio

    async def send(self, data: str) -> None:
        self.sent.append(json.loads(data))
        self._pending.append(json.dumps({"type": "chunk", "data": base64.b64encode(self._audio).decode(), "done": False}))
        self._pending.append(json.dumps({"type": "done", "status_code": 200, "done": True}))

    async def __aenter__(self) -> _FakeWS:
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    def __aiter__(self) -> _FakeWS:
        return self

    async def __anext__(self) -> str:
        if not self._pending:
            raise StopAsyncIteration
        return self._pending.pop(0)


@pytest.mark.asyncio
async def test_synthesize_batch_rest():
    with respx.mock as mock:
        mock.post("https://api.cartesia.ai/tts/bytes").mock(
            return_value=httpx.Response(200, content=b"wav-bytes", headers={"content-type": "audio/wav"})
        )
        result = await CartesiaTTSAdapter(api_key="k").synthesize("namaste", VoiceSpec(language="en-IN"))
    assert result.audio == b"wav-bytes"
    assert result.format == "wav"


@pytest.mark.asyncio
async def test_synthesize_stream_yields_raw_pcm(monkeypatch):
    import websockets

    ws = _FakeWS()
    monkeypatch.setattr(websockets, "connect", lambda url, open_timeout=None: ws)

    adapter = CartesiaTTSAdapter(api_key="k")
    results = [a async for a in adapter.synthesize_stream(_text("Namaste.", "Goodbye."), VoiceSpec(language="en-IN"))]

    assert [r.audio for r in results] == [b"pcm", b"pcm"]
    assert all(r.format == "raw" for r in results)
    assert all(r.sample_rate == 16000 for r in results)
    # two sentences → two input messages, each carrying transcript + output_format
    assert [m["transcript"] for m in ws.sent] == ["Namaste.", "Goodbye."]
    assert ws.sent[0]["output_format"]["encoding"] == "pcm_s16le"


def test_capabilities_streaming_tts_true():
    assert CartesiaTTSAdapter(api_key="k").capabilities == TransportCapabilities(streaming_tts=True)
