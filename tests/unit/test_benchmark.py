"""Unit tests for the Phase 14 benchmark harness: percentiles, latency metrics, cost model,
and the benchmark runner gate."""

from __future__ import annotations

import pytest

from receptionist.adapters.voice.livekit._audio import pcm_to_wav
from receptionist.conversation.agent import ConversationAgent
from receptionist.conversation.pipeline import TurnPipeline
from receptionist.evals.benchmark import run_benchmark
from receptionist.evals.cost import cost_per_successful_call, estimate_call_cost
from receptionist.evals.latency import LatencyMetrics, percentile
from receptionist.ports.canonical import LLMTurnRequest, LLMTurnResult, SynthesizedAudio, VoiceSpec


def test_percentile_nearest_rank():
    assert percentile([], 95) == 0.0
    assert percentile([10.0, 20.0, 30.0, 40.0, 50.0], 50) == 30.0
    assert percentile([10.0, 20.0, 30.0, 40.0, 50.0], 95) == 50.0
    assert percentile([10.0, 20.0, 30.0, 40.0, 50.0], 90) == 50.0  # ceil(0.9*5)=5 -> 5th


def test_latency_metrics_report():
    m = LatencyMetrics()
    for i in range(10):
        m.record(far_ms=100.0 + i, fmr_ms=200.0 + i, trc_ms=300.0 + i)
    report = m.report()
    assert report["turns"] == 10.0
    assert report["fmr_p50"] == 204.0  # ceil(0.5*10)=5 -> 5th value (200+4)
    assert report["fmr_p95"] == 209.0  # ceil(0.95*10)=10 -> 10th value (200+9)


def test_cost_model_components_add_up():
    c = estimate_call_cost(minutes=2.5, input_tokens=2000, output_tokens=250, chars=900)
    assert c.total == pytest.approx(c.voice + c.llm + c.tts)
    assert c.voice == pytest.approx(2.5 * 0.005)
    assert c.llm == pytest.approx(2000 / 1000 * 0.0003 + 250 / 1000 * 0.0025)


def test_cost_per_successful_call():
    assert cost_per_successful_call(0.50, 1.0) == pytest.approx(0.50)
    assert cost_per_successful_call(0.50, 0.5) == pytest.approx(1.0)
    with pytest.raises(ValueError):
        cost_per_successful_call(0.50, 0.0)


class StubLLM:
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return LLMTurnResult(reply_text="Sure, when would you like to come in?", tool_calls=[])


class StubTTS:
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        return SynthesizedAudio(audio=pcm_to_wav(b"\x00\x00" * 800, 22050, 1), format="wav")

    def synthesize_stream(self, text, voice):
        from receptionist.ports.tts import materialize_tts_stream

        return materialize_tts_stream(self.synthesize, text, voice)


@pytest.mark.asyncio
async def test_run_benchmark_reports_metrics_and_cost():
    pipeline = TurnPipeline(
        agent=ConversationAgent(StubLLM()), tts=StubTTS(), policy="p", language="en-IN",
    )
    report = await run_benchmark(pipeline, ["what are your hours?", "book an appointment"], success_rate=0.9)
    assert report.metrics["turns"] == 2.0
    assert report.cost_per_call > 0
    assert report.cost_per_successful_call == pytest.approx(report.cost_per_call / 0.9)
    assert report.fmr_p95_ms >= 0.0
    assert "fmr_p95_under_ceiling" in report.to_dict()
