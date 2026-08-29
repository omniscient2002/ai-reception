"""STT streaming-vs-batch finalization benchmark (Priority #1).

Drives ``AgentStreamSession`` over a simulated caller turn and compares the
end-of-turn → final-transcript latency (``eot_to_final_ms``) between:

  OLD  — batch STT: full-buffer upload + transcribe only after the caller stops
  NEW  — streaming STT: audio streamed *during* speech, final flushed at EoT

This is **NOT a production claim**: provider latencies are injected (the STT
flush vs. full-transcribe times are planning numbers). Only the orchestration
overhead and the finalization-latency *delta* are real. It exercises the actual
``_finalize_transcript`` code path (streaming session vs. batch fallback).

Run: ``PYTHONPATH=src python scripts/benchmark_stt_streaming.py``
"""

from __future__ import annotations

import asyncio
import json
import struct
import time
from collections.abc import AsyncIterator
from typing import Any

from receptionist.adapters.voice.exotel.agentstream import AgentStreamSession
from receptionist.conversation.agent import ConversationAgent
from receptionist.evals.latency import percentile
from receptionist.ports.canonical import (
    AudioChunk,
    LLMTurnRequest,
    LLMTurnResult,
    SynthesizedAudio,
    TranscribeConfig,
    Transcript,
    TransportCapabilities,
    VoiceSpec,
)
from receptionist.ports.stt import materialize_stt_stream

# Injected provider latencies (ms) — representative planning numbers, not measured.
BATCH_STT_MS = 800.0        # full-buffer transcribe after speech end (Sarvam-class)
STREAM_FLUSH_MS = 150.0     # final flush after CloseStream (Deepgram-class)
TURNS = 30

_FINAL_TEXT = "what are your opening hours"


def _voice_chunk() -> bytes:
    return struct.pack("<320h", *([3000] * 320))


def _silence_chunk() -> bytes:
    return b"\x00\x00" * 320


class _InstantLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text="Open 9 to 6.")

    def stream_turn(self, req: LLMTurnRequest) -> AsyncIterator[Any]:
        from receptionist.ports.llm import materialize_stream

        return materialize_stream(self.complete_turn, req)


class _InstantTTS:
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        return SynthesizedAudio(audio=b"\x00\x00" * 800, format="raw", sample_rate=16000)

    def synthesize_stream(self, text: Any, voice: VoiceSpec) -> AsyncIterator[SynthesizedAudio]:
        from receptionist.ports.tts import materialize_tts_stream

        return materialize_tts_stream(self.synthesize, text, voice)


class _BatchSTT:
    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        await asyncio.sleep(BATCH_STT_MS / 1000.0)
        return Transcript(text=_FINAL_TEXT, is_final=True)

    def transcribe_stream(
        self, audio: AsyncIterator[AudioChunk], cfg: TranscribeConfig
    ) -> AsyncIterator[Transcript]:
        return materialize_stt_stream(self.transcribe, audio, cfg)


class _StreamingSTT:
    capabilities = TransportCapabilities(streaming_stt=True)

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        await asyncio.sleep(BATCH_STT_MS / 1000.0)
        return Transcript(text=_FINAL_TEXT, is_final=True)

    async def transcribe_stream(
        self, audio: AsyncIterator[AudioChunk], cfg: TranscribeConfig
    ) -> AsyncIterator[Transcript]:
        async for _ in audio:
            # interim transcript emitted during speech (no finalization cost yet)
            yield Transcript(text="what are your", is_final=False)
        await asyncio.sleep(STREAM_FLUSH_MS / 1000.0)
        yield Transcript(text=_FINAL_TEXT, is_final=True)


async def _run_turn(stt: Any) -> float:
    session = AgentStreamSession(
        agent=ConversationAgent(_InstantLLM()), stt=stt, tts=_InstantTTS(),
        policy="p", language="en-IN", sample_rate=16000, silence_ms=500,
    )
    session.on_start({"stream_sid": "bench"})

    # ~1 s of voiced audio, streamed in 20 ms chunks (the event loop yields so the
    # streaming session worker transmits audio while the caller is still speaking).
    for _ in range(50):
        session.on_media(_voice_chunk())
        await asyncio.sleep(0)
    # trailing silence until content-based VAD declares end-of-turn.
    for _ in range(40):
        if session.on_media(_silence_chunk()):
            break
        await asyncio.sleep(0)

    await session.process_turn()
    await session.close()
    t = session._timings
    return (t["stt_final"] - t["speech_end"]) * 1000.0


def _report(values: list[float]) -> dict[str, float]:
    return {
        "p50": round(percentile(values, 50), 1),
        "p90": round(percentile(values, 90), 1),
        "p95": round(percentile(values, 95), 1),
        "p99": round(percentile(values, 99), 1),
    }


async def main() -> None:
    batch: list[float] = []
    for _ in range(TURNS):
        batch.append(await _run_turn(_BatchSTT()))

    streaming: list[float] = []
    for _ in range(TURNS):
        streaming.append(await _run_turn(_StreamingSTT()))

    print(json.dumps({
        "note": "injected provider latencies; synthetic, not a production claim",
        "batch_stt_ms": BATCH_STT_MS,
        "stream_flush_ms": STREAM_FLUSH_MS,
        "turns": TURNS,
        "old_batch_eot_to_final_ms": _report(batch),
        "new_streaming_eot_to_final_ms": _report(streaming),
        "stt_latency_reduction_p50_ms": round(percentile(batch, 50) - percentile(streaming, 50), 1),
        "stt_latency_reduction_p95_ms": round(percentile(batch, 95) - percentile(streaming, 95), 1),
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    t0 = time.perf_counter()
    asyncio.run(main())
    print(f"benchmark completed in {time.perf_counter() - t0:.1f}s")
