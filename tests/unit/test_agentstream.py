import asyncio
import base64
import json
import struct
import time
from datetime import time as dtime

import pytest

from receptionist.adapters.voice.exotel.agentstream import (
    AgentStreamSession,
    _interim_complete,
    detect_language,
)
from receptionist.adapters.voice.livekit._audio import pcm_to_wav, resample_pcm16
from receptionist.api.routes.agentstream import (
    _agentstream_authorized,
    _fmt_time,
    _start_event_token,
)
from receptionist.conversation.agent import ConversationAgent
from receptionist.conversation.interruption import Interruption
from receptionist.conversation.template_cache import ResponseTemplateCache
from receptionist.conversation.turn_identity import TurnIdentity
from receptionist.ports.canonical import (
    LLMStreamEvent,
    LLMToolCall,
    LLMTurnRequest,
    LLMTurnResult,
    SynthesizedAudio,
    TranscribeConfig,
    Transcript,
    TransportCapabilities,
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


class EmptyLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text="", tool_calls=[])

    def stream_turn(self, req: LLMTurnRequest):
        from receptionist.ports.llm import materialize_stream

        return materialize_stream(self.complete_turn, req)


class StubSTT:
    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        return Transcript(text="hi", is_final=True, language=cfg.languages[0])


class StreamingStubSTT:
    """Declares native streaming; the batch path must never be reached."""

    capabilities = TransportCapabilities(streaming_stt=True)

    def __init__(self) -> None:
        self.batch_calls = 0

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        self.batch_calls += 1
        return Transcript(text="batch", is_final=True, language=cfg.languages[0])

    async def transcribe_stream(self, audio, cfg):
        async for _ in audio:
            pass
        yield Transcript(text="hello", is_final=True, language=cfg.languages[0])


class SlowFinalStreamingSTT:
    """Streaming provider whose final arrives far beyond the fallback timeout."""

    capabilities = TransportCapabilities(streaming_stt=True)

    def __init__(self) -> None:
        self.batch_calls = 0

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        self.batch_calls += 1
        return Transcript(text="batch-final", is_final=True, language=cfg.languages[0])

    async def transcribe_stream(self, audio, cfg):
        async for _ in audio:
            pass
        await asyncio.sleep(5.0)  # never within the timeout
        yield Transcript(text="slow", is_final=True, language=cfg.languages[0])


class ControlledStreamingSTT:
    """Streams a specific interim (on the first chunk) then a specific final."""

    capabilities = TransportCapabilities(streaming_stt=True)

    def __init__(self, interim: str, final: str) -> None:
        self._interim = interim
        self._final = final
        self.batch_calls = 0

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        self.batch_calls += 1
        return Transcript(text=self._final, is_final=True, language=cfg.languages[0])

    async def transcribe_stream(self, audio, cfg):
        first = True
        async for _ in audio:
            if first:
                first = False
                yield Transcript(text=self._interim, is_final=False, language=cfg.languages[0])
        yield Transcript(text=self._final, is_final=True, language=cfg.languages[0])


class StubTTS:
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        return SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 800, 22050, 1), format="wav")

    def synthesize_stream(self, text, voice):
        from receptionist.ports.tts import materialize_tts_stream

        return materialize_tts_stream(self.synthesize, text, voice)


class RecordingStreamingSTT:
    """Streaming STT that records the PCM bytes it receives, to assert the
    negotiated sample-rate resampling on the live path."""

    capabilities = TransportCapabilities(streaming_stt=True)
    sample_rate = 16000

    def __init__(self) -> None:
        self.fed: list[bytes] = []

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        return Transcript(text="x", is_final=True, language=cfg.languages[0])

    async def transcribe_stream(self, audio, cfg):
        async for chunk in audio:
            self.fed.append(chunk.data)
        yield Transcript(text="hello", is_final=True, language=cfg.languages[0])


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


def test_echo_gate_suppresses_inbound_during_playback():
    session = _make_session()
    session.on_start({"stream_sid": "E1", "media_format": {"sample_rate": 16000}})
    session.note_outbound(b"\x00" * 32000)  # 1s @16kHz → gate ≈ 1.4s
    assert session.on_media(_voice_chunk()) is False  # muted
    assert session.buffered_bytes() == 0


