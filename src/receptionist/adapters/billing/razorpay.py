"""Razorpay billing adapter (doc §24): webhook HMAC verification + event parsing.

Signature: HMAC-SHA256 over the raw body with the webhook secret, delivered in
the `X-Razorpay-Signature` header. Event id comes from `X-Razorpay-Event-Id`.
"""
import hashlib
import hmac
from typing import Any

from receptionist.ports.billing import CanonicalBillingEvent


class RazorpayAdapter:
    def __init__(self, *, webhook_secret: str) -> None:
        self._secret = webhook_secret

    def verify_signature(self, raw_body: bytes, signature: str) -> bool:
        expected = hmac.new(self._secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def parse_event(self, payload: dict[str, Any], *, event_id: str) -> CanonicalBillingEvent:
        event_type = str(payload.get("event", ""))
        data = payload.get("payload", {}) or {}

        if event_type.startswith("subscription."):
            sub = data.get("subscription", {}) or {}
            return CanonicalBillingEvent(
                event_type=event_type, provider_event_id=event_id,
                subscription_id=sub.get("id"), customer_id=sub.get("customer_id"),
                plan_id=sub.get("plan_id"), invoice_id=None,
                amount_paise=None, notes=sub.get("notes", {}) or {},
            )

        if event_type == "invoice.paid":
            invoice = data.get("invoice", {}) or {}
            amount = invoice.get("amount_paid") or invoice.get("amount")
            return CanonicalBillingEvent(
                event_type=event_type, provider_event_id=event_id,
                subscription_id=invoice.get("subscription_id"), customer_id=None,
                plan_id=None, invoice_id=invoice.get("id"),
                amount_paise=int(amount) if amount is not None else None,
                notes=invoice.get("notes", {}) or {},
            )

        return CanonicalBillingEvent(
            event_type=event_type, provider_event_id=event_id,
            subscription_id=None, customer_id=None, plan_id=None,
            invoice_id=None, amount_paise=None, notes={},
        )
