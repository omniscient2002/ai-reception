"""Integration: dispatcher + reconciler with the Razorpay adapter (respx)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.razorpay import RazorpayAdapter, _receipt
from spine.adapters.effects.router import RoutingEffectHandler, RoutingEffectObserver
from spine.domain.effects import EffectDefinition, EffectId, EffectIntent
from spine.infra.dispatcher import Dispatcher
from spine.infra.effects_repo import EffectAttemptRepository, EffectStateRepository
from spine.infra.models import EffectStateRow, OutboxEventRow
from spine.infra.reconcile import Reconciler

BASE = "https://api.razorpay.com"
POST_URL = f"{BASE}/v1/orders"
MANIFEST = {"PaymentRequested": (EffectDefinition("payment.request", "razorpay"),)}
PAYLOAD = {"amount": 50000, "currency": "INR", "account_id": "rzp_test_acct"}


class _Credentials:
    def resolve(self, account) -> str | None:
        return "rzp_test_key:rzp_test_secret"  # noqa: S107


async def _seed_event(spine_session_factory) -> tuple[uuid4, uuid4]:
    tenant_id = uuid4()
    async with spine_session_factory() as s:
        event = OutboxEventRow(tenant_id=tenant_id, event_type="PaymentRequested", payload=PAYLOAD)
        s.add(event)
        await s.commit()
        return event.id, tenant_id


def _identifiers(event_id: uuid4, tenant_id: uuid4) -> tuple[str, str]:
    """The effect key and the deterministic Razorpay receipt for the seeded event."""
    intent = EffectIntent.derive(
        event_id=event_id, event_type="PaymentRequested", tenant_id=tenant_id,
        payload=PAYLOAD, definition=EffectDefinition("payment.request", "razorpay"),
        now=datetime.now(UTC),
    )
    return EffectId(event_id, "payment.request").key, _receipt(intent)


async def _status(spine_session_factory, effect_key: str) -> str:
    async with spine_session_factory() as s:
        row = await s.get(EffectStateRow, effect_key)
        return row.status


def _build(spine_session_factory, adapter):
    states = EffectStateRepository(spine_session_factory)
    attempts = EffectAttemptRepository(spine_session_factory)
    dispatcher = Dispatcher(states, attempts, RoutingEffectHandler({"razorpay": adapter}),
                            MANIFEST, spine_session_factory, now=lambda: datetime.now(UTC))
    reconciler = Reconciler(states, attempts, RoutingEffectObserver({"razorpay": adapter}),
                            now=lambda: datetime.now(UTC), backoff_seconds=0)
    return dispatcher, reconciler


def _adapter() -> RazorpayAdapter:
    return RazorpayAdapter(BASE, _Credentials())


def _create_respond(request):
    body = json.loads(request.content)
    return httpx.Response(200, json={
        "id": "order_123", "entity": "order", "amount": body["amount"], "amount_paid": 0,
        "amount_due": body["amount"], "currency": body["currency"], "receipt": body["receipt"],
        "status": "created", "attempts": 0, "notes": body["notes"],
    })


def _paid_order(receipt: str, key: str, *, amount: int = 50000) -> dict:
    return {
        "id": "order_123", "entity": "order", "amount": amount, "amount_paid": amount,
        "amount_due": 0, "currency": "INR", "receipt": receipt, "status": "paid", "attempts": 1,
        "notes": {"effectKey": key},
    }


@respx.mock
@pytest.mark.asyncio
async def test_order_created_goes_pending_external(spine_session_factory) -> None:
    event_id, tenant_id = await _seed_event(spine_session_factory)
    key, _ = _identifiers(event_id, tenant_id)
    respx.post(POST_URL).mock(side_effect=_create_respond)
    dispatcher, _ = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"  # order created, not paid


@respx.mock
@pytest.mark.asyncio
async def test_accepted_then_paid_is_done(spine_session_factory) -> None:
    event_id, tenant_id = await _seed_event(spine_session_factory)
    key, receipt = _identifiers(event_id, tenant_id)
    respx.post(POST_URL).mock(side_effect=_create_respond)
    dispatcher, reconciler = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"

    respx.get(f"{BASE}/v1/orders/order_123").mock(return_value=httpx.Response(200, json=_paid_order(receipt, key)))
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "DONE"  # provider reports paid


@respx.mock
@pytest.mark.asyncio
async def test_accepted_then_failed_is_failed(spine_session_factory) -> None:
    event_id, tenant_id = await _seed_event(spine_session_factory)
    key, receipt = _identifiers(event_id, tenant_id)
    respx.post(POST_URL).mock(side_effect=_create_respond)
    dispatcher, reconciler = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()

    failed = _paid_order(receipt, key)
    failed["status"] = "failed"
    respx.get(f"{BASE}/v1/orders/order_123").mock(return_value=httpx.Response(200, json=failed))
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "FAILED"


@respx.mock
@pytest.mark.asyncio
async def test_ambiguous_then_reconcile_by_receipt_match(spine_session_factory) -> None:
    """Acceptance: order created, response lost → UNKNOWN → reconcile by receipt → MATCH."""
    event_id, tenant_id = await _seed_event(spine_session_factory)
    key, receipt = _identifiers(event_id, tenant_id)

    respx.post(POST_URL).mock(side_effect=httpx.ReadTimeout("lost response"))
    dispatcher, reconciler = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "REQUIRES_RECONCILIATION"

    respx.get(f"{BASE}/v1/orders", params={"receipt": receipt}).mock(
        return_value=httpx.Response(200, json={"entity": "collection", "count": 1,
                                               "items": [_paid_order(receipt, key)]})
    )
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "DONE"


@respx.mock
@pytest.mark.asyncio
async def test_ambiguous_then_reconcile_drift_escalates(spine_session_factory) -> None:
    """Order exists but amount mismatches → DRIFT → ESCALATED, never SUCCESS."""
    event_id, tenant_id = await _seed_event(spine_session_factory)
    key, receipt = _identifiers(event_id, tenant_id)

    respx.post(POST_URL).mock(side_effect=httpx.ReadTimeout("lost response"))
    dispatcher, reconciler = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()

    respx.get(f"{BASE}/v1/orders", params={"receipt": receipt}).mock(
        return_value=httpx.Response(200, json={"entity": "collection", "count": 1,
                                               "items": [_paid_order(receipt, key, amount=1)]})
    )
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "ESCALATED"


@respx.mock
@pytest.mark.asyncio
async def test_duplicate_receipt_reconciles_existing_order(spine_session_factory) -> None:
    """A duplicate-receipt create (prior attempt already landed) → reconcile to DONE."""
    event_id, tenant_id = await _seed_event(spine_session_factory)
    key, receipt = _identifiers(event_id, tenant_id)

    respx.post(POST_URL).mock(return_value=httpx.Response(400, json={
        "error": {"code": "BAD_REQUEST_ERROR", "field": "receipt",
                  "description": "receipt already used"},
    }))
    dispatcher, reconciler = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "REQUIRES_RECONCILIATION"

    respx.get(f"{BASE}/v1/orders", params={"receipt": receipt}).mock(
        return_value=httpx.Response(200, json={"entity": "collection", "count": 1,
                                               "items": [_paid_order(receipt, key)]})
    )
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "DONE"
