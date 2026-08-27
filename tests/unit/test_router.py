"""Tests for the deterministic 5-path router."""

from __future__ import annotations

from spine.capabilities.registry import Risk
from spine.intelligence.router import Route, route
from spine.runtime.decision.context import TrustLevel


def test_fact_answer_takes_state_fact_path() -> None:
    assert route(trust=TrustLevel.IDENTIFIED, risk=Risk.MEDIUM, capability_available=True,
                 intent_confidence=0.9, fact_answer=True) is Route.STATE_FACT


def test_human_only_or_high_risk_escalates() -> None:
    assert route(trust=TrustLevel.HUMAN_ONLY, risk=Risk.LOW, capability_available=True,
                 intent_confidence=0.99) is Route.HUMAN
    assert route(trust=TrustLevel.HIGH_RISK, risk=Risk.LOW, capability_available=True,
                 intent_confidence=0.99) is Route.HUMAN


def test_unavailable_capability_escalates() -> None:
    assert route(trust=TrustLevel.IDENTIFIED, risk=Risk.LOW, capability_available=False,
                 intent_confidence=0.99) is Route.HUMAN


def test_critical_risk_escalates() -> None:
    assert route(trust=TrustLevel.IDENTIFIED, risk=Risk.CRITICAL, capability_available=True,
                 intent_confidence=0.99) is Route.HUMAN


def test_high_risk_uses_strong_model() -> None:
    assert route(trust=TrustLevel.IDENTIFIED, risk=Risk.HIGH, capability_available=True,
                 intent_confidence=0.99) is Route.STRONG_MODEL


def test_confidence_bands_select_model() -> None:
    assert route(trust=TrustLevel.IDENTIFIED, risk=Risk.MEDIUM, capability_available=True,
                 intent_confidence=0.95) is Route.DETERMINISTIC
    assert route(trust=TrustLevel.IDENTIFIED, risk=Risk.MEDIUM, capability_available=True,
                 intent_confidence=0.8) is Route.FAST_MODEL
    assert route(trust=TrustLevel.IDENTIFIED, risk=Risk.MEDIUM, capability_available=True,
                 intent_confidence=0.5) is Route.STRONG_MODEL


def test_router_is_deterministic() -> None:
    kwargs = dict(trust=TrustLevel.IDENTIFIED, risk=Risk.MEDIUM, capability_available=True,
                  intent_confidence=0.8, fact_answer=False)
    assert route(**kwargs) is route(**kwargs)
