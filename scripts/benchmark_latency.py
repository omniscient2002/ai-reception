"""Latency benchmark (Phase 14 P5): measure FAR/FMR/TRC + hit rates + cost over a corpus.

This measures orchestration overhead + injected provider latency (STT/LLM/TTS) — NOT a claim of
production latency. It reports honest numbers for the current path so bottlenecks are found by
measurement, not assumption. Run: ``PYTHONPATH=src python scripts/benchmark_latency.py``.
"""

from __future__ import annotations

import asyncio
import json
import time

from receptionist.adapters.voice.livekit._audio import pcm_to_wav
from receptionist.conversation.agent import ConversationAgent
from receptionist.conversation.pipeline import TurnPipeline
from receptionist.conversation.template_cache import ResponseTemplateCache
from receptionist.evals.cost import CostRates, cost_per_successful_call, estimate_call_cost
from receptionist.evals.latency import LatencyMetrics
from receptionist.ports.canonical import (
    LLMTurnRequest,
    LLMTurnResult,
    SynthesizedAudio,
    VoiceSpec,
)

# Injected provider latency (ms) — representative planning numbers, not measured.
STT_LATENCY_MS = 80.0
LLM_LATENCY_MS = 200.0
TTS_LATENCY_MS = 120.0

CORPUS = [
    "hi, good morning",
    "what are your opening hours?",
    "where is your clinic located?",
    "I want to book an appointment tomorrow at 10 am",
    "how much does a cleaning cost?",
    "what services do you offer?",
    "I need to reschedule my appointment",
    "can I speak to a human?",
    "what are your hours today?",
    "I'd like to see the dentist",
] * 3  # 30 turns


class _LatencyLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        await asyncio.sleep(LLM_LATENCY_MS / 1000.0)
        return LLMTurnResult(reply_text="Sure, when would you like to come in?")


class _LatencyTTS:
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        await asyncio.sleep(TTS_LATENCY_MS / 1000.0)
        return SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 800, 16000, 1), format="wav")

    def synthesize_stream(self, text, voice):
        from receptionist.ports.tts import materialize_tts_stream

        return materialize_tts_stream(self.synthesize, text, voice)


async def _measure() -> dict:
    templates = ResponseTemplateCache()
    templates.put(tenant_id="t1", key="general_inquiry", version=1, text="Namaste, welcome.")
    templates.put(tenant_id="t1", key="hours", version=1, text="Open 9 to 6.")
    templates.put(tenant_id="t1", key="location", version=1, text="12 MG Road.")

    pipeline = TurnPipeline(
        agent=ConversationAgent(_LatencyLLM()), tts=_LatencyTTS(), policy="p",
        language="en-IN", templates=templates,
    )

    metrics = LatencyMetrics()
    template_metrics = LatencyMetrics()
    llm_metrics = LatencyMetrics()
    template_hits = 0
    llm_turns = 0

    for transcript in CORPUS:
        # STT finalization (injected)
        await asyncio.sleep(STT_LATENCY_MS / 1000.0)
        stt_ms = STT_LATENCY_MS

        started = time.perf_counter()
        output = await pipeline.run(transcript=transcript, history=[], tenant_id="t1")
        llm_ms = (time.perf_counter() - started) * 1000.0
        if output.template_hit:
            template_hits += 1
        else:
            llm_turns += 1

        tts_started = time.perf_counter()
        await pipeline.synthesize(output.reply_text)
        tts_ms = (time.perf_counter() - tts_started) * 1000.0

        fmr_ms = stt_ms + llm_ms + tts_ms  # batch: first audio only after full TTS
        metrics.record(far_ms=fmr_ms, fmr_ms=fmr_ms, trc_ms=fmr_ms)
        (template_metrics if output.template_hit else llm_metrics).record(
            far_ms=fmr_ms, fmr_ms=fmr_ms, trc_ms=fmr_ms,
        )

    report = metrics.report()
    per_call = estimate_call_cost(
        minutes=2.5, input_tokens=2000, output_tokens=250, chars=200, rates=CostRates(),
    ).total
    return {
        **report,
        "stt_finalization_ms": STT_LATENCY_MS,
        "tts_first_audio_ms": TTS_LATENCY_MS,
        "template_hit_rate": round(template_hits / len(CORPUS), 3),
        "llm_turn_rate": round(llm_turns / len(CORPUS), 3),
        "speculation_hit_rate": 0.0,  # not yet driven by streaming partials
        "template_fmr_p95_ms": template_metrics.report()["fmr_p95"],
        "llm_fmr_p95_ms": llm_metrics.report()["fmr_p95"],
        "cost_per_successful_call": round(cost_per_successful_call(per_call, 0.9), 6),
    }


def main() -> None:
    result = asyncio.run(_measure())
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
