"""Latency metrics + percentile computation (Phase 14).

The sub-500ms target is defined on **FMR** (first *meaningful* response — the first audible
utterance that materially answers or advances the request), not on filler. FAR (first audible)
and TRC (total response completion) are tracked for diagnostics. ``LatencyMetrics`` collects
per-turn latencies and reports P50/P90/P95 via the nearest-rank method.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile of ``values`` at ``p`` (0–100). Empty → 0.0."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, int(math.ceil(p / 100.0 * len(ordered))) - 1)
    return ordered[idx]


@dataclass(frozen=True)
class TurnLatency:
    far_ms: float  # first audible response (incl. filler)
    fmr_ms: float  # first meaningful response (the gate)
    trc_ms: float  # total response completion


@dataclass
class LatencyMetrics:
    turns: list[TurnLatency] = field(default_factory=list)

    def record(self, *, far_ms: float, fmr_ms: float, trc_ms: float) -> None:
        self.turns.append(TurnLatency(far_ms=far_ms, fmr_ms=fmr_ms, trc_ms=trc_ms))

    def _pc(self, attr: str, p: float) -> float:
        return percentile([getattr(t, attr) for t in self.turns], p)

    def report(self) -> dict[str, float]:
        return {
            "turns": float(len(self.turns)),
            "far_p50": self._pc("far_ms", 50),
            "far_p90": self._pc("far_ms", 90),
            "far_p95": self._pc("far_ms", 95),
            "far_p99": self._pc("far_ms", 99),
            "fmr_p50": self._pc("fmr_ms", 50),
            "fmr_p90": self._pc("fmr_ms", 90),
            "fmr_p95": self._pc("fmr_ms", 95),
            "fmr_p99": self._pc("fmr_ms", 99),
            "trc_p50": self._pc("trc_ms", 50),
            "trc_p90": self._pc("trc_ms", 90),
            "trc_p95": self._pc("trc_ms", 95),
            "trc_p99": self._pc("trc_ms", 99),
        }
