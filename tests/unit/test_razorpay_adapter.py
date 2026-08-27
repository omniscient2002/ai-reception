"""Unit tests for the Razorpay payment adapter (respx — no real network)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.razorpay import RazorpayAdapter
from spine.domain.effects import (
    AmbiguousEffectError,
    EffectDefinition,
    EffectIntent,
    EffectStatus,
    NonRetryableEffectError,
    ReconciliationVerdict,
    RetryableEffectError,
)

BASE = "https://api.razorpay.com"
POST_URL = f"{BASE}/v1/orders"


def _intent(**payload_overrides) -> EffectIntent:
    payload = {"amount": 50000, "currency": "INR"}
    payload.update(payload_overrides)
    return EffectIntent.derive(
        event_id=uuid4(), event_type="PaymentRequested", tenant_id=uuid4(),
        payload=payload, definition=EffectDefinition("payment.request", "razorpay"),
        now=datetime.now(UTC), account_id="rzp_test_acct",
    )


class _Credentials:
    def __init__(self, credential: str | None = "key_id:key_secret") -> None:  # noqa: S107
        self._credential = credential

    def resolve(self, account) -> str | None:
        return self._credential


def _adapter(credential: str | None = "key_id:key_secret") -> RazorpayAdapter:  # noqa: S107
    return RazorpayAdapter(BASE, _Credentials(credential))


def _order(**overrides) -> dict:
    order = {"id": "order_123", "entity": "order", "amount": 50000, "amount_paid": 0,
             "amount_due": 50000, "currency": "INR", "status": "created", "attempts": 0}
    order.update(overrides)
    return order


def _receipt_for(intent: EffectIntent) -> str:
    from spine.adapters.effects.razorpay import _receipt

    return _receipt(intent)


@respx.mock
@pytest.mark.asyncio
async def test_created_is_accepted_not_succeeded() -> None:
    intent = _intent()

    def respond(request):
        import json

        body = json.loads(request.content)
        order = _order(id="order_123", amount=body["amount"], currency=body["currency"],
                       receipt=body["receipt"], notes=body["notes"])
        return httpx.Response(200, json=order)

    respx.post(POST_URL).mock(side_effect=respond)
    result = await _adapter().handle(intent)
    assert result.status is EffectStatus.ACCEPTED  # order created, money NOT moved
    assert result.provider_reference == "order_123"


@respx.mock
@pytest.mark.asyncio
async def test_created_order_mismatch_is_unknown() -> None:
    intent = _intent()

    def respond(request):
        import json

        body = json.loads(request.content)
        order = _order(id="order_123", amount=1, currency="INR",
                       receipt=body["receipt"], notes=body["notes"])
        return httpx.Response(200, json=order)

    respx.post(POST_URL).mock(side_effect=respond)
    result = await _adapter().handle(intent)
    assert result.status is EffectStatus.UNKNOWN  # created order amount does not match


@respx.mock
@pytest.mark.asyncio
async def test_duplicate_receipt_is_unknown_not_success() -> None:
    intent = _intent()
    respx.post(POST_URL).mock(return_value=httpx.Response(400, json={
        "error": {"code": "BAD_REQUEST_ERROR", "field": "receipt",
                  "description": "receipt already used"},
    }))
    result = await _adapter().handle(intent)
    assert result.status is EffectStatus.UNKNOWN  # verify, never blind-success


@respx.mock
@pytest.mark.asyncio
async def test_connect_error_is_retryable() -> None:
    respx.post(POST_URL).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_read_timeout_is_ambiguous() -> None:
    respx.post(POST_URL).mock(side_effect=httpx.ReadTimeout("timeout after send"))
    with pytest.raises(AmbiguousEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_4xx_is_nonretryable() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(400))
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_5xx_is_retryable() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_paid_is_match() -> None:
    intent = _intent()
    receipt = _receipt_for(intent)
    respx.get(f"{BASE}/v1/orders/order_123").mock(return_value=httpx.Response(200, json=_order(
        id="order_123", status="paid", amount=50000, currency="INR", receipt=receipt,
        notes={"effectKey": intent.effect_id.key},
    )))
    outcome = await _adapter().read_observed(intent, "order_123")
    assert outcome.verdict is ReconciliationVerdict.MATCH


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_failed_is_failed() -> None:
    intent = _intent()
    receipt = _receipt_for(intent)
    respx.get(f"{BASE}/v1/orders/order_123").mock(return_value=httpx.Response(200, json=_order(
        id="order_123", status="failed", amount=50000, currency="INR", receipt=receipt,
        notes={"effectKey": intent.effect_id.key},
    )))
    outcome = await _adapter().read_observed(intent, "order_123")
    assert outcome.verdict is ReconciliationVerdict.FAILED


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_in_flight_is_unknown() -> None:
    intent = _intent()
    receipt = _receipt_for(intent)
    respx.get(f"{BASE}/v1/orders/order_123").mock(return_value=httpx.Response(200, json=_order(
        id="order_123", status="attempted", amount=50000, currency="INR", receipt=receipt,
        notes={"effectKey": intent.effect_id.key},
    )))
    outcome = await _adapter().read_observed(intent, "order_123")
    assert outcome.verdict is ReconciliationVerdict.UNKNOWN


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_monetary_mismatch_is_drift() -> None:
    intent = _intent()
    receipt = _receipt_for(intent)
    respx.get(f"{BASE}/v1/orders/order_123").mock(return_value=httpx.Response(200, json=_order(
        id="order_123", status="paid", amount=1, currency="INR", receipt=receipt,
        notes={"effectKey": intent.effect_id.key},
    )))
    outcome = await _adapter().read_observed(intent, "order_123")
    assert outcome.verdict is ReconciliationVerdict.DRIFT  # amount mismatch, never success


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_by_receipt_match() -> None:
    intent = _intent()
    receipt = _receipt_for(intent)
    respx.get(f"{BASE}/v1/orders").mock(return_value=httpx.Response(200, json={
        "entity": "collection", "count": 1, "items": [_order(
            id="order_123", status="paid", amount=50000, currency="INR", receipt=receipt,
            notes={"effectKey": intent.effect_id.key},
        )],
    }))
    outcome = await _adapter().read_observed(intent, None)
    assert outcome.verdict is ReconciliationVerdict.MATCH


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_by_receipt_empty_is_missing() -> None:
    intent = _intent()
    respx.get(f"{BASE}/v1/orders").mock(return_value=httpx.Response(200, json={
        "entity": "collection", "count": 0, "items": [],
    }))
    outcome = await _adapter().read_observed(intent, None)
    assert outcome.verdict is ReconciliationVerdict.MISSING


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_404_is_missing() -> None:
    intent = _intent()
    respx.get(f"{BASE}/v1/orders/order_123").mock(return_value=httpx.Response(404))
    outcome = await _adapter().read_observed(intent, "order_123")
    assert outcome.verdict is ReconciliationVerdict.MISSING


@pytest.mark.asyncio
async def test_missing_amount_payload_fails() -> None:
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(_intent(amount=None))


@pytest.mark.asyncio
async def test_non_positive_amount_fails() -> None:
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(_intent(amount=0))


@respx.mock
@pytest.mark.asyncio
async def test_missing_credentials_fails_safe() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(200, json=_order()))
    with pytest.raises(NonRetryableEffectError):
        await _adapter(credential=None).handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_credentials_not_in_result_or_error() -> None:
    secret = "rzp_test_key:super-secret"  # noqa: S107
    intent = _intent()

    def respond(request):
        import json

        body = json.loads(request.content)
        order = _order(id="order_123", amount=body["amount"], currency=body["currency"],
                       receipt=body["receipt"], notes=body["notes"])
        return httpx.Response(200, json=order)

    adapter = _adapter(credential=secret)
    respx.post(POST_URL).mock(side_effect=respond)
    result = await adapter.handle(intent)
    assert secret not in str(result)
    respx.post(POST_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableEffectError) as exc:
        await adapter.handle(intent)
    assert secret not in str(exc.value)
