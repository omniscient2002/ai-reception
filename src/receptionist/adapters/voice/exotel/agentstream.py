"""Exotel AgentStream session (doc §18): realtime bidirectional audio over
WebSocket. Receives raw PCM from the caller, runs STT -> LLM -> TTS, and sends
PCM back. Provider-agnostic: STT/LLM/TTS are injected behind ports.

Turn detection (buffering + VAD + adaptive end-of-turn) is delegated to
``AudioEngine`` (Phase 11); the post-STT turn (controller → template/LLM →
streaming TTS) is delegated to ``TurnPipeline`` (Phase 13.5).
"""
import base64
import json
import time
from collections.abc import AsyncIterator
from typing import Any

from receptionist.adapters.voice.exotel.audio_engine import AudioEngine
from receptionist.adapters.voice.livekit._audio import pcm_to_wav
from receptionist.conversation.agent import ConversationAgent, ToolExecutor, ToolResultView
from receptionist.conversation.interruption import Interruption
from receptionist.conversation.pipeline import TurnPipeline
from receptionist.conversation.speculation import SpeculationBudget
from receptionist.conversation.template_cache import ResponseTemplateCache
from receptionist.logging import get_logger
from receptionist.ports.canonical import AudioChunk, TranscribeConfig
from receptionist.ports.stt import STTProvider
from receptionist.ports.tts import TTSProvider

logger = get_logger()

# Max audio (seconds) kept for a single STT turn; Sarvam rejects > 30s.
MAX_TURN_SECONDS = 25


