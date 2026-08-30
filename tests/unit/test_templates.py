"""Unit tests for template-cache seeding (Phase 14 P1) and the FAQ knowledge-kind mapping."""

from __future__ import annotations

from receptionist.conversation.latency_controller import decide
from receptionist.conversation.templates import build_business_templates


def test_build_business_templates_seeds_real_data():
    cache = build_business_templates(
        tenant_id="t1", name="Smile Dental", address="12 MG Road",
        phone="+919876543210", hours_text="Our hours are: Monday 9AM to 6PM.",
    )
    assert cache.get_text(tenant_id="t1", key="general_inquiry") == (
        "Namaste! Thanks for calling Smile Dental. Please choose your language — "
        "English, Hindi, or Telugu — and I'll continue in that language."
    )
    assert "9AM" in (cache.get_text(tenant_id="t1", key="hours") or "")
    assert "12 MG Road" in (cache.get_text(tenant_id="t1", key="location") or "")
    assert "+919876543210" in (cache.get_text(tenant_id="t1", key="contact") or "")


def test_build_business_templates_omits_missing_kinds():
    cache = build_business_templates(tenant_id="t1", name="Smile Dental",
                                     address=None, phone=None, hours_text=None)
    assert cache.get_text(tenant_id="t1", key="general_inquiry") is not None
    assert cache.get_text(tenant_id="t1", key="hours") is None
    assert cache.get_text(tenant_id="t1", key="location") is None
    assert cache.get_text(tenant_id="t1", key="contact") is None


def test_faq_maps_to_knowledge_kind():
    assert decide("what are your opening hours?").template_key == "hours"
    assert decide("how much does it cost?").template_key == "pricing"
    assert decide("what is your address?").template_key == "location"
    assert decide("what services do you offer?").template_key == "faq"
