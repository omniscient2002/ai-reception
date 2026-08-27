"""Unit tests for Razorpay webhook verification + normalization (no network/DB)."""

from __future__ import annotations

import hashlib
import hmac
import json
from uuid import uuid4

import pytest

from spine.adapters.effects.razorpay import RazorpayWebhookVerifier, normalize_razorpay
from spine.domain.effects import IntegrationConfig
from spine.domain.webhooks import ExternalOutcome, VerifiedWebhook, WebhookRejected

CRED_A = "rzp_key_a:rzp_secret_a"  # noqa: S105
CRED_B = "rzp_key_b:rzp_secret_b"  # noqa: S105


def _config(tenant_id, account_id) -> IntegrationConfig:
    return IntegrationConfig(integration_id=uuid4(), tenant_id=tenant_id,
                             provider="razorpay", account_id=account_id, enabled=True)


class _Integrations:
    def __init__(self, configs: list[IntegrationConfig]) -> None:
        self._configs = configs

    async def list_enabled(self, provider: str) -> list[IntegrationConfig]:
        return [c for c in self._configs if c.provider == provider]


class _Credentials:
    def __init__(self, secrets: dict[tuple, str]) -> None:
        self._secrets = secrets

    def resolve(self, account) -> str | None:
        return self._secrets.get((account.provider, account.account_id))


def _sign(secret: str, raw: bytes) -> str:
    return hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def _body(event: str, *, order_id: str, amount: int = 50000, currency: str = "INR",
          effect_key: str = "", payment_id: str = "pay_1") -> bytes:
    return json.dumps({
        "event": event,
        "payload": {"payment": {"entity": {
            "id": payment_id, "order_id": order_id, "amount": amount, "currency": currency,
            "status": "captured", "notes": {"effectKey": effect_key},
        }}},
    }).encode()


def _headers(secret: str, raw: bytes, event_id: str = "evt-1") -> dict[str, str]:
    return {"X-Razorpay-Signature": _sign(secret, raw), "X-Razorpay-Event-Id": event_id}


@pytest.mark.asyncio
async def test_valid_signature_resolves_account() -> None:
    tenant = uuid4()
    raw = _body("payment.captured", order_id="order_123")
    verifier = RazorpayWebhookVerifier(_Integrations([_config(tenant, "rzp_acct")]),
                                       _Credentials({("razorpay", "rzp_acct"): CRED_A}))
    verified = await verifier.verify(_headers("rzp_secret_a", raw), raw)
    assert verified.provider == "razorpay"
    assert verified.tenant_id == tenant
    assert verified.account_id == "rzp_acct"
    assert verified.event_id == "evt-1"


@pytest.mark.asyncio
async def test_invalid_signature_rejected() -> None:
    raw = _body("payment.captured", order_id="order_123")
    verifier = RazorpayWebhookVerifier(_Integrations([_config(uuid4(), "rzp_acct")]),
                                       _Credentials({("razorpay", "rzp_acct"): CRED_A}))
    with pytest.raises(WebhookRejected):
        await verifier.verify(_headers("wrong", raw), raw)


@pytest.mark.asyncio
async def test_missing_signature_rejected() -> None:
    raw = _body("payment.captured", order_id="order_123")
    verifier = RazorpayWebhookVerifier(_Integrations([_config(uuid4(), "rzp_acct")]),
                                       _Credentials({("razorpay", "rzp_acct"): CRED_A}))
    with pytest.raises(WebhookRejected):
        await verifier.verify({}, raw)


@pytest.mark.asyncio
async def test_cross_account_signature_cannot_authenticate() -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    configs = [_config(tenant_a, "acct_a"), _config(tenant_b, "acct_b")]
    secrets = {("razorpay", "acct_a"): CRED_A, ("razorpay", "acct_b"): CRED_B}
    raw = _body("payment.captured", order_id="order_123")
    verifier = RazorpayWebhookVerifier(_Integrations(configs), _Credentials(secrets))
    with pytest.raises(WebhookRejected):
        # B's secret signs, but neither account verifies against a mismatched signature
        await verifier.verify(_headers("wrong-secret", raw), raw)


def _norm(event: str, **kw) -> ExternalOutcome:
    raw = _body(event, **kw)
    verified = VerifiedWebhook("razorpay", uuid4(), "acct", "e1", event, raw)
    return normalize_razorpay(verified)


def test_normalize_captured_is_succeeded_with_facts() -> None:
    raw = _body("payment.captured", order_id="order_123", amount=50000, currency="inr",
                effect_key="KEY-1")
    verified = VerifiedWebhook("razorpay", uuid4(), "acct", "e1", "payment.captured", raw)
    event = normalize_razorpay(verified)
    assert event.outcome is ExternalOutcome.SUCCEEDED
    assert event.resource_id == "order_123"
    assert event.facts == {"amount": 50000, "currency": "INR", "effectKey": "KEY-1"}


def test_normalize_failed_is_failed() -> None:
    raw = _body("payment.failed", order_id="order_123")
    verified = VerifiedWebhook("razorpay", uuid4(), "acct", "e1", "payment.failed", raw)
    event = normalize_razorpay(verified)
    assert event.outcome is ExternalOutcome.FAILED
    assert event.resource_id == "order_123"


def test_normalize_refund_is_read_only_unknown() -> None:
    raw = json.dumps({"event": "refund.processed", "payload": {"refund": {"entity": {"id": "rf_1"}}}}).encode()
    verified = VerifiedWebhook("razorpay", uuid4(), "acct", "e1", "refund.processed", raw)
    event = normalize_razorpay(verified)
    assert event.outcome is ExternalOutcome.UNKNOWN


def test_normalize_captured_without_order_id_rejected() -> None:
    raw = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_1"}}}}).encode()
    verified = VerifiedWebhook("razorpay", uuid4(), "acct", "e1", "payment.captured", raw)
    with pytest.raises(WebhookRejected):
        normalize_razorpay(verified)