def test_echo_gate_expires_and_audio_flows():
    session = _make_session()
    session.on_start({"stream_sid": "E2", "media_format": {"sample_rate": 16000}})
    session._mute_until = time.monotonic() - 1.0  # gate already elapsed
    assert session.on_media(_voice_chunk()) is False  # no silence yet, but buffered
    assert session.buffered_bytes() == 640


def test_barge_in_signal_requested_on_voice_onset():
    session = _make_session()
    session.on_start({"stream_sid": "B1", "media_format": {"sample_rate": 16000}})
    session._live_interruption = Interruption()
    assert session.on_media(_silence_chunk()) is False
    assert session._live_interruption.cancelled is False
    session.on_media(_voice_chunk())  # voice onset
    assert session._live_interruption.cancelled is True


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


def test_start_event_token_snake_and_camel():
    assert _start_event_token({"custom_parameters": {"token": "abc"}}) == "abc"
    assert _start_event_token({"customParameters": {"token": "abc"}}) == "abc"
    assert _start_event_token({"custom_parameters": {"other": "x"}}) is None
    assert _start_event_token({"custom_parameters": {"token": ""}}) is None
    assert _start_event_token({"stream_sid": "s1"}) is None
    assert _start_event_token({}) is None


def test_fmt_time_reads_naturally_for_tts():
    # Regression: "3:00PM" (colon + minutes + no space) reads as ~5.7s of slow
    # speech in Cartesia; "3 PM" reads as ~0.7s.
    assert _fmt_time(dtime(9, 0)) == "9 AM"
    assert _fmt_time(dtime(15, 0)) == "3 PM"
    assert _fmt_time(dtime(15, 30)) == "3:30 PM"


def test_interim_complete_sentence_final():
    assert _interim_complete("What are your hours?") is True
    assert _interim_complete("Namaste.") is True
    assert _interim_complete("") is True
    assert _interim_complete("I want to book") is False
    assert _interim_complete("నమస్తే,") is False  # comma → incomplete


def test_detect_language_keywords():
    assert detect_language("hindi") == "hi-IN"
    assert detect_language("Hindi please") == "hi-IN"
    assert detect_language("हिंदी में बात करें") == "hi-IN"
    assert detect_language("telugu") == "te-IN"
    assert detect_language("తెలుగు") == "te-IN"
    assert detect_language("english") == "en-IN"
    assert detect_language("I want to book a cleaning") is None


def test_adaptive_end_requires_stable_complete_interim():
    session = _make_session()
    session._stt_session = object()  # simulate a streaming STT session
    session._adaptive_floor_ms = 300
    session._engine._had_voice = True  # voice detected this turn

    def verdict(trailing_ms: int):
        return type("V", (), {"trailing_silence_ms": trailing_ms})()

    # Below the adaptive floor → never fires.
    assert session._adaptive_end(verdict(100)) is False

    # At/above the floor but no interim/final yet → no fire.
    assert session._adaptive_end(verdict(350)) is False

    # Stable but incomplete interim (no sentence-final punctuation) → no fire.
    session._last_interim_text = "I want to book"
    session._last_interim_at = time.monotonic() - 0.3
    assert session._adaptive_end(verdict(350)) is False

    # Stable + sentence-complete interim → fire early.
    session._last_interim_text = "I want to book."
    assert session._adaptive_end(verdict(350)) is True

    # Just-updated interim (unstable) → no fire even if complete.
    session._last_interim_at = time.monotonic()
    assert session._adaptive_end(verdict(350)) is False


def test_adaptive_end_fires_when_final_arrived():
    session = _make_session()
    session._stt_session = object()
    session._adaptive_floor_ms = 300
    session._engine._had_voice = True
    session._final_arrived = True  # Deepgram finalized a segment → complete
    assert session._adaptive_end(type("V", (), {"trailing_silence_ms": 320})()) is True


def test_adaptive_end_requires_voice():
    session = _make_session()
    session._stt_session = object()
    session._adaptive_floor_ms = 300
    session._final_arrived = True
    # No voice detected → never fires (silence-only chunks must not re-open a turn).
    assert session._adaptive_end(type("V", (), {"trailing_silence_ms": 500})()) is False


