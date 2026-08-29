"""Deterministic latency controller (Phase 12).

Decides which path handles a turn — template (no LLM), fast model, strong model, or human —
as a pure function of the turn text and server-derived trust/risk/capability. It reuses the
frozen spine 5-path ``route()`` and the front-office deterministic intent classifier; an LLM is
never used to choose which LLM to call.
"""

from __future__ import annotations

from dataclasses import dataclass

from frontoffice.domain.intent import Intent
from frontoffice.infra.intent_classifier import classify
from spine.capabilities.registry import Risk
from spine.intelligence.router import Route, route
from spine.runtime.decision.context import TrustLevel

# Intents answerable from curated tenant knowledge — the deterministic (no-LLM) fast path.
_TEMPLATE_INTENTS = frozenset({Intent.GENERAL_INQUIRY, Intent.FAQ, Intent.LEAD_INQUIRY})

# Intents that must escalate to a human regardless of confidence.
_ESCALATE_INTENTS = frozenset({Intent.COMPLAINT, Intent.TRANSFER_REQUEST, Intent.PAYMENT_REQUEST})

_TIER_BY_ROUTE: dict[Route, str] = {
    Route.FAST_MODEL: "fast",
    Route.STRONG_MODEL: "strong",
}


def _faq_kind(text: str) -> str:
    """Map an FAQ utterance to a curated-knowledge kind (the template cache key)."""
    lower = text.lower()
    if any(w in lower for w in ("hour", "open", "clos", "timing", "schedule")):
        return "hours"
    if any(w in lower for w in ("price", "cost", "fee", "charge", "rate")):
        return "pricing"
    if any(w in lower for w in ("location", "address", "where", "direction", "reach")):
        return "location"
    if any(w in lower for w in ("contact", "phone", "email", "number")):
        return "contact"
    return "faq"


def _template_key(intent: Intent, text: str) -> str:
    if intent is Intent.FAQ:
        return _faq_kind(text)
    return str(intent.value)


@dataclass(frozen=True)
class ControllerDecision:
    """One turn's routing decision (deterministic; logged for audit/telemetry)."""

    route: Route
    tier: str | None          # "fast" | "strong" when an LLM is required, else None
    template_key: str | None  # set when the turn is answerable from a curated template
    escalate: bool

    @property
    def use_llm(self) -> bool:
        return self.tier is not None

    @property
    def deterministic(self) -> bool:
        return self.route is Route.DETERMINISTIC


def decide(
    caller_text: str,
    *,
    trust: TrustLevel = TrustLevel.IDENTIFIED,
    risk: Risk | None = None,
    capability_available: bool = True,
) -> ControllerDecision:
    """Deterministic decision for one turn. First match wins (fail closed toward Human)."""
    classification = classify(caller_text)

    if classification.intent in _ESCALATE_INTENTS:
        return ControllerDecision(route=Route.HUMAN, tier=None, template_key=None, escalate=True)

    fact_answer = classification.intent in _TEMPLATE_INTENTS and classification.confidence >= 0.7
    chosen = route(
        trust=trust,
        risk=risk,
        capability_available=capability_available,
        intent_confidence=classification.confidence,
        fact_answer=fact_answer,
    )

    return ControllerDecision(
        route=chosen,
        tier=_TIER_BY_ROUTE.get(chosen),
        template_key=_template_key(classification.intent, caller_text) if fact_answer else None,
        escalate=(chosen is Route.HUMAN),
    )
