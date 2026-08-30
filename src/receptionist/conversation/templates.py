"""Build the per-tenant response template cache from authoritative business data (Phase 14 P1).

Templates answer deterministic intents (greeting, hours, location, contact) with **real** business
data — never invented copy. Only the kinds backed by authoritative data are seeded; a missing kind
falls through to the LLM path (safe, no fabrication).
"""

from __future__ import annotations

from receptionist.conversation.template_cache import ResponseTemplateCache


def build_business_templates(
    *,
    tenant_id: str,
    name: str,
    address: str | None,
    phone: str | None,
    hours_text: str | None,
) -> ResponseTemplateCache:
    cache = ResponseTemplateCache()
    cache.put(
        tenant_id=tenant_id, key="general_inquiry", version=1,
        text=f"Namaste! Thanks for calling {name}. Please choose your language — "
             "English, Hindi, or Telugu — and I'll continue in that language.",
    )
    if hours_text:
        cache.put(tenant_id=tenant_id, key="hours", version=1, text=hours_text)
    if address:
        cache.put(tenant_id=tenant_id, key="location", version=1, text=f"We are located at {address}.")
    if phone:
        cache.put(tenant_id=tenant_id, key="contact", version=1, text=f"You can reach us at {phone}.")
    return cache
