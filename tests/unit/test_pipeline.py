"""Unit tests for the Phase 13.5 turn pipeline (controller → template/LLM → streaming TTS)."""

from __future__ import annotations

import asyncio

import pytest

from receptionist.adapters.voice.livekit._audio import pcm_to_wav
from receptionist.conversation.agent import ConversationAgent
from receptionist.conversation.fallback import HANDOFF_REPLY, degraded_reply
from receptionist.conversation.interruption import Interruption
from receptionist.conversation.pipeline import TurnPipeline
from receptionist.conversation.speculation import SpeculationBudget
from receptionist.conversation.template_cache import ResponseTemplateCache
from receptionist.ports.canonical import (
    LLMStreamEvent,
    LLMToolCall,
    LLMTurnRequest,
    LLMTurnResult,
    SynthesizedAudio,
    VoiceSpec,
)


class StubLLM:
    def __init__(self, reply: str = "hello") -> None:
        self._reply = reply

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text=self._reply, tool_calls=[])


class SlowLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        await asyncio.sleep(10)
        return LLMTurnResult(reply_text="slow")


class StreamingLLM:
    """Streams text word-by-word, or emits a tool call."""

    def __init__(self, text: str = "Sure, when would you like to come in?", tool_call=None) -> None:
        self._text = text
        self._tool_call = tool_call

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text=self._text, tool_calls=[])

    async def stream_turn(self, req: LLMTurnRequest):
        if self._tool_call:
            yield LLMStreamEvent(tool_calls=self._tool_call, finished=True)
            return
        words = self._text.split(" ")
        for i, w in enumerate(words):
            yield LLMStreamEvent(delta=w + ("" if i == len(words) - 1 else " "))
        yield LLMStreamEvent(finished=True)


class StubTTS:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        self.calls.append(text)
        return SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 800, 22050, 1), format="wav")

    def synthesize_stream(self, text, voice):
        from receptionist.ports.tts import materialize_tts_stream

        return materialize_tts_stream(self.synthesize, text, voice)


def _pipeline(**kw) -> TurnPipeline:
    defaults = dict(
        agent=ConversationAgent(StubLLM()), tts=StubTTS(), policy="p", language="en-IN",
    )
    defaults.update(kw)
    return TurnPipeline(**defaults)


def test_provisional_template_only_for_confident_template_turns():
    templates = ResponseTemplateCache()
    templates.put(tenant_id="t1", key="hours", version=1, text="We're open 9 to 5.")
    pipeline = _pipeline(templates=templates)
    # template turn → authoritative text
    assert pipeline.provisional_template("what are your hours?", "t1") == "We're open 9 to 5."
    # LLM turn (no template key) → None (not safe to speak provisionally)
    assert pipeline.provisional_template("I want to book an appointment tomorrow", "t1") is None
    # no tenant → None
    assert pipeline.provisional_template("what are your hours?", None) is None


@pytest.mark.asyncio
async def test_faq_routes_to_template_no_llm():
    templates = ResponseTemplateCache()
    templates.put(tenant_id="t1", key="hours", version=1, text="We're open 9 to 5.")
    pipeline = _pipeline(templates=templates)

    out = await pipeline.run(transcript="what are your hours?", history=[], tenant_id="t1")
    assert out.reply_text == "We're open 9 to 5."
    assert out.template_hit is True and out.guarded is True


@pytest.mark.asyncio
async def test_template_miss_falls_back_to_llm():
    templates = ResponseTemplateCache()  # empty
    pipeline = _pipeline(templates=templates)

    out = await pipeline.run(transcript="what are your hours?", history=[], tenant_id="t1")
    assert out.template_hit is False
    assert out.reply_text == "hello"  # LLM fallback


@pytest.mark.asyncio
async def test_complaint_escalates_to_handoff():
    pipeline = _pipeline()
    out = await pipeline.run(transcript="I want to file a complaint", history=[])
    assert out.reply_text == HANDOFF_REPLY
    assert out.guarded is True


@pytest.mark.asyncio
async def test_llm_default_path_returns_guarded_reply():
    pipeline = _pipeline(agent=ConversationAgent(StubLLM(reply="Sure, when would you like to come in?")))
    out = await pipeline.run(transcript="book an appointment tomorrow", history=[])
    assert out.reply_text == "Sure, when would you like to come in?"
    assert out.template_hit is False


