"""Exotel AgentStream session (doc §18): realtime bidirectional audio over
WebSocket. Receives raw PCM from the caller, runs STT -> LLM -> TTS, and sends
PCM back. Provider-agnostic: STT/LLM/TTS are injected behind ports.

Turn detection (buffering + VAD + adaptive end-of-turn) is delegated to
``AudioEngine`` (Phase 11); the post-STT turn (controller → template/LLM →
streaming TTS) is delegated to ``TurnPipeline`` (Phase 13.5).

Priority #1 (streaming STT): caller audio is fed to a persistent
``StreamingSTTSession`` *during* speech, interim transcripts are emitted and
(optionally) speculated on, and at end-of-turn the already-streamed transcript
is finalized instead of retranscribing the buffered audio. Batch STT remains the
fallback when native streaming is unavailable or the stream fails.
"""
import asyncio
import base64
import json
import re
import time
from contextlib import suppress
from typing import Any

from receptionist import telemetry
from receptionist.adapters.voice.exotel.audio_engine import AudioEngine
from receptionist.adapters.voice.livekit._audio import pcm_to_wav, resample_pcm16
from receptionist.conversation.agent import ConversationAgent, ToolExecutor, ToolResultView
from receptionist.conversation.interruption import Interruption
from receptionist.conversation.pipeline import TurnPipeline
from receptionist.conversation.speculation import SpeculationBudget, run_speculative
from receptionist.conversation.stt_stream import StreamingSTTSession
from receptionist.conversation.template_cache import ResponseTemplateCache
from receptionist.conversation.turn_identity import TurnIdentity
from receptionist.logging import get_logger
from receptionist.ports.canonical import TranscribeConfig, Transcript
from receptionist.ports.stt import STTProvider
from receptionist.ports.tts import TTSProvider

logger = get_logger()

# Max audio (seconds) kept for a single batch STT turn; Sarvam rejects > 30s.
MAX_TURN_SECONDS = 25

# How long to wait for the streaming final transcript before falling back to
# batch STT. Streaming finals arrive ~100-300ms after end-of-turn, but the tail
# is 1.1-2.0s; a 1s bound lets the normal final complete and fails over to the
# faster batch fallback (Sarvam) for the tail.
STT_FINAL_TIMEOUT_S = 1.0

# After the bot speaks, ignore inbound audio for this long past playback to swallow
# the echo tail (Exotel Track=both replays the bot's own audio into the inbound stream).
ECHO_COOLDOWN_S = 0.4

# Spoken when the LLM returns no text (reasoning-only/empty reply) so the caller never
# hears dead air. Kept short and language-neutral.
EMPTY_REPLY_FALLBACK = "I'm sorry, I didn't catch that. Could you please say it again?"

# Sentence-final punctuation: an interim ending with one of these is treated as a
# *complete* utterance for adaptive end-of-turn (a comma/connector keeps waiting).
_SENTENCE_FINAL = re.compile(r"[.!?।|]\s*$")

# Caller's first response after the greeting is a language choice; map it to a
# BCP-47 code the STT/TTS providers accept. Keyword match (Latin + native script).
_LANGUAGE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("hi-IN", ("hindi", "हिंदी", "हिन्दी", "hindustani", "हिंदुस्तानी")),
    ("te-IN", ("telugu", "తెలుగు")),
    ("en-IN", ("english", "angrezi", "अंग्रेज़ी", "ఇంగ్లీష్")),
)


def detect_language(text: str) -> str | None:
    """Return the language code the caller picked (``None`` if none matched)."""
    lowered = text.lower().strip()
    for lang, keywords in _LANGUAGE_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return lang
    return None


def _interim_complete(text: str) -> bool:
    """True when an interim transcript ends with sentence-final punctuation (or is
    empty), i.e. the caller's utterance is plausibly complete."""
    if not text:
        return True
    return bool(_SENTENCE_FINAL.search(text))


