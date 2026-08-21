"""Billing provider port (doc §24). We meter ourselves; the payment provider
only sends verified webhook events that we normalize and apply idempotently."""
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class CanonicalBillingEvent:
    event_type: str
    provider_event_id: str
    subscription_id: str | None
    customer_id: str | None
    plan_id: str | None
    invoice_id: str | None
    amount_paise: int | None
    notes: dict[str, Any] = field(default_factory=dict)


class BillingProvider(Protocol):
    def verify_signature(self, raw_body: bytes, signature: str) -> bool:
        ...

    def parse_event(self, payload: dict[str, Any], *, event_id: str) -> CanonicalBillingEvent:
        ...
