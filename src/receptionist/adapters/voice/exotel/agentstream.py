"""Exotel AgentStream session (doc §18): realtime bidirectional audio over
WebSocket. Receives raw PCM from the caller, runs STT -> LLM -> TTS, and sends
PCM back. Provider-agnostic: STT/LLM/TTS are injected behind ports.
"""
import base64
import json
import time
from array import array
from typing import Any

from receptionist.adapters.voice.livekit._audio import pcm_to_wav, resample_pcm16, wav_to_pcm
from receptionist.conversation.agent import (
    ConversationAgent,
    ToolExecutor,
    ToolResultView,
    handle_turn,
    run_turn,
)
from receptionist.logging import get_logger
from receptionist.ports.canonical import TranscribeConfig, VoiceSpec
from receptionist.ports.stt import STTProvider
from receptionist.ports.tts import TTSProvider

logger = get_logger()

# PCM16 amplitude above which a sample counts as "voice" (not line silence).
_VOICE_THRESHOLD = 500

# Max audio (seconds) kept for a single STT turn; Sarvam rejects > 30s.
MAX_TURN_SECONDS = 25


def _has_voice(payload: bytes) -> bool:
    samples = array("h")
    samples.frombytes(payload)
    return any(abs(s) > _VOICE_THRESHOLD for s in samples)