class AgentStreamSession:
    def __init__(self, *, agent: ConversationAgent, stt: STTProvider, tts: TTSProvider,
                 policy: str, language: str, sample_rate: int = 16000,
                 silence_ms: int = 500, early_end_ratio: float = 1.0,
                 fallback_stt: STTProvider | None = None,
                 execute_tool: ToolExecutor | None = None,
                 controller: Any | None = None,
                 templates: ResponseTemplateCache | None = None,
                 deadline_ms: float | None = None,
                 tenant_id: str | None = None,
                 interruption: Interruption | None = None,
                 speculation_budget: SpeculationBudget | None = None,
                 stt_final_timeout_s: float = STT_FINAL_TIMEOUT_S,
                 adaptive_floor_ms: float | None = 300.0,
                 interim_stability_ms: float = 150.0,
                 eot_wait_ms: float = 250.0) -> None:
        self._agent = agent
        self._stt = stt
        self._fallback_stt = fallback_stt
        self._tts = tts
        self._policy = policy
        self._language = language
        self._sample_rate = sample_rate
        self._execute_tool = execute_tool
        self._tenant_id = tenant_id
        self._interruption = interruption
        self._speculation_budget = speculation_budget
        self._stt_final_timeout_s = stt_final_timeout_s
        self._adaptive_floor_ms = adaptive_floor_ms
        self._interim_stability_ms = interim_stability_ms
        self._eot_wait_ms = eot_wait_ms
        self._eot_grace_deadline: float | None = None
        self._last_interim_at: float | None = None
        self._last_interim_text = ""
        self._final_arrived = False
        self._engine = AudioEngine(
            sample_rate=sample_rate, silence_ms=silence_ms, early_end_ratio=early_end_ratio,
        )
        self._pipeline = TurnPipeline(
            agent=agent, tts=tts, policy=policy, language=language, sample_rate=sample_rate,
            controller=controller, templates=templates, execute_tool=execute_tool,
            deadline_ms=deadline_ms, interruption=interruption,
            speculation_budget=speculation_budget,
        )
        self._stream_sid = ""
        self._history: list[dict[str, object]] = []
        self._pending_results: list[ToolResultView] = []
        self._media_chunks = 0
        self._media_bytes = 0
        self._last_media_log = 0.0

        # Streaming STT (Priority #1) state.
        caps = getattr(stt, "capabilities", None)
        self._streaming_stt = bool(caps is not None and caps.streaming_stt)
        self._stt_session: StreamingSTTSession | None = None
        self._stt_target_rate: int | None = None

        # Turn identity + optional speculation on interim transcripts.
        self._turn_counter = 0
        self._spec_result: tuple[TurnIdentity, str, str] | None = None
        self._spec_interruption: Interruption | None = None
        self._spec_task: Any = None

        # Live barge-in signal: created fresh each turn so the caller can interrupt
        # streaming playback (TTS aborts between sentences; the route stops sending).
        self._live_interruption: Interruption | None = None

        # Language-choice phase: the greeting offers English/Hindi/Telugu; the first
        # non-empty caller turn is treated as the choice and switches STT+TTS thereafter.
        self._awaiting_language = True

        # Echo/barge-in gate: inbound audio is ignored until this monotonic deadline.
        # Exotel's Voicebot applet defaults to Track=both, so the bot's own voice is
        # echoed back into the inbound stream; without a gate the bot transcribes its
        # own reply and loops forever.
        self._mute_until = 0.0

        # Latency instrumentation (monotonic timestamps, ms deltas logged per turn).
        self._timings: dict[str, float] = {}

    def set_tenant_id(self, tenant_id: str) -> None:
        self._tenant_id = tenant_id

    def set_templates(self, templates: ResponseTemplateCache | None) -> None:
        self._pipeline.set_templates(templates)

    async def switch_language(self, language: str) -> None:
        """Switch STT + TTS to ``language`` after the caller picks it: update the TTS
        pipeline and recreate the persistent streaming STT session with the new config."""
        if language == self._language:
            return
        self._language = language
        self._pipeline.set_language(language)
        old = self._stt_session
        self._stt_session = None
        if old is not None:
            await old.close()
        self._start_streaming_session()
        logger.info("agentstream_language", stream_sid=self._stream_sid, language=language)

    def on_start(self, start: dict[str, object]) -> None:
        self._stream_sid = str(start.get("stream_sid") or start.get("streamSid") or "")
        media_format = start.get("media_format") or start.get("mediaFormat") or {}
        rate = media_format.get("sample_rate", media_format.get("sampleRate"))
        if isinstance(rate, int) and rate in (8000, 16000, 24000):
            self._sample_rate = rate
        elif isinstance(rate, str) and rate.isdigit() and int(rate) in (8000, 16000, 24000):
            self._sample_rate = int(rate)
        self._engine.sample_rate = self._sample_rate
        self._pipeline.set_sample_rate(self._sample_rate)
        self._start_streaming_session()
        logger.info(
            "agentstream_start", stream_sid=self._stream_sid,
            caller=start.get("from"), exotel_number=start.get("to"),
            sample_rate=self._sample_rate, media_format=media_format,
            streaming_stt=self._streaming_stt,
            start_keys=sorted(str(k) for k in start.keys()),
        )

    def _start_streaming_session(self) -> None:
        """Create and start the persistent streaming STT session (no-op for
        batch-only providers). The adapter's declared input sample rate becomes
        the resample target for negotiated telephony rates (8k/24k → adapter)."""
        if not self._streaming_stt:
            return
        if self._stt_session is not None and not self._stt_session.closed:
            return
        declared = getattr(self._stt, "sample_rate", None)
        self._stt_target_rate = int(declared) if declared else self._sample_rate
        self._stt_session = StreamingSTTSession(
            self._stt,
            TranscribeConfig(languages=[self._language]),
            on_interim=self._on_interim,
            on_final=self._on_final,
        )
        self._stt_session.start()

    async def close(self) -> None:
        """Tear the streaming session down (call termination / reconnect)."""
        if self._stt_session is not None:
            await self._stt_session.close()
            self._stt_session = None
        spec = self._spec_task
        self._spec_task = None
        if spec is not None and not getattr(spec, "done", lambda: True)():
            spec.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await spec

    def on_media(self, payload: bytes) -> bool:
        """Buffer a PCM chunk and return True once the caller has been silent
        for long enough to end the turn (content-based VAD via AudioEngine).
        Streaming STT (when available) is fed the chunk in real time — resampled
        to the adapter's rate — never blocking on network."""
        if time.monotonic() < self._mute_until:
            return False  # echo/barge-in gate: ignore audio while the bot is speaking
        self._media_chunks += 1
        self._media_bytes += len(payload)
        original = payload
        now = time.monotonic()
        if self._media_chunks == 1 or now - self._last_media_log >= 1.0:
            self._last_media_log = now
            logger.info(
                "agentstream_media", stream_sid=self._stream_sid,
                chunk_bytes=len(payload), chunks=self._media_chunks,
                total_bytes=self._media_bytes,
            )

        if self._stt_session is not None:
            if self._stt_target_rate and self._stt_target_rate != self._sample_rate:
                payload = resample_pcm16(payload, self._sample_rate, self._stt_target_rate)
            self._stt_session.feed(payload)

        had_voice = self._engine.has_voice
        # The engine (VAD/end-of-turn) operates on the *negotiated* telephony rate;
        # it must not receive the STT-resampled buffer or its silence timing skews.
        verdict = self._engine.feed(original)
        if not had_voice and self._engine.has_voice:
            self._timings = {}  # new utterance: reset per-turn instrumentation
            self._last_interim_at = None
            self._last_interim_text = ""
            self._final_arrived = False
            self._eot_grace_deadline = None
            self._record("speech_start")
            # Barge-in: caller started speaking while a reply was playing → abort it.
            if self._live_interruption is not None and not self._live_interruption.cancelled:
                self._live_interruption.request()
        ended = self._eot_decision(verdict)
        if ended:
            self._record("speech_end")
            logger.info(
                "agentstream_silence", stream_sid=self._stream_sid,
                buffered_bytes=self._engine.buffered_bytes(),
                trailing_silence_ms=verdict.trailing_silence_ms,
                confidence=round(verdict.confidence, 3),
            )
        return ended

    def _eot_decision(self, verdict: Any) -> bool:
        """End-of-turn decision: conservative floor → adaptive early cut, plus a
        bounded *wait* when the floor is reached but the interim is incomplete."""
        if verdict.trailing_silence_ms == 0:
            # Voice in this chunk: caller resumed speaking → cancel any wait.
            self._eot_grace_deadline = None

        if self._eot_grace_deadline is not None:
            # Waiting for a better interim before EoT (bounded by W_max).
            if time.monotonic() >= self._eot_grace_deadline:
                self._eot_grace_deadline = None
                self._record("eot_wait_expired")
                return True
            if self._interim_routable():
                self._eot_grace_deadline = None
                self._record("eot_wait_hit")
                return True
            return False

        if verdict.ended:
            # Conservative floor reached.
            if self._should_wait_for_interim():
                self._eot_grace_deadline = time.monotonic() + self._eot_wait_ms / 1000.0
                self._record("eot_wait_start")
                self._engine.reset_end()
                return False
            return True

        if not self._engine.ended and self._adaptive_end(verdict):
            self._engine.mark_ended()
            return True
        return False

    def _should_wait_for_interim(self) -> bool:
        """Delay EoT to let the streaming STT emit a routable interim — only when
        the interim is non-empty-but-not-yet-routable (a partial transcript likely
        to complete) and the provider is healthy."""
        if self._eot_wait_ms <= 0:
            return False
        if self._stt_session is None or self._stt_session.failed:
            return False
        if not self._last_interim_text.strip():
            return False  # nothing to improve on
        return not self._interim_routable()

    def _interim_routable(self) -> bool:
        """True when the current interim routes to a deterministic template (i.e.
        it is a confident template turn that can drive safe early TTS)."""
        return self._pipeline.provisional_template(self._last_interim_text.strip(), self._tenant_id) is not None

    def _adaptive_end(self, verdict: Any) -> bool:
        """Adaptive early end-of-turn: fire before the conservative silence floor
        when the caller has been silent past ``adaptive_floor_ms`` AND the
        streaming STT signals the utterance is complete — either Deepgram has
        finalized a segment, or the interim is stable *and* sentence-complete.
        A mid-sentence hesitation (no final, trailing-comma interim) keeps
        waiting for the full floor. Disabled when there is no streaming STT."""
        floor = self._adaptive_floor_ms
        if floor is None or self._stt_session is None:
            return False
        if not self._engine.has_voice:
            return False  # no voice detected this turn → nothing to end
        if verdict.trailing_silence_ms < floor:
            return False
        if self._final_arrived:
            return True
        if self._last_interim_at is None:
            return False
        if (time.monotonic() - self._last_interim_at) * 1000.0 < self._interim_stability_ms:
            return False  # interim still updating → caller may still be speaking
        return _interim_complete(self._last_interim_text)

    def set_tool_executor(self, execute_tool: ToolExecutor) -> None:
        self._execute_tool = execute_tool
        self._pipeline.set_execute_tool(execute_tool)

    def has_audio(self) -> bool:
        return self._engine.has_audio()

    def buffered_bytes(self) -> int:
        return self._engine.buffered_bytes()

    async def process_turn(self) -> bytes:
        """Run one STT → LLM → TTS turn (streaming); returns PCM to send back (or b"").

        Early-TTS optimization: when the stable interim routes to a *deterministic
        template* (authoritative tenant text — no tools/LLM/fabrication), its TTS
        is started concurrently with the STT-final wait. On a final↔interim route
        match the provisional PCM is kept; on mismatch it is discarded and the turn
        is re-rendered from the final (never a provisional business effect)."""
        if not self._engine.has_audio():
            return b""
        self._turn_counter += 1
        # A fresh barge-in signal per turn: caller speech during playback aborts
        # streaming TTS (between sentences) and stops the route from sending more.
        self._live_interruption = Interruption()
        self._pipeline.set_interruption(self._live_interruption)
        # Drain the VAD buffer (bounds memory + feeds the batch fallback). Keep
        # only the trailing window (Sarvam STT rejects audio > 30s).
        max_samples = MAX_TURN_SECONDS * self._sample_rate
        pcm = self._engine.drain()[-max_samples * 2:]
        self._engine.reset()

        # Early TTS (template-only, safe): start before the STT final is known.
        provisional_template: str | None = None
        early_task: asyncio.Task[tuple[bytes, Any | None]] | None = None
        early_timings: dict[str, float] = {}
        if self._streaming_stt:
            interim = self._last_interim_text.strip()
            if interim:
                provisional_template = self._pipeline.provisional_template(interim, self._tenant_id)
                if provisional_template is not None:
                    self._record("provisional_tts_start")
                    early_task = asyncio.create_task(self._stream_turn(interim, None, timings=early_timings))

        # Stage 1: STT. Prefer the already-streamed final transcript; fall back
        # to batch transcription of the drained buffer when streaming is
        # unavailable, failed, or slow.
        stage = "stt"
        started = time.perf_counter()
        transcript_text = ""
        try:
            transcript_text = await self._finalize_transcript(pcm)
        except Exception as exc:  # noqa: BLE001 - log and degrade, never crash the loop
            await self._cancel_early(early_task)
            logger.warning(
                "agentstream_turn_failed", stream_sid=self._stream_sid, stage=stage,
                error=str(exc), pcm_bytes=len(pcm),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        if not transcript_text.strip():
            await self._cancel_early(early_task)
            logger.info(
                "agentstream_stt", stream_sid=self._stream_sid, text_len=0, empty=True,
                pcm_bytes=len(pcm), latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        self._record("stt_final")
        logger.info(
            "agentstream_stt", stream_sid=self._stream_sid, text_len=len(transcript_text),
            pcm_bytes=len(pcm), latency_ms=int((time.perf_counter() - started) * 1000),
        )

        # Language-choice phase: the greeting offered English/Hindi/Telugu; switch on
        # the first non-empty caller turn, then stay in that language for the call.
        if self._awaiting_language:
            self._awaiting_language = False
            chosen = detect_language(transcript_text)
            if chosen is not None:
                await self.switch_language(chosen)

        # Optional speculation: reuse a draft when it exactly matches the final.
        speculative_reply = self._take_speculation_if_hit(transcript_text)

        # Stages 2+3: reconcile early TTS, else controller → template/LLM → streaming TTS → PCM.
        stage = "pipeline"
        started = time.perf_counter()
        final_template = self._pipeline.provisional_template(transcript_text, self._tenant_id)
        early_hit = False
        if early_task is not None and provisional_template == final_template:
            # Match: the provisional template response is the final response.
            try:
                out, final_output = await early_task
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "agentstream_turn_failed", stream_sid=self._stream_sid, stage=stage,
                    error=str(exc), latency_ms=int((time.perf_counter() - started) * 1000),
                )
                return b""
            early_hit = True
            if early_timings.get("tts_first_audio") is not None:
                self._timings["provisional_tts_first_audio"] = early_timings["tts_first_audio"]
        else:
            # Mismatch (or no early TTS): discard provisional, render from final.
            await self._cancel_early(early_task)
            if early_task is not None:
                self._record("early_tts_mismatch")
                self._timings.pop("tts_first_audio", None)
                self._timings.pop("llm_first_token", None)
            try:
                out, final_output = await self._stream_turn(
                    transcript_text, speculative_reply, timings=self._timings,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "agentstream_turn_failed", stream_sid=self._stream_sid, stage=stage,
                    error=str(exc), latency_ms=int((time.perf_counter() - started) * 1000),
                )
                return b""

        if final_output is None or not final_output.reply_text:
            logger.info(
                "agentstream_llm", stream_sid=self._stream_sid, reply_len=0, empty=True,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            # Degrade to a polite re-prompt rather than dead air.
            fallback = await self._pipeline.synthesize(EMPTY_REPLY_FALLBACK)
            self.note_outbound(fallback)
            return fallback
        self._history = final_output.history
        logger.info(
            "agentstream_llm", stream_sid=self._stream_sid,
            reply_len=len(final_output.reply_text), guarded=final_output.guarded,
            route=final_output.route, template_hit=final_output.template_hit,
            speculative=speculative_reply is not None,
            early_tts=("hit" if early_hit else ("miss" if early_task is not None else "none")),
            tool_calls=list(final_output.tool_calls),
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        logger.info(
            "agentstream_tts", stream_sid=self._stream_sid, audio_bytes=len(out),
            dst_rate=self._sample_rate,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        self._log_timings()

        self.note_outbound(out)
        return out

    async def _stream_turn(
        self, transcript: str, speculative_reply: str | None, *, timings: dict[str, float],
    ) -> tuple[bytes, Any | None]:
        """Drive the pipeline for one transcript, collecting PCM + the TurnOutput."""
        out = bytearray()
        final_output: Any | None = None
        async for pcm_chunk, output in self._pipeline.stream_speak(
            transcript=transcript, history=self._history,
            tenant_id=self._tenant_id, pending_results=self._pending_results,
            speculative_reply=speculative_reply, timings=timings,
        ):
            if pcm_chunk:
                out.extend(pcm_chunk)
            if output is not None:
                final_output = output
        return bytes(out), final_output

    @staticmethod
    async def _cancel_early(task: asyncio.Task[Any] | None) -> None:
        """Cancel a provisional early-TTS task and await it (no pending-task leak)."""
        if task is None:
            return
        task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await task

    async def _finalize_transcript(self, pcm: bytes) -> str:
        """Return the turn's authoritative transcript.

        The streaming session is finalized to mark the turn boundary (its interims
        already drove early TTS), but when a dedicated batch fallback (Sarvam) is
        wired, it becomes the authoritative final — it is faster (P50 ~267ms vs
        ~323ms), more consistent (P95 ~471ms vs 900-2000ms), and more accurate than
        the Deepgram streaming final (`scripts/benchmark_stt_tail.py`). Without a
        fallback, the streaming final is used (with timeout), then the primary batch."""
        session = self._stt_session
        if session is not None and not session.closed:
            self._record("eot")
            session.finalize()
        if self._fallback_stt is not None:
            return await self._transcribe(pcm)
        if session is not None and not session.closed:
            text = await session.await_final(self._stt_final_timeout_s)
            if text.strip():
                return text
            reason = "turn_failed" if session.turn_failed else "no_final"
            logger.info(
                "agentstream_stt_fallback", stream_sid=self._stream_sid,
                reason=reason, dropped_chunks=session.dropped_chunks,
            )
            if session.turn_failed:
                telemetry.count_stt_stream_failure("turn_failed")
            telemetry.count_stt_stream_drop(session.dropped_chunks)
        return await self._transcribe(pcm)

    async def _transcribe(self, pcm: bytes) -> str:
        """Batch transcribe the drained buffer (safe fallback when streaming is
        unavailable, failed, or slow). Prefers the dedicated batch fallback
        provider (Sarvam, fastest + most accurate one-shot) over the streaming
        provider's own batch path."""
        cfg = TranscribeConfig(languages=[self._language])
        provider = self._fallback_stt or self._stt
        transcript = await provider.transcribe(pcm_to_wav(pcm, self._sample_rate, 1), cfg)
        return transcript.text

    def _record(self, name: str) -> None:
        self._timings.setdefault(name, time.monotonic())

    def _log_timings(self) -> None:
        t = self._timings
        speech_end = t.get("speech_end")
        # The first audio is the provisional TTS first-audio on an early-TTS hit,
        # else the final-path TTS first-audio.
        first_audio = t.get("provisional_tts_first_audio") or t.get("tts_first_audio")
        fmr = (first_audio - speech_end) * 1000 if speech_end is not None and first_audio is not None else None

        def delta_ms(start: str, end: str) -> int | None:
            a, b = t.get(start), t.get(end)
            return int((b - a) * 1000) if a is not None and b is not None else None

        eot_to_final = delta_ms("speech_end", "stt_final")
        interim_latency = delta_ms("speech_start", "first_stt_partial")
        eot_wait = delta_ms("eot_wait_start", "eot_wait_hit") or delta_ms("eot_wait_start", "eot_wait_expired")
        if fmr is not None:
            telemetry.record_fmr(fmr)
        if eot_to_final is not None:
            telemetry.record_stt_eot_to_final(float(eot_to_final))
        if interim_latency is not None:
            telemetry.record_stt_interim_latency(float(interim_latency))

        logger.info(
            "agentstream_latency", stream_sid=self._stream_sid,
            speech_to_first_partial_ms=interim_latency,
            speech_duration_ms=delta_ms("speech_start", "speech_end"),
            eot_to_final_ms=eot_to_final,
            eot_wait_ms=eot_wait,
            llm_first_token_ms=delta_ms("speech_end", "llm_first_token"),
            tts_first_audio_ms=delta_ms("speech_end", "tts_first_audio"),
            provisional_tts_ttfb_ms=delta_ms("provisional_tts_start", "provisional_tts_first_audio"),
            fmr_ms=int(fmr) if fmr is not None else None,
            streaming_stt=self._streaming_stt,
            dropped_chunks=(self._stt_session.dropped_chunks if self._stt_session is not None else 0),
        )

    # --- interim transcripts → speculation (optional, budget-capped, no tools) ---

    def _on_interim(self, tr: Transcript) -> None:
        self._record("first_stt_partial")
        self._last_interim_text = tr.text.strip()
        self._last_interim_at = time.monotonic()
        self._maybe_speculate(tr)

    def _on_final(self, tr: Transcript) -> None:
        # A finalized segment is a strong "utterance complete" signal for the
        # adaptive end-of-turn.
        self._final_arrived = True

    def _identity_for_turn(self) -> TurnIdentity:
        return TurnIdentity(call_id=self._stream_sid, turn_id=str(self._turn_counter + 1))

    def _maybe_speculate(self, tr: Transcript) -> None:
        budget = self._speculation_budget
        if budget is None or budget.exhausted:
            return
        text = tr.text.strip()
        if not text:
            return
        # Cancel the prior hypothesis's draft; stamp a fresh transcript version.
        if self._spec_interruption is not None:
            self._spec_interruption.request()
        self._spec_interruption = Interruption()
        identity = self._identity_for_turn().new_hypothesis(hypothesis_id=str(tr.sequence))
        self._spec_task = asyncio.create_task(self._run_speculation(text, identity, self._spec_interruption))

    async def _run_speculation(self, text: str, identity: TurnIdentity, interruption: Interruption) -> None:
        cancelled, reply = await run_speculative(
            lambda: self._draft_speculative_reply(text),
            interruption=interruption,
            budget=self._speculation_budget,
        )
        if cancelled or not reply:
            return
        self._spec_result = (identity, text, reply)

    async def _draft_speculative_reply(self, text: str) -> str:
        """A speculative *utterance only*: abort on any tool call so speculation
        can never produce a mutating action (rule #7)."""
        chunks: list[str] = []
        async for ev in self._agent.stream_respond(
            system_policy=self._policy, caller_turn=text, history=self._history,
        ):
            if ev.tool_calls:
                return ""
            if ev.delta:
                chunks.append(ev.delta)
        return "".join(chunks)

    def _take_speculation_if_hit(self, final_text: str) -> str | None:
        """Return a speculative reply only on an exact match with the final
        transcript (a conservative hit criterion: never reuses a stale draft)."""
        if self._spec_result is None:
            return None
        _identity, source, reply = self._spec_result
        self._spec_result = None
        return reply if source == final_text else None

    def outgoing_media(self, pcm: bytes) -> str:
        return json.dumps({
            "event": "media",
            "stream_sid": self._stream_sid,
            "media": {"payload": base64.b64encode(pcm).decode("ascii")},
        })

    async def speak_text(self, text: str) -> bytes:
        """Synthesize an arbitrary utterance (e.g. the opening greeting) and return
        PCM resampled to the negotiated rate — used to greet the caller on connect."""
        return await self._pipeline.synthesize(text)

    def note_outbound(self, pcm: bytes) -> None:
        """Gate inbound audio for the playback duration of ``pcm`` plus the echo-tail
        cooldown (Exotel Track=both replays outbound audio into the inbound stream)."""
        if not pcm:
            return
        dur = len(pcm) / (self._sample_rate * 2)
        deadline = time.monotonic() + dur + ECHO_COOLDOWN_S
        if deadline > self._mute_until:
            self._mute_until = deadline

    @property
    def live_interruption(self) -> Interruption | None:
        """The current turn's barge-in signal (created in ``process_turn``)."""
        return self._live_interruption

    def clear_event(self) -> str:
        """Outbound ``clear`` event: tell Exotel to discard queued playback (barge-in)."""
        return json.dumps({"event": "clear", "stream_sid": self._stream_sid})
