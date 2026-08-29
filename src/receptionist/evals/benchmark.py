"""Benchmark harness (Phase 14): drive a ``TurnPipeline`` over a corpus and report latency
percentiles + cost, with an explicit go/no-go gate on FMR P95.

The harness measures *real* wall-clock turn latency (batch pipeline → FAR=FMR=TRC today; the
streaming pipeline will distinguish them as first-chunk audio arrives). It never fabricates
timing — the gate reports whether the measured FMR P95 is under target.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from receptionist.conversation.pipeline import TurnPipeline
from receptionist.evals.cost import CostRates, cost_per_successful_call, estimate_call_cost
from receptionist.evals.latency import LatencyMetrics

# Design targets (NOT claimed results): P95 FMR < 450 ms aim, < 500 ms ceiling.
FMR_P95_AIM_MS = 450.0
FMR_P95_CEILING_MS = 500.0

# Rough per-call volume assumptions for cost estimation.
_ASSUMED_MINUTES = 2.5
_ASSUMED_INPUT_TOKENS = 2000
_ASSUMED_OUTPUT_TOKENS = 250


@dataclass
class BenchmarkReport:
    metrics: dict[str, float]
    cost_per_call: float
    cost_per_successful_call: float
    success_rate: float

    @property
    def fmr_p95_ms(self) -> float:
        return self.metrics.get("fmr_p95", 0.0)

    @property
    def meets_ceiling(self) -> bool:
        """True when measured FMR P95 is under the 500 ms ceiling (a target, not a claim)."""
        return self.fmr_p95_ms < FMR_P95_CEILING_MS

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.metrics,
            "cost_per_call": round(self.cost_per_call, 6),
            "cost_per_successful_call": round(self.cost_per_successful_call, 6),
            "success_rate": self.success_rate,
            "fmr_p95_under_ceiling": self.meets_ceiling,
        }


async def run_benchmark(
    pipeline: TurnPipeline,
    transcripts: list[str],
    *,
    success_rate: float = 1.0,
    rates: CostRates = CostRates(),
) -> BenchmarkReport:
    """Run ``transcripts`` through the pipeline; return latency percentiles + cost estimate."""
    metrics = LatencyMetrics()
    total_chars = 0

    for transcript in transcripts:
        started = time.perf_counter()
        output = await pipeline.run(transcript=transcript, history=[])
        reply = output.reply_text
        total_chars += len(reply)
        if reply:
            await pipeline.synthesize(reply)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        # Batch pipeline: far == fmr == trc (no early audio yet).
        metrics.record(far_ms=elapsed_ms, fmr_ms=elapsed_ms, trc_ms=elapsed_ms)

    n = max(1, len(transcripts))
    per_call_cost = estimate_call_cost(
        minutes=_ASSUMED_MINUTES,
        input_tokens=_ASSUMED_INPUT_TOKENS,
        output_tokens=_ASSUMED_OUTPUT_TOKENS,
        chars=max(1, total_chars // n),
        rates=rates,
    ).total

    return BenchmarkReport(
        metrics=metrics.report(),
        cost_per_call=per_call_cost,
        cost_per_successful_call=cost_per_successful_call(per_call_cost, success_rate),
        success_rate=success_rate,
    )