class AgentStreamSession:
    def __init__(self, *, agent: ConversationAgent, stt: STTProvider, tts: TTSProvider,
                 policy: str, language: str, sample_rate: int = 16000,
                 silence_ms: int = 500, execute_tool: ToolExecutor | None = None) -> None:
        self._agent = agent
        self._stt = stt
        self._tts = tts
        self._policy = policy
        self._language = language
        self._sample_rate = sample_rate
        self._silence_ms = silence_ms
        self._silence_samples = max(1, int(silence_ms * sample_rate / 1000))
        self._execute_tool = execute_tool
        self._stream_sid = ""
        self._buffer = bytearray()
        self._history: list[dict[str, Any]] = []
        self._pending_results: list[ToolResultView] = []
        self._media_chunks = 0
        self._media_bytes = 0
        self._last_media_log = 0.0
        self._had_voice = False
        self._trailing_silence = 0
        self._ready_signaled = False

    def on_start(self, start: dict[str, Any]) -> None:
        self._stream_sid = str(start.get("stream_sid") or start.get("streamSid") or "")
        media_format = start.get("media_format") or start.get("mediaFormat") or {}
        rate = media_format.get("sample_rate", media_format.get("sampleRate"))
        if isinstance(rate, int) and rate in (8000, 16000, 24000):
            self._sample_rate = rate
        elif isinstance(rate, str) and rate.isdigit() and int(rate) in (8000, 16000, 24000):
            self._sample_rate = int(rate)
        self._silence_samples = max(1, int(self._silence_ms * self._sample_rate / 1000))
        logger.info(
            "agentstream_start", stream_sid=self._stream_sid,
            caller=start.get("from"), exotel_number=start.get("to"),
            sample_rate=self._sample_rate, media_format=media_format,
            start_keys=sorted(start.keys()),
        )

    def on_media(self, payload: bytes) -> bool:
        """Buffer a PCM chunk and return True once the caller has been silent
        for long enough to end the turn (content-based VAD)."""
        self._buffer.extend(payload)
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

        if _has_voice(payload):
            self._had_voice = True
            self._trailing_silence = 0
        else:
            self._trailing_silence += len(payload) // 2  # 16-bit mono samples

        if (self._had_voice and not self._ready_signaled
                and self._trailing_silence >= self._silence_samples):
            self._ready_signaled = True
            logger.info(
                "agentstream_silence", stream_sid=self._stream_sid,
                buffered_bytes=self.buffered_bytes(),
                trailing_silence_ms=int(self._trailing_silence * 1000 / self._sample_rate),
            )
            return True
        return False

    def set_tool_executor(self, execute_tool: ToolExecutor) -> None:
        self._execute_tool = execute_tool

    def has_audio(self) -> bool:
        return len(self._buffer) > 0

    def buffered_bytes(self) -> int:
        return len(self._buffer)

    async def process_turn(self) -> bytes:
        """Run one STT -> LLM -> TTS turn; returns PCM to send back (or b"")."""
        if not self._buffer:
            return b""
        # Keep only the trailing window (Sarvam STT rejects audio > 30s, and the
        # buffer accumulates the caller's silence between turns).
        max_samples = MAX_TURN_SECONDS * self._sample_rate
        pcm = bytes(self._buffer[-max_samples * 2:])
        self._buffer = bytearray()
        self._had_voice = False
        self._trailing_silence = 0
        self._ready_signaled = False

        # Stage 1: PCM -> WAV -> STT
        stage = "stt"
        started = time.perf_counter()
        try:
            wav = pcm_to_wav(pcm, self._sample_rate, 1)
            transcript = await self._stt.transcribe(wav, TranscribeConfig(languages=[self._language]))
        except Exception as exc:  # noqa: BLE001 - log and degrade, never crash the loop
            logger.warning(
                "agentstream_turn_failed", stream_sid=self._stream_sid, stage=stage,
                error=str(exc), pcm_bytes=len(pcm),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        if not transcript.text.strip():
            logger.info(
                "agentstream_stt", stream_sid=self._stream_sid, text_len=0, empty=True,
                pcm_bytes=len(pcm), latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        logger.info(
            "agentstream_stt", stream_sid=self._stream_sid, text_len=len(transcript.text),
            pcm_bytes=len(pcm), latency_ms=int((time.perf_counter() - started) * 1000),
        )

        # Stage 2: transcript -> LLM (+ tool loop when wired)
        stage = "llm"
        started = time.perf_counter()
        try:
            if self._execute_tool is not None:
                turn, self._history = await run_turn(
                    self._agent, system_policy=self._policy, caller_turn=transcript.text,
                    history=self._history, execute_tool=self._execute_tool,
                )
            else:
                turn = await handle_turn(
                    self._agent, system_policy=self._policy, caller_turn=transcript.text,
                    history=self._history, tool_results=self._pending_results,
                )
                if turn.reply_text:
                    self._history.append({"role": "user", "content": transcript.text})
                    self._history.append({"role": "assistant", "content": turn.reply_text})
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "agentstream_turn_failed", stream_sid=self._stream_sid, stage=stage,
                error=str(exc), latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        if not turn.reply_text:
            logger.info(
                "agentstream_llm", stream_sid=self._stream_sid, reply_len=0, empty=True,
                tool_calls=[tc.name for tc in turn.tool_calls],
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        logger.info(
            "agentstream_llm", stream_sid=self._stream_sid,
            reply_len=len(turn.reply_text), guarded=turn.guarded,
            tool_calls=[tc.name for tc in turn.tool_calls],
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

        # Stage 3: LLM reply -> TTS -> PCM
        stage = "tts"
        started = time.perf_counter()
        try:
            audio = await self._tts.synthesize(turn.reply_text, VoiceSpec(language=self._language))
            out_pcm, src_rate, _ = wav_to_pcm(audio.audio)
            out_pcm = resample_pcm16(out_pcm, src_rate, self._sample_rate)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "agentstream_turn_failed", stream_sid=self._stream_sid, stage=stage,
                error=str(exc), latency_ms=int((time.perf_counter() - started) * 1000),
            )
            return b""
        logger.info(
            "agentstream_tts", stream_sid=self._stream_sid, audio_bytes=len(out_pcm),
            src_rate=src_rate, dst_rate=self._sample_rate,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

        return out_pcm

    def outgoing_media(self, pcm: bytes) -> str:
        return json.dumps({
            "event": "media",
            "stream_sid": self._stream_sid,
            "media": {"payload": base64.b64encode(pcm).decode("ascii")},
        })
