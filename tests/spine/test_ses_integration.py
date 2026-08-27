"""Integration: dispatcher + reconciler with the SES adapter (respx)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.router import RoutingEffectHandler, RoutingEffectObserver
from spine.adapters.effects.ses import SesAdapter
from spine.domain.effects import EffectDefinition, EffectId
from spine.infra.dispatcher import Dispatcher
from spine.infra.effects_repo import EffectAttemptRepository, EffectStateRepository
from spine.infra.models import EffectStateRow, OutboxEventRow
from spine.infra.reconcile import Reconciler

BASE = "https://email.us-east-1.amazonaws.com"
POST_URL = f"{BASE}/v2/email/outbound-emails"
MANIFEST = {"BookingCreated": (EffectDefinition("email.send", "email"),)}


class _Credentials:
    def resolve(self, account) -> str | None:
        return "x"  # noqa: S107


async def _seed_event(spine_session_factory) -> uuid4:
    async with spine_session_factory() as s:
        event = OutboxEventRow(tenant_id=uuid4(), event_type="BookingCreated",
                               payload={"to": "patient@example.com", "confirmation_code": "DM-1", "account_id": "us-east-1"})
        s.add(event)
        await s.commit()
        return event.id


async def _status(spine_session_factory, effect_key: str) -> str:
    async with spine_session_factory() as s:
        row = await s.get(EffectStateRow, effect_key)
        return row.status


def _build(spine_session_factory, adapter):
    states = EffectStateRepository(spine_session_factory)
    attempts = EffectAttemptRepository(spine_session_factory)
    dispatcher = Dispatcher(states, attempts, RoutingEffectHandler({"email": adapter}),
                            MANIFEST, spine_session_factory, now=lambda: datetime.now(UTC))
    reconciler = Reconciler(states, attempts, RoutingEffectObserver({"email": adapter}),
                            now=lambda: datetime.now(UTC), backoff_seconds=0)
    return dispatcher, reconciler


def _adapter() -> SesAdapter:
    return SesAdapter(BASE, _Credentials())


@respx.mock
@pytest.mark.asyncio
async def test_accepted_then_delivery_is_done(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    key = EffectId(event_id, "email.send").key

    respx.post(POST_URL).mock(return_value=httpx.Response(200, json={"MessageId": "msg-123"}))
    dispatcher, reconciler = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"  # accepted, not done

    respx.get(f"{BASE}/v2/email/insights/msg-123").mock(return_value=httpx.Response(200, json={
        "Insights": [{"Events": [{"Type": "SEND"}, {"Type": "DELIVERY"}]}],
    }))
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "DONE"  # delivery discovered via reconciliation


@respx.mock
@pytest.mark.asyncio
async def test_accepted_then_bounce_is_failed(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    key = EffectId(event_id, "email.send").key

    respx.post(POST_URL).mock(return_value=httpx.Response(200, json={"MessageId": "msg-123"}))
    dispatcher, reconciler = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()

    respx.get(f"{BASE}/v2/email/insights/msg-123").mock(return_value=httpx.Response(200, json={
        "Insights": [{"Events": [{"Type": "SEND"}, {"Type": "BOUNCE"}]}],
    }))
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "FAILED"


@respx.mock
@pytest.mark.asyncio
async def test_ambiguous_send_no_message_id_escalates(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    key = EffectId(event_id, "email.send").key

    respx.post(POST_URL).mock(side_effect=httpx.ReadTimeout("lost response"))
    dispatcher, reconciler = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "REQUIRES_RECONCILIATION"

    # no MessageId → read_observed returns UNKNOWN → bounded → escalate
    for _ in range(4):
        await reconciler.reconcile()
    await reconciler.escalate_exhausted()
    assert await _status(spine_session_factory, key) == "ESCALATED"
