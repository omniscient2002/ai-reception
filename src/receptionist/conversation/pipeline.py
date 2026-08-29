"""Turn orchestration (Phase 13.5): controller → template/LLM → sentence-chunked streaming TTS.

Wires the Phase 9–13 building blocks into one turn. The deterministic latency controller routes
each turn (template / fast / strong / human); the template cache short-circuits the LLM; the LLM
path reuses the existing tool loop + confirmation guard; a deadline forces a truthful degraded
reply; and the reply is sentence-chunked into streaming TTS so playback can start on the first
chunk. All acceleration is capability-gated: with batch adapters this degrades gracefully to the
existing STT→LLM→TTS behavior.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from receptionist.adapters.tts.streaming import StreamingTTSAdapter
from receptionist.adapters.voice.livekit._audio import resample_pcm16, wav_to_pcm
from receptionist.conversation.agent import (
    ConversationAgent,
    ToolExecutor,
    ToolResultView,
    handle_turn,
    run_turn,
)
from receptionist.conversation.chunker import sentence_chunk_stream
from receptionist.conversation.fallback import HANDOFF_REPLY, degraded_reply
from receptionist.conversation.interruption import Interruption
from receptionist.conversation.latency_controller import ControllerDecision, decide
from receptionist.conversation.speculation import SpeculationBudget, run_speculative
from receptionist.conversation.template_cache import ResponseTemplateCache
from receptionist.logging import get_logger
from receptionist.ports.canonical import VoiceSpec
from receptionist.ports.tts import TTSProvider

logger = get_logger()


@dataclass(frozen=True)
class TurnOutput:
    """The result of one turn: reply text, updated history, and routing metadata."""

    reply_text: str
    history: list[dict[str, Any]]
    route: str
    guarded: bool = False
    template_hit: bool = False
    tool_calls: tuple[str, ...] = ()


async def _once(text: str) -> AsyncIterator[str]:
    yield text


class TurnPipeline:
    """Owns the post-STT turn: decision → template/LLM → guarded reply → streaming TTS."""

    def __init__(
        self,
        *,
        agent: ConversationAgent,
        tts: TTSProvider,
        policy: str,
        language: str,
        sample_rate: int = 16000,
        controller: Any | None = None,
        templates: ResponseTemplateCache | None = None,
        execute_tool: ToolExecutor | None = None,
        deadline_ms: float | None = None,
        interruption: Interruption | None = None,
        speculation_budget: SpeculationBudget | None = None,
    ) -> None:
        self._agent = agent
        self._tts = tts
        self._policy = policy
        self._language = language
        self._sample_rate = sample_rate
        self._controller = controller if controller is not None else decide
        self._templates = templates
        self._execute_tool = execute_tool
        self._deadline_ms = deadline_ms
        self._interruption = interruption
        self._speculation_budget = speculation_budget

    def set_templates(self, templates: ResponseTemplateCache | None) -> None:
        """Replace the template cache (wired after tenant resolution on the live path)."""
        self._templates = templates

    def set_execute_tool(self, execute_tool: ToolExecutor | None) -> None:
        """Set/clear the tool executor (wired after tenant resolution on the live path)."""
        self._execute_tool = execute_tool

    async def run(
        self,
        *,
        transcript: str,
        history: list[dict[str, Any]],
        tenant_id: str | None = None,
        pending_results: list[ToolResultView] | None = None,
    ) -> TurnOutput:
        """Decide and produce the reply for one turn (template / LLM / escalation)."""
        decision = self._controller(transcript)

        if decision.escalate:
            return TurnOutput(
                reply_text=HANDOFF_REPLY, history=list(history),
                route=decision.route.value, guarded=True,
            )

        if decision.template_key is not None and self._templates is not None and tenant_id is not None:
            text = self._templates.get_text(tenant_id=tenant_id, key=decision.template_key)
            if text is not None:
                return TurnOutput(
                    reply_text=text, history=list(history),
                    route=decision.route.value, guarded=True, template_hit=True,
                )

        return await self._llm_turn(decision, transcript, history, pending_results or [])

    async def _llm_turn(
        self,
        decision: ControllerDecision,
        transcript: str,
        history: list[dict[str, Any]],
        pending_results: list[ToolResultView],
    ) -> TurnOutput:
        # Barge-in: race the LLM turn against the interruption (optionally budget-capped).
        if self._interruption is not None:
            cancelled, output = await run_speculative(
                lambda: self._llm_turn_inner(decision, transcript, history, pending_results),
                interruption=self._interruption,
                budget=self._speculation_budget,
            )
            if cancelled or output is None:
                return TurnOutput(
                    reply_text="", history=list(history),
                    route=decision.route.value, guarded=True,
                )
            return output
        if self._deadline_ms is not None:
            try:
                return await asyncio.wait_for(
                    self._llm_turn_inner(decision, transcript, history, pending_results),
                    timeout=self._deadline_ms / 1000.0,
                )
            except TimeoutError:
                logger.warning("turn_llm_deadline_exceeded", deadline_ms=self._deadline_ms)
                return TurnOutput(
                    reply_text=degraded_reply("deadline"), history=list(history),
                    route=decision.route.value, guarded=True,
                )
        return await self._llm_turn_inner(decision, transcript, history, pending_results)

    async def _llm_turn_inner(
        self,
        decision: ControllerDecision,
        transcript: str,
        history: list[dict[str, Any]],
        pending_results: list[ToolResultView],
    ) -> TurnOutput:
        new_history = [dict(m) for m in history]
        if self._execute_tool is not None:
            turn, new_history = await run_turn(
                self._agent, system_policy=self._policy, caller_turn=transcript,
                history=new_history, execute_tool=self._execute_tool,
            )
        else:
            turn = await handle_turn(
                self._agent, system_policy=self._policy, caller_turn=transcript,
                history=new_history, tool_results=pending_results,
            )
            if turn.reply_text:
                new_history.append({"role": "user", "content": transcript})
                new_history.append({"role": "assistant", "content": turn.reply_text})
        return TurnOutput(
            reply_text=turn.reply_text or "", history=new_history,
            route=decision.route.value, guarded=turn.guarded,
            tool_calls=tuple(tc.name for tc in turn.tool_calls),
        )

    async def synthesize(self, reply_text: str) -> bytes:
        """Sentence-chunk the reply into streaming TTS and return resampled PCM.

        With an ``Interruption`` the TTS is wrapped for per-sentence incremental output that
        stops as soon as barge-in is signalled (partial PCM is returned to the caller).
        """
        tts: TTSProvider = self._tts
        if self._interruption is not None:
            tts = StreamingTTSAdapter(self._tts, interruption=self._interruption)
        pcm = bytearray()
        async for audio in tts.synthesize_stream(
            sentence_chunk_stream(_once(reply_text)),
            VoiceSpec(language=self._language),
        ):
            pcm.extend(self._audio_to_pcm(audio))
        return bytes(pcm)

    def _audio_to_pcm(self, audio: Any) -> bytes:
        if audio.format == "raw":
            out = audio.audio
            src_rate = audio.sample_rate or self._sample_rate
        else:
            out, src_rate, _ = wav_to_pcm(audio.audio)
        return resample_pcm16(out, src_rate, self._sample_rate)

    async def stream_speak(
        self,
        *,
        transcript: str,
        history: list[dict[str, Any]],
        tenant_id: str | None = None,
        pending_results: list[ToolResultView] | None = None,
    ) -> AsyncIterator[tuple[bytes, TurnOutput | None]]:
        """Stream the reply: controller → template/LLM → sentence-chunked streaming TTS.

        Yields ``(pcm, None)`` for each audio chunk and, finally, ``(b"", TurnOutput)`` with the
        reply text + updated history. The LLM reply text is streamed (``stream_turn``) into the
        sentence chunker into streaming TTS, so TTS starts on the first sentence while the LLM is
        still generating. A tool call mid-stream falls back to the batch tool loop (tool calls
        precede text in practice, so no partial audio has been spoken).
        """
        decision = self._controller(transcript)

        if decision.escalate:
            pcm = await self.synthesize(HANDOFF_REPLY)
            out = TurnOutput(HANDOFF_REPLY, list(history), decision.route.value, guarded=True)
            if pcm:
                yield (pcm, None)
            yield (b"", out)
            return

        if decision.template_key is not None and self._templates is not None and tenant_id is not None:
            text = self._templates.get_text(tenant_id=tenant_id, key=decision.template_key)
            if text is not None:
                pcm = await self.synthesize(text)
                out = TurnOutput(text, list(history), decision.route.value, guarded=True, template_hit=True)
                if pcm:
                    yield (pcm, None)
                yield (b"", out)
                return

        tts: TTSProvider = self._tts
        if self._interruption is not None:
            tts = StreamingTTSAdapter(self._tts, interruption=self._interruption)

        streamed: list[str] = []
        try:
            async for audio in tts.synthesize_stream(
                sentence_chunk_stream(self._llm_text_stream(transcript, list(history), streamed)),
                VoiceSpec(language=self._language),
            ):
                yield (self._audio_to_pcm(audio), None)
        except _ToolCallDetected:
            output = await self._llm_turn(decision, transcript, history, pending_results or [])
            pcm = await self.synthesize(output.reply_text)
            if pcm:
                yield (pcm, None)
            yield (b"", output)
            return

        reply = "".join(streamed)
        new_history = list(history)
        if reply:
            new_history.append({"role": "user", "content": transcript})
            new_history.append({"role": "assistant", "content": reply})
        yield (b"", TurnOutput(reply, new_history, decision.route.value))

    async def _llm_text_stream(
        self,
        transcript: str,
        history: list[dict[str, Any]],
        sink: list[str],
    ) -> AsyncIterator[str]:
        """Yield streamed LLM text deltas; raise ``_ToolCallDetected`` on a tool call."""
        async for ev in self._agent.stream_respond(
            system_policy=self._policy, caller_turn=transcript, history=history,
        ):
            if ev.tool_calls:
                raise _ToolCallDetected(ev.tool_calls)
            if ev.delta:
                sink.append(ev.delta)
                yield ev.delta


class _ToolCallDetected(Exception):
    def __init__(self, tool_calls: list[Any]) -> None:
        self.tool_calls = tool_calls
        super().__init__("tool call detected mid-stream")