@pytest.mark.asyncio
async def test_deadline_forces_degraded_reply():
    pipeline = _pipeline(agent=ConversationAgent(SlowLLM()), deadline_ms=10)
    out = await pipeline.run(transcript="book an appointment", history=[])
    assert out.reply_text == degraded_reply("deadline")
    assert out.guarded is True


@pytest.mark.asyncio
async def test_synthesize_sentence_chunks_into_pcm():
    tts = StubTTS()
    pipeline = _pipeline(tts=tts)
    pcm = await pipeline.synthesize("Namaste. How are you?")
    assert len(pcm) > 0
    assert "Namaste. How are you?" in tts.calls  # sentence-chunked (batch rejoin) synthesis ran


@pytest.mark.asyncio
async def test_barge_in_cancels_llm_turn():
    interruption = Interruption()
    pipeline = _pipeline(agent=ConversationAgent(SlowLLM()), interruption=interruption)

    async def request_later() -> None:
        await asyncio.sleep(0.01)
        interruption.request()

    (out, _) = await asyncio.gather(
        pipeline.run(transcript="book an appointment", history=[]),
        request_later(),
    )
    assert out.reply_text == ""  # cancelled → no reply (no fabrication)


@pytest.mark.asyncio
async def test_speculation_budget_gates_llm_turn():
    interruption = Interruption()
    budget = SpeculationBudget(max_requests=1, max_wall_clock_ms=10_000)
    assert budget.acquire_request() is True  # consume the only slot
    pipeline = _pipeline(agent=ConversationAgent(StubLLM()), interruption=interruption,
                         speculation_budget=budget)
    out = await pipeline.run(transcript="book an appointment", history=[])
    assert out.reply_text == ""  # budget exhausted → skip draft, no reply


@pytest.mark.asyncio
async def test_synthesize_with_interruption_uses_incremental_tts():
    tts = StubTTS()
    pipeline = _pipeline(tts=tts, interruption=Interruption())
    await pipeline.synthesize("First. Second.")
    # interruption → StreamingTTSAdapter → per-sentence synthesis (incremental, cancellable).
    assert tts.calls == ["First.", "Second."]


@pytest.mark.asyncio
async def test_stream_speak_streams_llm_to_tts():
    tts = StubTTS()
    pipeline = _pipeline(agent=ConversationAgent(StreamingLLM("Namaste. How can I help you today?")), tts=tts)
    chunks = []
    final = None
    async for pcm, out in pipeline.stream_speak(transcript="hi", history=[]):
        if pcm:
            chunks.append(pcm)
        if out is not None:
            final = out
    assert len(chunks) > 0
    assert final is not None
    assert final.reply_text == "Namaste. How can I help you today?"
    assert final.history[-1]["role"] == "assistant"


@pytest.mark.asyncio
async def test_stream_speak_tool_call_falls_back_to_batch():
    llm = StreamingLLM(text="We are in Indiranagar.", tool_call=[LLMToolCall(name="get_business_info", arguments="{}")])
    pipeline = _pipeline(agent=ConversationAgent(llm), tts=StubTTS())
    chunks = []
    final = None
    async for pcm, out in pipeline.stream_speak(transcript="where are you located?", history=[]):
        if pcm:
            chunks.append(pcm)
        if out is not None:
            final = out
    assert final is not None
    # fallback ran the batch path (complete_turn), producing the non-streamed reply text
    assert final.reply_text == "We are in Indiranagar."


class ChunkedTTS:
    """Yields one audio chunk per sentence (native streaming shape)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        self.calls.append(text)
        return SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 400, 22050, 1), format="wav")

    async def synthesize_stream(self, text, voice):
        async for sentence in text:
            self.calls.append(sentence)
            yield SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 400, 22050, 1), format="wav")


@pytest.mark.asyncio
async def test_stream_speak_template_yields_incremental_chunks():
    """The template path must stream per-sentence chunks (first audio ASAP), not
    buffer the whole reply into one blob."""
    templates = ResponseTemplateCache()
    templates.put(tenant_id="t1", key="hours", version=1, text="We're open 9 to 5. See you soon.")
    tts = ChunkedTTS()
    pipeline = _pipeline(tts=tts, templates=templates)

    chunks: list[bytes] = []
    final = None
    async for pcm, out in pipeline.stream_speak(transcript="what are your hours?", history=[], tenant_id="t1"):
        if pcm:
            chunks.append(pcm)
        if out is not None:
            final = out

    assert final is not None and final.template_hit is True
    assert len(chunks) == 2  # two sentences streamed incrementally (not one blob)