def _eot_verdict(trailing_ms: int, ended: bool = False):
    return type("V", (), {"trailing_silence_ms": trailing_ms, "ended": ended, "confidence": 1.0})()


class _HealthySttSession:
    failed = False


def test_should_wait_for_incomplete_interim():
    templates = ResponseTemplateCache()
    templates.put(tenant_id="t1", key="hours", version=1, text="hours")
    session = _make_session()
    session._stt_session = _HealthySttSession()
    session._eot_wait_ms = 250
    session.set_tenant_id("t1")
    session.set_templates(templates)

    session._last_interim_text = ""
    assert session._should_wait_for_interim() is False  # empty → nothing to improve
    session._last_interim_text = "what are your hours?"
    assert session._should_wait_for_interim() is False  # already routable
    session._last_interim_text = "what are your"
    assert session._should_wait_for_interim() is True  # partial → worth waiting
    session._eot_wait_ms = 0
    assert session._should_wait_for_interim() is False  # disabled


def test_eot_decision_waits_then_fires():
    templates = ResponseTemplateCache()
    templates.put(tenant_id="t1", key="hours", version=1, text="hours")
    session = _make_session()
    session._stt_session = _HealthySttSession()
    session._eot_wait_ms = 250
    session._engine._had_voice = True
    session.set_tenant_id("t1")
    session.set_templates(templates)
    session._last_interim_text = "what are your"  # incomplete → not routable

    # Conservative floor reached, interim incomplete → enter grace period (no EoT).
    assert session._eot_decision(_eot_verdict(500, ended=True)) is False
    assert session._eot_grace_deadline is not None

    # Interim becomes routable during grace → fire EoT.
    session._last_interim_text = "what are your hours?"
    assert session._eot_decision(_eot_verdict(520)) is True

    # Grace period expiry → fire EoT even without a routable interim.
    session._eot_grace_deadline = time.monotonic() + 10.0
    session._last_interim_text = "what are your"
    assert session._eot_decision(_eot_verdict(520)) is False  # still waiting
    session._eot_grace_deadline = time.monotonic() - 1.0  # expired
    assert session._eot_decision(_eot_verdict(520)) is True


def test_eot_decision_voice_resumes_cancels_wait():
    session = _make_session()
    session._stt_session = _HealthySttSession()
    session._eot_wait_ms = 250
    session._engine._had_voice = True
    session._eot_grace_deadline = time.monotonic() + 10.0
    # Voice resumes (trailing silence resets to 0) → cancel the grace period.
    assert session._eot_decision(_eot_verdict(0)) is False
    assert session._eot_grace_deadline is None


@pytest.mark.asyncio
async def test_adaptive_eot_fires_only_once_per_turn():
    """Regression: the adaptive end-of-turn must fire exactly once, not on every
    subsequent silence chunk (which would enqueue the turn repeatedly)."""
    stt = StreamingStubSTT()
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=stt, tts=StubTTS(),
        policy="p", language="en-IN", sample_rate=16000,
        silence_ms=800, adaptive_floor_ms=200,
    )
    session.on_start({"stream_sid": "MZ5"})
    session._final_arrived = True  # simulate a finalized segment
    session.on_media(_voice_chunk())
    fired = 0
    for _ in range(40):
        if session.on_media(_silence_chunk()):
            fired += 1
    assert fired == 1
    await session.close()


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


@pytest.mark.asyncio
async def test_empty_reply_degrades_to_fallback():
    session = AgentStreamSession(
        agent=ConversationAgent(EmptyLLM()), stt=StubSTT(), tts=StubTTS(),
        policy="p", language="en-IN", sample_rate=16000,
    )
    session.on_start({"stream_sid": "MZ10"})
    session.on_media(b"\x00\x00" * 800)
    out = await session.process_turn()
    # The LLM returned empty; the bot must still speak the fallback, never dead air.
    assert len(out) > 0


