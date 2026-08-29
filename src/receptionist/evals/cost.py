"""Cost model (Phase 14): estimate per-call and per-successful-call cost.

The metric that matters is **cost per successful call**, not cost per call — failed/redialled
calls dominate real spend. Rates are planning estimates (re-verify against current provider
pricing); the model separates voice (STT), LLM (tokens), and TTS (chars) so each lever is visible.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CostRates:
    """Per-unit provider rates (USD). Override with measured numbers before committing."""

    stt_per_minute: float = 0.005      # streaming STT, $/minute
    llm_in_per_1k_tokens: float = 0.0003   # $/1K input tokens (fast tier)
    llm_out_per_1k_tokens: float = 0.0025  # $/1K output tokens
    tts_per_1k_chars: float = 0.015    # $/1K characters


@dataclass(frozen=True)
class CallCost:
    voice: float
    llm: float
    tts: float

    @property
    def total(self) -> float:
        return self.voice + self.llm + self.tts


def estimate_call_cost(
    *,
    minutes: float,
    input_tokens: int,
    output_tokens: int,
    chars: int,
    rates: CostRates = CostRates(),
) -> CallCost:
    voice = minutes * rates.stt_per_minute
    llm = input_tokens / 1000.0 * rates.llm_in_per_1k_tokens + output_tokens / 1000.0 * rates.llm_out_per_1k_tokens
    tts = chars / 1000.0 * rates.tts_per_1k_chars
    return CallCost(voice=voice, llm=llm, tts=tts)


def cost_per_successful_call(per_call: float, success_rate: float) -> float:
    """Effective cost per *successful* call (per-call cost divided by success rate)."""
    if success_rate <= 0.0 or success_rate > 1.0:
        raise ValueError("success_rate must be in (0, 1]")
    return per_call / success_rate
