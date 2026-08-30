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
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr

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
    for _ in range(50):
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


def _fake_settings(token: str | None) -> SimpleNamespace:
    return SimpleNamespace(
        agentstream_token=SecretStr(token) if token else None,
        ist_tz="Asia/Kolkata",
        livekit_language="en-IN",
        voice_silence_ms=700,
        voice_adaptive_floor_ms=400.0,
    )


class _NoTokenWebSocket(_FakeWebSocket):
    def __init__(self) -> None:
        super().__init__()
        self.query_params: dict[str, str] = {}


@pytest.mark.asyncio
async def test_agentstream_route_auth_via_custom_parameters(monkeypatch):
    from receptionist.api.routes import agentstream as route

    resolved: list[bool] = []

    async def _resolve(*a: Any, **k: Any) -> None:
        resolved.append(True)
        return None

    monkeypatch.setattr(route, "get_settings", lambda: _fake_settings("right"))
    monkeypatch.setattr(route, "build_agent", lambda s: ConversationAgent(_StubLLM()))
    monkeypatch.setattr(route, "build_stt_provider", lambda s: _RecordingStreamingSTT())
    monkeypatch.setattr(route, "build_stt_fallback_provider", lambda s: None)
    monkeypatch.setattr(route, "build_tts_provider", lambda s: _StubTTS())
    monkeypatch.setattr(route, "_resolve_tenant_and_setup", _resolve)

    # No query token: the secret arrives in start.custom_parameters (Exotel Voicebot
    # applet strips the query string and re-delivers it there).
    ws = _NoTokenWebSocket()
    task = asyncio.create_task(route.agentstream_ws(ws))  # type: ignore[attr-defined]
    await ws._inbox.put(json.dumps({
        "event": "start",
        "start": {"stream_sid": "S1", "media_format": {"sample_rate": 16000},
                  "to": "+911234567890", "from": "+919999999999",
                  "custom_parameters": {"token": "right"}},
    }))
    for _ in range(50):
        if resolved:
            break
        await asyncio.sleep(0.01)
    assert resolved, "tenant resolution must run after custom_parameters auth"
    assert ws.closed is None

    await ws._inbox.put(json.dumps({"event": "stop", "stop": {"reason": "test"}}))
    await asyncio.wait_for(task, timeout=5)


@pytest.mark.asyncio
async def test_agentstream_route_rejects_bad_custom_parameters(monkeypatch):
    from receptionist.api.routes import agentstream as route

    monkeypatch.setattr(route, "get_settings", lambda: _fake_settings("right"))
    monkeypatch.setattr(route, "build_agent", lambda s: ConversationAgent(_StubLLM()))
    monkeypatch.setattr(route, "build_stt_provider", lambda s: _RecordingStreamingSTT())
    monkeypatch.setattr(route, "build_stt_fallback_provider", lambda s: None)
    monkeypatch.setattr(route, "build_tts_provider", lambda s: _StubTTS())
    monkeypatch.setattr(route, "_resolve_tenant_and_setup", lambda *a, **k: None)

    ws = _NoTokenWebSocket()
    task = asyncio.create_task(route.agentstream_ws(ws))  # type: ignore[attr-defined]
    await ws._inbox.put(json.dumps({
        "event": "start",
        "start": {"stream_sid": "S1", "media_format": {"sample_rate": 16000},
                  "to": "+911234567890", "from": "+919999999999",
                  "custom_parameters": {"token": "wrong"}},
    }))
    await asyncio.wait_for(task, timeout=5)
    assert ws.closed == 1008, "bad custom_parameters token must fail closed"


@pytest.mark.asyncio
async def test_agentstream_route_sends_greeting(monkeypatch):
    from receptionist.api.routes import agentstream as route
    from receptionist.conversation.template_cache import ResponseTemplateCache

    templates = ResponseTemplateCache()
    templates.put(tenant_id="t1", key="general_inquiry", version=1,
                  text="Namaste! Thanks for calling.")

    async def _resolve(*a: Any, **k: Any):
        return None, None, "t1", templates

    monkeypatch.setattr(route, "get_settings", lambda: _fake_settings("right"))
    monkeypatch.setattr(route, "_agentstream_authorized", lambda s, e: True)
    monkeypatch.setattr(route, "build_agent", lambda s: ConversationAgent(_StubLLM()))
    monkeypatch.setattr(route, "build_stt_provider", lambda s: _RecordingStreamingSTT())
    monkeypatch.setattr(route, "build_stt_fallback_provider", lambda s: None)
    monkeypatch.setattr(route, "build_tts_provider", lambda s: _StubTTS())
    monkeypatch.setattr(route, "_resolve_tenant_and_setup", _resolve)

    ws = _FakeWebSocket()
    task = asyncio.create_task(route.agentstream_ws(ws))  # type: ignore[attr-defined]
    await ws._inbox.put(json.dumps({
        "event": "start",
        "start": {"stream_sid": "S1", "media_format": {"sample_rate": 16000},
                  "to": "+911234567890", "from": "+919999999999"},
    }))
    greeted = False
    for _ in range(100):
        if any(json.loads(ev).get("event") == "media" for ev in ws.sent):
            greeted = True
            break
        await asyncio.sleep(0.01)
    assert greeted, "greeting audio must be sent after tenant resolution"

    await ws._inbox.put(json.dumps({"event": "stop", "stop": {"reason": "test"}}))
    await asyncio.wait_for(task, timeout=5)