@pytest.mark.asyncio
async def test_streaming_stt_avoids_batch_retranscribe():
    """With a streaming STT, process_turn must finalize the already-streamed
    transcript and never retranscribe the buffered audio."""
    stt = StreamingStubSTT()
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=stt, tts=StubTTS(),
        policy="p", language="en-IN", sample_rate=16000, silence_ms=800,
    )
    session.on_start({"stream_sid": "MZ2"})
    session.on_media(_voice_chunk())
    for _ in range(39):
        assert session.on_media(_silence_chunk()) is False
    assert session.on_media(_silence_chunk()) is True

    out = await session.process_turn()
    assert len(out) > 0
    assert stt.batch_calls == 0  # streaming final used, no batch retranscribe
    await session.close()


@pytest.mark.asyncio
async def test_negotiated_sample_rate_resamples_before_streaming():
    """8 kHz telephony audio must be resampled to the STT adapter's 16 kHz before
    it is streamed (negotiated sample-rate handling)."""
    stt = RecordingStreamingSTT()
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=stt, tts=StubTTS(),
        policy="p", language="en-IN", sample_rate=16000, silence_ms=800,
    )
    session.on_start({"stream_sid": "MZ3", "media_format": {"sample_rate": 8000}})
    assert session._sample_rate == 8000

    session.on_media(_voice_chunk())
    for _ in range(40):
        if session.on_media(_silence_chunk()):
            break

    out = await session.process_turn()
    assert len(out) > 0
    # 320 samples @8k → 640 samples @16k = 1280 bytes for the first (voice) chunk.
    assert stt.fed and len(stt.fed[0]) == 1280
    await session.close()


@pytest.mark.asyncio
async def test_negotiated_sample_rate_updates_outbound_pipeline():
    """Negotiating 8 kHz must also resample the *outbound* TTS path, or the
    agent's voice plays at the wrong pitch/speed (robotic)."""
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=StubSTT(), tts=StubTTS(),
        policy="p", language="en-IN", sample_rate=16000,
    )
    assert session._pipeline._sample_rate == 16000
    session.on_start({"stream_sid": "MZ8", "media_format": {"sample_rate": 8000}})
    assert session._sample_rate == 8000
    assert session._pipeline._sample_rate == 8000
    await session.close()


@pytest.mark.asyncio
async def test_engine_receives_negotiated_rate_not_resampled():
    """VAD/end-of-turn runs on the *negotiated* telephony rate; the engine must not
    receive the STT-resampled buffer or its silence timing skews (8 kHz in → engine
    sees the original 8 kHz bytes, not the 16 kHz upsampled copy)."""
    stt = RecordingStreamingSTT()
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=stt, tts=StubTTS(),
        policy="p", language="en-IN", sample_rate=16000,
    )
    session.on_start({"stream_sid": "MZ9", "media_format": {"sample_rate": 8000}})
    session.on_media(_voice_chunk())  # 640 bytes @8kHz
    # Engine buffers the original 640 bytes, not the 1280-byte resampled copy.
    assert session.buffered_bytes() == 640
    await session.close()


@pytest.mark.asyncio
async def test_slow_streaming_final_falls_back_to_batch():
    """A streaming final that misses the deadline falls back to one-shot batch."""
    stt = SlowFinalStreamingSTT()
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=stt, tts=StubTTS(),
        policy="p", language="en-IN", sample_rate=16000, silence_ms=800,
        stt_final_timeout_s=0.05,
    )
    session.on_start({"stream_sid": "MZ4"})
    session.on_media(_voice_chunk())
    for _ in range(40):
        if session.on_media(_silence_chunk()):
            break

    out = await session.process_turn()
    assert len(out) > 0
    assert stt.batch_calls == 1  # deadline exceeded → batch fallback
    await session.close()


class CountingBatchSTT:
    """Records whether the fallback (not the primary) was used for batch."""

    def __init__(self) -> None:
        self.calls = 0

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        self.calls += 1
        return Transcript(text="fallback", is_final=True, language=cfg.languages[0])

    def transcribe_stream(self, audio, cfg):
        from receptionist.ports.stt import materialize_stt_stream

        return materialize_stt_stream(self.transcribe, audio, cfg)


