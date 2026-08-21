import pytest

from receptionist.conversation.agent import ConversationAgent, ToolResultView
from receptionist.conversation.realtime import RealtimeAgent
from receptionist.ports.canonical import (
    LLMToolCall,
    LLMTurnRequest,
    LLMTurnResult,
    SynthesizedAudio,
    TranscribeConfig,
    Transcript,
    VoiceSpec,
)


class StubLLM:
    def __init__(self, replies: list[LLMTurnResult]) -> None:
        self._replies = list(replies)
        self.calls: list[LLMTurnRequest] = []

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        self.calls.append(req)
        return self._replies.pop(0) if self._replies else LLMTurnResult(reply_text=None)


class StubSTT:
    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        return Transcript(text=audio.decode(), is_final=True)


class StubTTS:
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        return SynthesizedAudio(audio=f"tts:{text}".encode(), format="wav")


class FakeToolExecutor:
    def __init__(self, results: dict[str, object]) -> None:
        self._results = results
        self.calls: list[tuple[str, dict]] = []

    async def __call__(self, name: str, args: dict) -> object:
        self.calls.append((name, args))

        class R:
            status = SimpleStatus(self._results.get(name, "success"))

        return R()


class SimpleStatus:
    def __init__(self, value: str) -> None:
        self.value = value


def _agent(replies: list[LLMTurnResult], tool_results: dict[str, str]) -> RealtimeAgent:
    return RealtimeAgent(
        agent=ConversationAgent(StubLLM(replies)),
        stt=StubSTT(), tts=StubTTS(),
        policy="policy", voice=VoiceSpec(),
        execute_tool=FakeToolExecutor(tool_results),
    )


@pytest.mark.asyncio
async def test_transcribe_passes_audio_to_stt():
    agent = _agent([], {})
    transcript = await agent.transcribe(b"namaste")
    assert transcript.text == "namaste"


@pytest.mark.asyncio
async def test_respond_synthesizes_reply():
    agent = _agent([LLMTurnResult(reply_text="Namaste!", tool_calls=[])], {})
    turn = await agent.respond("hi")
    assert turn.reply_text == "Namaste!"
    assert turn.audio is not None and turn.audio.audio == b"tts:Namaste!"
    assert turn.guarded is False


@pytest.mark.asyncio
async def test_respond_executes_tool_and_synthesizes():
    agent = _agent([LLMTurnResult(reply_text="Checking…", tool_calls=[LLMToolCall("check_availability", "{}")])], {"check_availability": "success"})
    turn = await agent.respond("book me")
    assert turn.tool_calls[0].name == "check_availability"
    assert turn.tool_results == [ToolResultView("check_availability", "success")]


@pytest.mark.asyncio
async def test_failed_booking_cannot_be_confirmed_next_turn():
    # Turn 1: book_appointment fails. Turn 2: model tries to say "confirmed".
    agent = _agent(
        [
            LLMTurnResult(reply_text=None, tool_calls=[LLMToolCall("book_appointment", "{}")]),
            LLMTurnResult(reply_text="Your appointment is confirmed!"),
        ],
        {"book_appointment": "conflict"},
    )
    first = await agent.respond("book it")
    assert first.tool_results == [ToolResultView("book_appointment", "conflict")]

    second = await agent.respond("ok")
    assert second.guarded is True
    assert "confirmed" not in (second.reply_text or "").lower()