class AgentStreamSession:
    def __init__(self, *, agent: ConversationAgent, stt: STTProvider, tts: TTSProvider,
                 policy: str, language: str, sample_rate: int = 16000,
                 silence_ms: int = 500, early_end_ratio: float = 1.0,
                 execute_tool: ToolExecutor | None = None,
                 controller: Any | None = None,
                 templates: ResponseTemplateCache | None = None,
                 deadline_ms: float | None = None,
                 tenant_id: str | None = None,
                 interruption: Interruption | None = None,
                 speculation_budget: SpeculationBudget | None = None) -> None:
        self._agent = agent
        self._stt = stt
        self._tts = tts
        self._policy = policy
        self._language = language
        self._sample_rate = sample_rate
        self._execute_tool = execute_tool
        self._tenant_id = tenant_id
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

    def set_tenant_id(self, tenant_id: str) -> None:
        self._tenant_id = tenant_id

    def set_templates(self, templates: ResponseTemplateCache | None) -> None:
        self._pipeline.set_templates(templates)

    def on_start(self, start: dict[str, object]) -> None:
        self._stream_sid = str(start.get("stream_sid") or start.get("streamSid") or "")
        media_format = start.get("media_format") or start.get("mediaFormat") or {}
        rate = media_format.get("sample_rate", media_format.get("sampleRate"))
        if isinstance(rate, int) and rate in (8000, 16000, 24000):
            self._sample_rate = rate
        elif isinstance(rate, str) and rate.isdigit() and int(rate) in (8000, 16000, 24000):
            self._sample_rate = int(rate)
        self._engine.sample_rate = self._sample_rate
        logger.info(
            "agentstream_start", stream_sid=self._stream_sid,
            caller=start.get("from"), exotel_number=start.get("to"),
            sample_rate=self._sample_rate, media_format=media_format,
            start_keys=sorted(str(k) for k in start.keys()),
        )

    def on_media(self, payload: bytes) -> bool:
        """Buffer a PCM chunk and return True once the caller has been silent
        for long enough to end the turn (content-based VAD via AudioEngine)."""
        self._media_chunks += 1
        self._media_bytes += len(payload)
        now = time.monotonic()
        if self._media_chunks == 1 or now - self._last_media_log >= 1.0:
            self._last_media_log = now
            logger.info(
                "agentstream_media", stream_sid=self._stream_sid,
                chunk_bytes=len(payload), chunks=self._media_chunks,
                total_bytes=self._media_bytes,
            )

        verdict = self._engine.feed(payload)
        if verdict.ended:
            logger.info(
                "agentstream_silence", stream_sid=self._stream_sid,
                buffered_bytes=self._engine.buffered_bytes(),
                trailing_silence_ms=verdict.trailing_silence_ms,
                confidence=round(verdict.confidence, 3),
            )
        return verdict.ended

    def set_tool_executor(self, execute_tool: ToolExecutor) -> None:
        self._execute_tool = execute_tool
        self._pipeline.set_execute_tool(execute_tool)

    def has_audio(self) -> bool:
        return self._engine.has_audio()

    def buffered_bytes(self) -> int:
        return self._engine.buffered_bytes()

    async def process_turn(self) -> bytes:
        """Run one STT → LLM → TTS turn (streaming); returns PCM to send back (or b"")."""
        if not self._engine.has_audio():
            return b""
        # Keep only the trailing window (Sarvam STT rejects audio > 30s, and the
        # buffer accumulates the caller's silence between turns).
        max_samples = MAX_TURN_SECONDS * self._sample_rate
        pcm = self._engine.drain()[-max_samples * 2:]
        self._engine.reset()

        # Stage 1: STT (streaming when the adapter supports it, else batch WAV).
        stage = "stt"
        started = time.perf_counter()
        try:
            transcript_text = await self._transcribe(pcm)
        except Exception as exc:  # noqa: BLE001 - log and degrade, never crash the loop
            logger.warning(
                "agentstream_turn_failed", stream_sid=self._stream_sid, stage=stage,
                error=str(exc), pcm_bytes=len(pcm),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        if not transcript_text.strip():
            logger.info(
                "agentstream_stt", stream_sid=self._stream_sid, text_len=0, empty=True,
                pcm_bytes=len(pcm), latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        logger.info(
            "agentstream_stt", stream_sid=self._stream_sid, text_len=len(transcript_text),
            pcm_bytes=len(pcm), latency_ms=int((time.perf_counter() - started) * 1000),
        )

        # Stages 2+3: controller → template/LLM → sentence-chunked streaming TTS → PCM.
        stage = "pipeline"
        started = time.perf_counter()
        out = bytearray()
        final_output: Any | None = None
        try:
            async for pcm_chunk, output in self._pipeline.stream_speak(
                transcript=transcript_text, history=self._history,
                tenant_id=self._tenant_id, pending_results=self._pending_results,
            ):
                if pcm_chunk:
                    out.extend(pcm_chunk)
                if output is not None:
                    final_output = output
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
            return b""
        self._history = final_output.history
        logger.info(
            "agentstream_llm", stream_sid=self._stream_sid,
            reply_len=len(final_output.reply_text), guarded=final_output.guarded,
            route=final_output.route, template_hit=final_output.template_hit,
            tool_calls=list(final_output.tool_calls),
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        logger.info(
            "agentstream_tts", stream_sid=self._stream_sid, audio_bytes=len(out),
            dst_rate=self._sample_rate,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

        return bytes(out)

    async def _transcribe(self, pcm: bytes) -> str:
        """Transcribe the turn audio — streaming (interim + final) if supported, else batch."""
        cfg = TranscribeConfig(languages=[self._language])
        caps = getattr(self._stt, "capabilities", None)
        if caps is not None and caps.streaming_stt:
            text = ""
            async for tr in self._stt.transcribe_stream(self._chunk_stream(pcm), cfg):
                if tr.text.strip() and tr.is_final:
                    text = tr.text
            return text
        transcript = await self._stt.transcribe(pcm_to_wav(pcm, self._sample_rate, 1), cfg)
        return transcript.text

    @staticmethod
    async def _chunk_stream(pcm: bytes, size: int = 3200) -> AsyncIterator[AudioChunk]:
        for i in range(0, len(pcm), size):
            yield AudioChunk(data=pcm[i:i + size], sequence=i // size)

    def outgoing_media(self, pcm: bytes) -> str:
        return json.dumps({
            "event": "media",
            "stream_sid": self._stream_sid,
            "media": {"payload": base64.b64encode(pcm).decode("ascii")},
        })