@pytest.mark.asyncio
async def test_transcribe_prefers_fallback_provider():
    """The dedicated batch fallback (Sarvam) is used over the streaming primary."""
    primary = SlowFinalStreamingSTT()
    fallback = CountingBatchSTT()
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=primary, tts=StubTTS(),
        fallback_stt=fallback, policy="p", language="en-IN", sample_rate=16000,
        silence_ms=800, stt_final_timeout_s=0.05,
    )
    session.on_start({"stream_sid": "MZ9"})
    session.on_media(_voice_chunk())
    for _ in range(40):
        if session.on_media(_silence_chunk()):
            break

    out = await session.process_turn()
    assert len(out) > 0
    assert fallback.calls == 1  # fallback provider used, not the primary's batch
    assert primary.batch_calls == 0
    await session.close()


class ToolCallStreamLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text="x", tool_calls=[])

    def stream_turn(self, req: LLMTurnRequest):
        async def gen():
            yield LLMStreamEvent(tool_calls=[LLMToolCall(name="book_appointment", arguments="{}", id="c1")], finished=True)

        return gen()


def test_speculation_hit_requires_exact_match():
    session = _make_session()
    session._spec_result = (TurnIdentity(call_id="c1", turn_id="1"), "hi", "Hello!")
    assert session._take_speculation_if_hit("hi") == "Hello!"

    session._spec_result = (TurnIdentity(call_id="c1", turn_id="1"), "hi", "Hello!")
    assert session._take_speculation_if_hit("hi there") is None


@pytest.mark.asyncio
async def test_speculative_draft_never_produces_tool_calls():
    """Interim speculation is utterance-only: a tool call aborts the draft so no
    mutating action can ever originate from an interim transcript (rule #7)."""
    session = AgentStreamSession(
        agent=ConversationAgent(ToolCallStreamLLM()), stt=StubSTT(), tts=StubTTS(),
        policy="p", language="en-IN",
    )
    reply = await session._draft_speculative_reply("book me tomorrow")
    assert reply == ""


class RecordingTTS:
    """Records each sentence-chunk synthesized (for template-path assertions)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        self.calls.append(text)
        return SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 400, 22050, 1), format="wav")

    def synthesize_stream(self, text, voice):
        async def gen():
            async for sentence in text:
                self.calls.append(sentence)
                yield SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 400, 22050, 1), format="wav")

        return gen()


def _template_session(tts, interim: str, final: str):
    templates = ResponseTemplateCache()
    templates.put(tenant_id="t1", key="hours", version=1, text="We're open 9 to 5.")
    templates.put(tenant_id="t1", key="location", version=1, text="We're at 12 MG Road.")
    session = AgentStreamSession(
        agent=ConversationAgent(StubLLM()), stt=ControlledStreamingSTT(interim, final),
        tts=tts, policy="p", language="en-IN", sample_rate=16000, silence_ms=800,
    )
    session.set_tenant_id("t1")
    session.set_templates(templates)
    return session


@pytest.mark.asyncio
async def test_early_tts_uses_provisional_template_on_match():
    """Interim → template turn: early TTS is started before the STT final and kept
    when the final routes to the same template."""
    tts = RecordingTTS()
    session = _template_session(tts, "what are your hours?", "what are your hours?")
    session.on_start({"stream_sid": "MZ6"})
    session.on_media(_voice_chunk())
    await asyncio.sleep(0)  # let the STT worker deliver the interim
    for _ in range(40):
        if session.on_media(_silence_chunk()):
            break

    out = await session.process_turn()
    assert len(out) > 0
    # Early TTS fired (provisional first-audio timestamp was recorded).
    assert "provisional_tts_first_audio" in session._timings
    assert tts.calls == ["We're open 9 to 5."]  # only the matched provisional was synthesized
    await session.close()


@pytest.mark.asyncio
async def test_early_tts_mismatch_falls_back_to_final():
    """Interim routes to hours but the final routes to location: the provisional
    template must be discarded and the turn re-rendered from the final."""
    tts = RecordingTTS()
    session = _template_session(tts, "what are your hours?", "what is your address?")
    session.on_start({"stream_sid": "MZ7"})
    session.on_media(_voice_chunk())
    await asyncio.sleep(0)  # let the STT worker deliver the interim
    for _ in range(40):
        if session.on_media(_silence_chunk()):
            break

    out = await session.process_turn()
    assert len(out) > 0
    assert "early_tts_mismatch" in session._timings
    # The provisional (hours) was discarded and the final (location) re-rendered.
    assert tts.calls == ["We're open 9 to 5.", "We're at 12 MG Road."]
    await session.close()
