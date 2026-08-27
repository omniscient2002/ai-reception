"""Adversarial hardening tests for the Razorpay adapter.

These prove the money-adjacent invariants the existing adapter tests do not: that two
distinct logical payments with the same amount/currency do NOT collide on a receipt, and
that malformed monetary inputs fail safely.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.razorpay import RazorpayAdapter, _receipt
from spine.domain.effects import (
    EffectDefinition,
    EffectIntent,
    NonRetryableEffectError,
    ReconciliationVerdict,
    RetryableEffectError,
)

BASE = "https://api.razorpay.com"
POST_URL = f"{BASE}/v1/orders"


def _intent(*, event_id=None, payload=None) -> EffectIntent:
    return EffectIntent.derive(
        event_id=event_id or uuid4(), event_type="PaymentRequested", tenant_id=uuid4(),
        payload=payload or {"amount": 50000, "currency": "INR"},
        definition=EffectDefinition("payment.request", "razorpay"), now=datetime.now(UTC),
        account_id="rzp_test_acct",
    )


class _Credentials:
    def resolve(self, account) -> str | None:
        return "key:secret"  # noqa: S107


def _adapter() -> RazorpayAdapter:
    return RazorpayAdapter(BASE, _Credentials())


def test_distinct_payments_same_amount_have_distinct_receipts() -> None:
    """Two different logical payments with identical amount+currency must NOT collide.

    The receipt is the provider's idempotency key; if it is derived only from the payload
    fingerprint (amount+currency), every repeated-fee payment collides and the second is
    rejected as a duplicate. It must be unique per logical effect (event), stable per retry.
    """
    tenant_id = uuid4()
    payload = {"amount": 50000, "currency": "INR"}
    a = EffectIntent.derive(event_id=uuid4(), event_type="PaymentRequested", tenant_id=tenant_id,
                            payload=payload, definition=EffectDefinition("payment.request", "razorpay"),
                            now=datetime.now(UTC))
    b = EffectIntent.derive(event_id=uuid4(), event_type="PaymentRequested", tenant_id=tenant_id,
                            payload=payload, definition=EffectDefinition("payment.request", "razorpay"),
                            now=datetime.now(UTC))
    assert _receipt(a) != _receipt(b)


def test_same_effect_retry_has_stable_receipt() -> None:
    """A retry of the SAME effect must produce the SAME receipt (idempotent provider key)."""
    event_id = uuid4()
    tenant_id = uuid4()
    payload = {"amount": 50000, "currency": "INR"}
    a = EffectIntent.derive(event_id=event_id, event_type="PaymentRequested", tenant_id=tenant_id,
                            payload=payload, definition=EffectDefinition("payment.request", "razorpay"),
                            now=datetime.now(UTC))
    b = EffectIntent.derive(event_id=event_id, event_type="PaymentRequested", tenant_id=tenant_id,
                            payload=payload, definition=EffectDefinition("payment.request", "razorpay"),
                            now=datetime.now(UTC))
    assert _receipt(a) == _receipt(b)


@respx.mock
@pytest.mark.asyncio
async def test_429_rate_limit_is_retryable_not_terminal() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(429))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@pytest.mark.asyncio
async def test_bool_amount_rejected() -> None:
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(_intent(payload={"amount": True, "currency": "INR"}))


@pytest.mark.asyncio
async def test_float_amount_rejected() -> None:
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(_intent(payload={"amount": 50.0, "currency": "INR"}))


@respx.mock
@pytest.mark.asyncio
async def test_lowercase_currency_is_normalized_and_matched() -> None:
    """A lowercase currency is normalized uppercase, so a matching order is not DRIFT."""
    intent = _intent(payload={"amount": 50000, "currency": "inr"})
    from spine.adapters.effects.razorpay import _receipt

    receipt = _receipt(intent)
    respx.get(f"{BASE}/v1/orders/order_1").mock(return_value=httpx.Response(200, json={
        "id": "order_1", "amount": 50000, "currency": "INR", "receipt": receipt,
        "status": "paid", "notes": {"effectKey": intent.effect_id.key},
    }))
    outcome = await _adapter().read_observed(intent, "order_1")
    assert outcome.verdict is ReconciliationVerdict.MATCH
