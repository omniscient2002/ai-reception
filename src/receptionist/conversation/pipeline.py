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
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from receptionist import telemetry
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
from receptionist.ports.canonical import TextStream, VoiceSpec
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

    def set_sample_rate(self, sample_rate: int) -> None:
        """Update the TTS output sample rate (the Exotel applet can negotiate 8/16/24 kHz;
        outbound PCM must be resampled to the negotiated rate or playback pitch/speed shifts)."""
        self._sample_rate = sample_rate

    def set_interruption(self, interruption: Interruption | None) -> None:
        """Set/clear the live barge-in signal (wired per turn so a caller speaking during
        playback aborts streaming TTS between sentences)."""
        self._interruption = interruption

    def set_language(self, language: str) -> None:
        """Switch the TTS language mid-call (after the caller picks a language)."""
        self._language = language

    def set_execute_tool(self, execute_tool: ToolExecutor | None) -> None:
        """Set/clear the tool executor (wired after tenant resolution on the live path)."""
        self._execute_tool = execute_tool

    def provisional_template(self, transcript: str, tenant_id: str | None) -> str | None:
        """Return the deterministic template text for ``transcript`` — the *only*
        response that is safe to speak provisionally before the STT final — or
        ``None`` when the turn is not a confident template turn. Template text is
        authoritative tenant data (no fabrication, no tools, no LLM), so it is
        correct as long as the route is unchanged; the caller reconciles on the
        final by comparing this text."""
        decision = self._controller(transcript)
        if decision.template_key is None or self._templates is None or tenant_id is None:
            return None
        return self._templates.get_text(tenant_id=tenant_id, key=decision.template_key)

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
        """Sentence-chunk the reply into streaming TTS and return the full resampled PCM."""
        pcm = bytearray()
        async for chunk in self._synthesize_stream(reply_text):
            pcm.extend(chunk)
        return bytes(pcm)

    async def _synthesize_stream(self, reply_text: str) -> AsyncIterator[bytes]:
        """Stream a fully-known reply through sentence-chunked TTS, yielding PCM
        chunks incrementally (playback starts on the first chunk)."""
        async for chunk in self._stream_tts(sentence_chunk_stream(_once(reply_text))):
            yield chunk

    def _tts_for_turn(self) -> TTSProvider:
        tts: TTSProvider = self._tts
        if self._interruption is not None:
            # Barge-in safety: with an Interruption, per-sentence batch synthesis
            # is used so playback can stop between sentences.
            tts = StreamingTTSAdapter(self._tts, interruption=self._interruption)
        return tts

    async def _stream_tts(self, text: TextStream) -> AsyncIterator[bytes]:
        """Feed a text stream into streaming TTS, yielding resampled PCM chunks and
        recording TTS time-to-first-audio + total synthesis telemetry."""
        tts = self._tts_for_turn()
        started = time.monotonic()
        first = True
        async for audio in tts.synthesize_stream(text, VoiceSpec(language=self._language)):
            chunk = self._audio_to_pcm(audio)
            if first and chunk:
                first = False
                telemetry.record_tts_ttfb((time.monotonic() - started) * 1000.0)
            if chunk:
                yield chunk
        telemetry.record_tts_total((time.monotonic() - started) * 1000.0)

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
        speculative_reply: str | None = None,
        timings: dict[str, float] | None = None,
    ) -> AsyncIterator[tuple[bytes, TurnOutput | None]]:
        """Stream the reply: controller → template/LLM → sentence-chunked streaming TTS.

        Yields ``(pcm, None)`` for each audio chunk and, finally, ``(b"", TurnOutput)`` with the
        reply text + updated history. The LLM reply text is streamed (``stream_turn``) into the
        sentence chunker into streaming TTS, so TTS starts on the first sentence while the LLM is
        still generating. A tool call mid-stream falls back to the batch tool loop (tool calls
        precede text in practice, so no partial audio has been spoken).

        ``speculative_reply`` (optional) short-circuits the LLM with a server-vetted utterance
        produced from an interim transcript — only on an exact match with the final transcript and
        never for tool turns. ``timings`` (optional) records ``llm_first_token`` /
        ``tts_first_audio`` monotonic milestones for latency instrumentation.
        """
        decision = self._controller(transcript)

        if decision.escalate:
            async for pcm in self._synthesize_stream(HANDOFF_REPLY):
                self._mark(timings, "tts_first_audio")
                yield (pcm, None)
            yield (b"", TurnOutput(HANDOFF_REPLY, list(history), decision.route.value, guarded=True))
            return

        if decision.template_key is not None and self._templates is not None and tenant_id is not None:
            text = self._templates.get_text(tenant_id=tenant_id, key=decision.template_key)
            if text is not None:
                async for pcm in self._synthesize_stream(text):
                    self._mark(timings, "tts_first_audio")
                    yield (pcm, None)
                yield (b"", TurnOutput(text, list(history), decision.route.value, guarded=True, template_hit=True))
                return

        if speculative_reply:
            new_history = list(history)
            new_history.append({"role": "user", "content": transcript})
            new_history.append({"role": "assistant", "content": speculative_reply})
            async for pcm in self._synthesize_stream(speculative_reply):
                self._mark(timings, "tts_first_audio")
                yield (pcm, None)
            yield (b"", TurnOutput(speculative_reply, new_history, decision.route.value, guarded=True))
            return

        streamed: list[str] = []
        try:
            async for pcm in self._stream_tts(
                sentence_chunk_stream(self._llm_text_stream(transcript, list(history), streamed, timings)),
            ):
                self._mark(timings, "tts_first_audio")
                yield (pcm, None)
        except _ToolCallDetected:
            output = await self._llm_turn(decision, transcript, history, pending_results or [])
            async for pcm in self._synthesize_stream(output.reply_text):
                self._mark(timings, "tts_first_audio")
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
        timings: dict[str, float] | None = None,
    ) -> AsyncIterator[str]:
        """Yield streamed LLM text deltas; raise ``_ToolCallDetected`` on a tool call."""
        async for ev in self._agent.stream_respond(
            system_policy=self._policy, caller_turn=transcript, history=history,
        ):
            if ev.tool_calls:
                raise _ToolCallDetected(ev.tool_calls)
            if ev.delta:
                self._mark(timings, "llm_first_token")
                sink.append(ev.delta)
                yield ev.delta

    @staticmethod
    def _mark(timings: dict[str, float] | None, key: str) -> None:
        if timings is not None:
            timings.setdefault(key, time.monotonic())


class _ToolCallDetected(Exception):
    def __init__(self, tool_calls: list[Any]) -> None:
        self.tool_calls = tool_calls
        super().__init__("tool call detected mid-stream")
