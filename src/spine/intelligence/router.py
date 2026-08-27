"""The deterministic 5-path router.

Decides which path handles a turn: State/Fact (no LLM), Deterministic (rule-built),
Fast model, Strong model, or Human. The router is a pure, deterministic function — an LLM
is never used to choose which LLM to call.
"""

from __future__ import annotations

from enum import Enum

from spine.capabilities.registry import Risk
from spine.runtime.decision.context import TrustLevel


class Route(str, Enum):
    STATE_FACT = "STATE_FACT"      # authoritative facts already answer (no LLM)
    DETERMINISTIC = "DETERMINISTIC"  # known slot-fill over a known capability (no LLM)
    FAST_MODEL = "FAST_MODEL"        # small, low-latency model
    STRONG_MODEL = "STRONG_MODEL"    # frontier model for complex/ambiguous/high-risk
    HUMAN = "HUMAN"                  # escalate to a human


def route(
    *,
    trust: TrustLevel,
    risk: Risk | None,
    capability_available: bool,
    intent_confidence: float,
    fact_answer: bool = False,
) -> Route:
    """Deterministic routing policy. First match wins (fail closed toward Human)."""
    if fact_answer:
        return Route.STATE_FACT
    if trust is TrustLevel.HUMAN_ONLY or trust is TrustLevel.HIGH_RISK:
        return Route.HUMAN
    if not capability_available:
        return Route.HUMAN
    if risk is Risk.CRITICAL:
        return Route.HUMAN
    if risk is Risk.HIGH:
        return Route.STRONG_MODEL
    if intent_confidence >= 0.9:
        return Route.DETERMINISTIC
    if intent_confidence >= 0.7:
        return Route.FAST_MODEL
    return Route.STRONG_MODEL
