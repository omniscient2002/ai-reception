"""Owned realtime conversation loop (doc §5–6): STT → LLM (agent + guard) →
tool execution → TTS. This replaces Vapi's hosted media+LLM path with our own
providers behind ports. The confirmation guard is enforced across turns: a
booking that failed in one turn cannot be "confirmed" in the next."""
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from receptionist.conversation.agent import (
    ConversationAgent,
    ToolResultView,
    guard_reply,
    handle_turn,
)
from receptionist.ports.canonical import (
    LLMToolCall,
    SynthesizedAudio,
    TranscribeConfig,
    Transcript,
    VoiceSpec,
)
from receptionist.ports.stt import STTProvider
from receptionist.ports.tts import TTSProvider

ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[Any]]


@dataclass(frozen=True)
class RealtimeTurn:
    reply_text: str | None
    audio: SynthesizedAudio | None
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    tool_results: list[ToolResultView] = field(default_factory=list)
    guarded: bool = False


def _result_status(result: Any) -> str:
    status = getattr(result, "status", None)
    if status is not None and hasattr(status, "value"):
        return str(status.value)
    return str(result)


class RealtimeAgent:
    def __init__(self, *, agent: ConversationAgent, stt: STTProvider, tts: TTSProvider,
                 policy: str, voice: VoiceSpec, execute_tool: ToolExecutor,
                 transcribe_config: TranscribeConfig | None = None) -> None:
        self._agent = agent
        self._stt = stt
        self._tts = tts
        self._policy = policy
        self._voice = voice
        self._execute_tool = execute_tool
        self._cfg = transcribe_config or TranscribeConfig()
        self._history: list[dict[str, str]] = []
        self._pending_results: list[ToolResultView] = []

    async def transcribe(self, audio: bytes) -> Transcript:
        return await self._stt.transcribe(audio, self._cfg)

    async def respond(self, caller_turn: str) -> RealtimeTurn:
        # Guard against the previous turn's tool results: a booking that failed
        # then cannot be claimed "confirmed" now.
        turn = await handle_turn(
            self._agent, system_policy=self._policy, caller_turn=caller_turn,
            history=self._history, tool_results=self._pending_results,
        )

        results: list[ToolResultView] = []
        for tc in turn.tool_calls:
            args = json.loads(tc.arguments) if tc.arguments else {}
            result = await self._execute_tool(tc.name, args)
            results.append(ToolResultView(tc.name, _result_status(result)))

        # Re-guard against this turn's executed results (a same-turn booking
        # failure must never be spoken as confirmed).
        reply = guard_reply(turn.reply_text, results)
        guarded = turn.guarded or (reply != turn.reply_text)

        audio = await self._tts.synthesize(reply, self._voice) if reply else None

        self._pending_results = results
        self._history.append({"role": "user", "content": caller_turn})
        if reply:
            self._history.append({"role": "assistant", "content": reply})

        return RealtimeTurn(
            reply_text=reply, audio=audio, tool_calls=turn.tool_calls,
            tool_results=results, guarded=guarded,
        )
