"""Route-level test: the full ``/agentstream`` WebSocket handler, driven with a
fake WebSocket and a fake streaming STT (no real provider or DB — tenant
resolution is stubbed). Verifies the streaming path end-to-end: audio is
streamed during speech, the final is used instead of batch retranscription, and
the session is closed on teardown."""

from __future__ import annotations

import asyncio
import base64
import json
import struct
from typing import Any

import pytest

from receptionist.conversation.agent import ConversationAgent
from receptionist.ports.canonical import (
    LLMTurnRequest,
    LLMTurnResult,
    SynthesizedAudio,
    TranscribeConfig,
    Transcript,
    TransportCapabilities,
    VoiceSpec,
)


class _StubLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text="Namaste")

    def stream_turn(self, req: LLMTurnRequest):
        from receptionist.ports.llm import materialize_stream

        return materialize_stream(self.complete_turn, req)


class _StubTTS:
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        return SynthesizedAudio(audio=b"\x00\x00" * 400, format="raw", sample_rate=16000)

    def synthesize_stream(self, text, voice):
        from receptionist.ports.tts import materialize_tts_stream

        return materialize_tts_stream(self.synthesize, text, voice)


class _RecordingStreamingSTT:
    capabilities = TransportCapabilities(streaming_stt=True)
    sample_rate = 16000

    def __init__(self) -> None:
        self.batch_calls = 0
        self.fed: list[bytes] = []

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        self.batch_calls += 1
        return Transcript(text="batch", is_final=True)

    async def transcribe_stream(self, audio, cfg):
        async for chunk in audio:
            self.fed.append(chunk.data)
        yield Transcript(text="hello", is_final=True, language=cfg.languages[0])


class _FakeWebSocket:
    def __init__(self) -> None:
        self.query_params = {"token": "test-token"}
        self.client = None
        self.accepted = False
        self.closed: int | None = None
        self.sent: list[str] = []
        self._inbox: asyncio.Queue[str] = asyncio.Queue()

    async def accept(self) -> None:
        self.accepted = True

    async def receive_text(self) -> str:
        return await self._inbox.get()

    async def send_text(self, data: str) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = code


def _voice_chunk() -> bytes:
    return struct.pack("<320h", *([3000] * 320))


def _silence_chunk() -> bytes:
    return b"\x00\x00" * 320


def _media_event(payload: bytes) -> str:
    return json.dumps({"event": "media", "media": {"payload": base64.b64encode(payload).decode()}})


@pytest.mark.asyncio
async def test_agentstream_route_uses_streaming_stt(monkeypatch):
    from receptionist.api.routes import agentstream as route

    stt = _RecordingStreamingSTT()

    async def _resolve_none(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(route, "_agentstream_authorized", lambda s, e: True)
    monkeypatch.setattr(route, "build_agent", lambda s: ConversationAgent(_StubLLM()))
    monkeypatch.setattr(route, "build_stt_provider", lambda s: stt)
    monkeypatch.setattr(route, "build_tts_provider", lambda s: _StubTTS())
    monkeypatch.setattr(route, "_resolve_tenant_and_setup", _resolve_none)

    ws = _FakeWebSocket()
    task = asyncio.create_task(route.agentstream_ws(ws))  # type: ignore[attr-defined]

    await ws._inbox.put(json.dumps({
        "event": "start",
        "start": {"stream_sid": "S1", "media_format": {"sample_rate": 16000},
                  "to": "+911234567890", "from": "+919999999999"},
    }))
    await ws._inbox.put(_media_event(_voice_chunk()))
    for _ in range(30):
        await ws._inbox.put(_media_event(_silence_chunk()))

    # Wait for the turn worker to produce an outbound reply.
    reply_sent = False
    for _ in range(200):
        if any(ev for ev in ws.sent if json.loads(ev).get("event") == "media"):
            reply_sent = True
            break
        await asyncio.sleep(0.01)
    assert reply_sent, "no outbound media received"

    await ws._inbox.put(json.dumps({"event": "stop", "stop": {"reason": "test"}}))
    await asyncio.wait_for(task, timeout=5)

    assert stt.batch_calls == 0, "streaming STT must avoid batch retranscription"
    assert stt.fed, "audio must have been streamed during speech"
    assert ws.closed is None  # graceful stop, not a close frame
