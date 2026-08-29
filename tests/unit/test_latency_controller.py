"""Unit tests for the Phase 12 deterministic latency controller + template cache."""

from __future__ import annotations

from receptionist.conversation.latency_controller import decide
from receptionist.conversation.template_cache import ResponseTemplateCache
from spine.intelligence.router import Route


def test_faq_routes_to_template_no_llm():
    d = decide("what are your opening hours?")
    assert d.use_llm is False
    assert d.template_key is not None
    assert d.route is Route.STATE_FACT


def test_greeting_routes_to_template():
    d = decide("hi, good morning")
    assert d.use_llm is False
    assert d.template_key == "general_inquiry"


def test_booking_routes_to_llm():
    d = decide("I want to book an appointment with the dentist tomorrow at 10")
    assert d.use_llm is True
    assert d.tier in ("fast", "strong")


def test_complaint_escalates_to_human():
    d = decide("I am very angry, this is a complaint")
    assert d.escalate is True
    assert d.route is Route.HUMAN


def test_transfer_request_escalates_to_human():
    d = decide("let me talk to a human")
    assert d.escalate is True


def test_decision_is_deterministic():
    text = "what are your hours?"
    assert decide(text) == decide(text)


def test_high_risk_routes_to_human():
    from spine.capabilities.registry import Risk

    d = decide("book an appointment", risk=Risk.CRITICAL)
    assert d.route is Route.HUMAN


def test_template_cache_is_tenant_scoped_and_versioned():
    cache = ResponseTemplateCache()
    cache.put(tenant_id="t1", key="faq", version=1, text="open 9 to 5")
    assert cache.get_text(tenant_id="t1", key="faq") == "open 9 to 5"
    assert cache.get_text(tenant_id="t1", key="faq", min_version=2) is None  # stale version
    assert cache.get_text(tenant_id="t2", key="faq") is None  # tenant isolation
    cache.invalidate(tenant_id="t1", key="faq")
    assert cache.get_text(tenant_id="t1", key="faq") is None
