import base64
import json
import struct

import pytest

from receptionist.adapters.voice.exotel.agentstream import AgentStreamSession
from receptionist.adapters.voice.livekit._audio import pcm_to_wav, resample_pcm16
from receptionist.api.routes.agentstream import _agentstream_authorized
from receptionist.conversation.agent import ConversationAgent
from receptionist.ports.canonical import (
    LLMTurnRequest,
    LLMTurnResult,
    SynthesizedAudio,
    TranscribeConfig,
    Transcript,
    VoiceSpec,
)


def test_resample_half_rate():
    pcm = struct.pack("<4h", 0, 100, 200, 300)
    out = resample_pcm16(pcm, 16000, 8000)
    assert struct.unpack("<2h", out) == (0, 200)


def test_resample_same_rate_returns_input():
    pcm = struct.pack("<4h", 0, 100, 200, 300)
    assert resample_pcm16(pcm, 16000, 16000) == pcm


class StubLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text="నమస్తే", tool_calls=[])

    def stream_turn(self, req: LLMTurnRequest):
        from receptionist.ports.llm import materialize_stream

        return materialize_stream(self.complete_turn, req)


class StubSTT:
    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        return Transcript(text="hi", is_final=True, language=cfg.languages[0])


class StubTTS:
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        return SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 800, 22050, 1), format="wav")

    def synthesize_stream(self, text, voice):
        from receptionist.ports.tts import materialize_tts_stream

        return materialize_tts_stream(self.synthesize, text, voice)


def _voice_chunk() -> bytes:
    return struct.pack("<320h", *([3000] * 320))


def _silence_chunk() -> bytes:
    return b"\x00\x00" * 320


def _make_session() -> AgentStreamSession:
    return AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=StubSTT(), tts=StubTTS(),
        policy="p", language="te-IN", sample_rate=16000, silence_ms=800,
    )


def test_vad_triggers_after_trailing_silence():
    session = _make_session()
    assert session.on_media(_voice_chunk()) is False
    for _ in range(39):
        assert session.on_media(_silence_chunk()) is False
    assert session.on_media(_silence_chunk()) is True


def test_vad_signals_ready_only_once_per_turn():
    session = _make_session()
    session.on_media(_voice_chunk())
    for _ in range(39):
        session.on_media(_silence_chunk())
    assert session.on_media(_silence_chunk()) is True
    for _ in range(10):
        assert session.on_media(_silence_chunk()) is False


def test_vad_ignores_silence_before_any_voice():
    session = _make_session()
    for _ in range(50):
        assert session.on_media(_silence_chunk()) is False


def test_agentstream_auth_fails_closed():
    assert _agentstream_authorized(None, None) is False
    assert _agentstream_authorized("tok", None) is False
    assert _agentstream_authorized(None, "tok") is False
    assert _agentstream_authorized("wrong", "right") is False
    assert _agentstream_authorized("right", "right") is True


def test_set_tool_executor_propagates_to_pipeline():
    """Regression: set_tool_executor must reach the pipeline's tool loop (Phase 14 bug)."""
    session = _make_session()

    async def noop(name, args):
        return None

    session.set_tool_executor(noop)
    assert session._pipeline._execute_tool is noop


@pytest.mark.asyncio
async def test_session_full_turn():
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=StubSTT(), tts=StubTTS(),
        policy="p", language="te-IN", sample_rate=16000,
    )
    session.on_start({"stream_sid": "MZ1"})
    assert not session.has_audio()
    session.on_media(b"\x00\x00" * 800)
    assert session.has_audio()

    out = await session.process_turn()
    assert len(out) > 0
    assert not session.has_audio()  # buffer cleared

    msg = json.loads(session.outgoing_media(out))
    assert msg["event"] == "media"
    assert msg["stream_sid"] == "MZ1"
    assert base64.b64decode(msg["media"]["payload"]) == out
