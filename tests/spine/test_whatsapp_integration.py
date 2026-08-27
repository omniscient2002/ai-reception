"""Integration: dispatcher + reconciler with the WhatsApp adapter (respx)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.router import RoutingEffectHandler, RoutingEffectObserver
from spine.adapters.effects.whatsapp import WhatsAppAdapter
from spine.domain.effects import EffectDefinition, EffectId
from spine.infra.dispatcher import Dispatcher
from spine.infra.effects_repo import EffectAttemptRepository, EffectStateRepository
from spine.infra.integrations import SqlIntegrationConfigRepository
from spine.infra.models import EffectStateRow, IntegrationConfigRow, OutboxEventRow
from spine.infra.reconcile import Reconciler

BASE = "https://graph.facebook.com/v21.0"
URL = f"{BASE}/12345/messages"
MANIFEST = {"BookingCreated": (EffectDefinition("whatsapp.send", "whatsapp"),)}


class _Credentials:
    def resolve(self, account) -> str | None:
        return "x"  # noqa: S107


async def _seed_event(spine_session_factory) -> uuid4:
    """Seed the event plus its tenant's trusted WhatsApp integration config.

    The account id is resolved server-side from the config (account "12345"), not from the
    event payload — mirroring the trusted materialization flow.
    """
    tenant_id = uuid4()
    async with spine_session_factory() as s:
        event = OutboxEventRow(tenant_id=tenant_id, event_type="BookingCreated",
                               payload={"to": "+919999999999", "confirmation_code": "DM-1"})
        s.add(event)
        s.add(IntegrationConfigRow(tenant_id=tenant_id, provider="whatsapp", account_id="12345"))
        await s.commit()
        return event.id


async def _status(spine_session_factory, effect_key: str) -> str:
    async with spine_session_factory() as s:
        row = await s.get(EffectStateRow, effect_key)
        return row.status


def _build(spine_session_factory, adapter):
    states = EffectStateRepository(spine_session_factory)
    attempts = EffectAttemptRepository(spine_session_factory)
    integrations = SqlIntegrationConfigRepository(spine_session_factory)
    dispatcher = Dispatcher(states, attempts, RoutingEffectHandler({"whatsapp": adapter}),
                            MANIFEST, spine_session_factory, now=lambda: datetime.now(UTC),
                            integrations=integrations)
    reconciler = Reconciler(states, attempts, RoutingEffectObserver({"whatsapp": adapter}),
                            now=lambda: datetime.now(UTC), backoff_seconds=0)
    return dispatcher, reconciler


def _adapter() -> WhatsAppAdapter:
    return WhatsAppAdapter(BASE, _Credentials())


@respx.mock
@pytest.mark.asyncio
async def test_accepted_goes_pending_external(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    respx.post(URL).mock(return_value=httpx.Response(200, json={"messages": [{"id": "wamid.X"}]}))
    dispatcher, _ = _build(spine_session_factory, _adapter())
    await dispatcher.materialize()
    await dispatcher.dispatch()
    key = EffectId(event_id, "whatsapp.send").key
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"  # accepted, not done


@respx.mock
@pytest.mark.asyncio
async def test_ambiguous_then_reconcile_unknown_escalates(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    key = EffectId(event_id, "whatsapp.send").key
    respx.post(URL).mock(side_effect=httpx.ReadTimeout("lost response"))
    adapter = _adapter()
    dispatcher, reconciler = _build(spine_session_factory, adapter)
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "REQUIRES_RECONCILIATION"

    # no pull reconciliation → UNKNOWN → bounded → escalate
    for _ in range(4):
        await reconciler.reconcile()
    await reconciler.escalate_exhausted()
    assert await _status(spine_session_factory, key) == "ESCALATED"
