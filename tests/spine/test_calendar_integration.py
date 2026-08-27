"""Integration: dispatcher + reconciler with the real Google Calendar adapter (respx)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.google_calendar import GoogleCalendarAdapter
from spine.adapters.effects.router import RoutingEffectHandler, RoutingEffectObserver
from spine.domain.effects import EffectDefinition, EffectId
from spine.infra.dispatcher import Dispatcher
from spine.infra.effects_repo import EffectAttemptRepository, EffectStateRepository
from spine.infra.models import EffectStateRow, OutboxEventRow
from spine.infra.reconcile import Reconciler

BASE = "https://calendar.example.com"
URL = f"{BASE}/calendars/primary/events"
MANIFEST = {"BookingCreated": (EffectDefinition("calendar.sync", "calendar"),)}


async def _seed_event(spine_session_factory) -> tuple[uuid4, str]:
    async with spine_session_factory() as s:
        event = OutboxEventRow(tenant_id=uuid4(), event_type="BookingCreated",
                               payload={"resource_id": str(uuid4()), "confirmation_code": "DM-1"})
        s.add(event)
        await s.commit()
        return event.id, event.payload["resource_id"]


async def _status(spine_session_factory, effect_key: str) -> str:
    async with spine_session_factory() as s:
        row = await s.get(EffectStateRow, effect_key)
        return row.status


def _build(spine_session_factory, adapter):
    states = EffectStateRepository(spine_session_factory)
    attempts = EffectAttemptRepository(spine_session_factory)
    dispatcher = Dispatcher(states, attempts, RoutingEffectHandler({"calendar": adapter}),
                            MANIFEST, spine_session_factory, now=lambda: datetime.now(UTC))
    reconciler = Reconciler(states, attempts, RoutingEffectObserver({"calendar": adapter}),
                            now=lambda: datetime.now(UTC))
    return dispatcher, reconciler


@respx.mock
@pytest.mark.asyncio
async def test_success_flow_end_to_end(spine_session_factory) -> None:
    event_id, _ = await _seed_event(spine_session_factory)

    def respond(request):
        body = json.loads(request.content)
        return httpx.Response(200, json={"id": body["id"], "extendedProperties": body["extendedProperties"]})

    respx.post(URL).mock(side_effect=respond)
    adapter = _adapter()
    dispatcher, _ = _build(spine_session_factory, adapter)
    await dispatcher.materialize()
    await dispatcher.dispatch()
    key = EffectId(event_id, "calendar.sync").key
    assert await _status(spine_session_factory, key) == "DONE"


@respx.mock
@pytest.mark.asyncio
async def test_ambiguous_then_reconcile_match(spine_session_factory) -> None:
    """Acceptance: provider creates the event, response is lost → UNKNOWN → reconcile → MATCH."""
    event_id, resource_id = await _seed_event(spine_session_factory)
    key = EffectId(event_id, "calendar.sync").key

    # POST: response lost (timeout) — the provider *did* create the event.
    respx.post(URL).mock(side_effect=httpx.ReadTimeout("lost response"))

    adapter = _adapter()
    dispatcher, reconciler = _build(spine_session_factory, adapter)
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "REQUIRES_RECONCILIATION"

    # GET (reconcile): the event exists and matches.
    async def get_event(request):
        event_id_from_url = str(request.url.path).rsplit("/", 1)[-1]
        return httpx.Response(200, json={
            "id": event_id_from_url,
            "extendedProperties": {"shared": {"effectKey": key, "resourceId": resource_id}},
        })

    respx.get(url__regex=f"{BASE}/calendars/primary/events/.*").mock(side_effect=get_event)
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "DONE"


@respx.mock
@pytest.mark.asyncio
async def test_ambiguous_then_reconcile_drift_escalates(spine_session_factory) -> None:
    """Object exists but mismatched → DRIFT → ESCALATED, never SUCCESS."""
    event_id, _ = await _seed_event(spine_session_factory)
    key = EffectId(event_id, "calendar.sync").key

    respx.post(URL).mock(side_effect=httpx.ReadTimeout("lost response"))
    adapter = _adapter()
    dispatcher, reconciler = _build(spine_session_factory, adapter)
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, key) == "REQUIRES_RECONCILIATION"

    respx.get(url__regex=f"{BASE}/calendars/primary/events/.*").mock(
        side_effect=lambda request: httpx.Response(200, json={
            "id": str(request.url.path).rsplit("/", 1)[-1],
            "extendedProperties": {"shared": {"effectKey": "WRONG-EFFECT"}},
        })
    )
    await reconciler.reconcile()
    assert await _status(spine_session_factory, key) == "ESCALATED"


class _Credentials:
    def __init__(self, tokens: dict[tuple, str] | None = None) -> None:
        self._tokens = tokens or {}

    def resolve(self, account) -> str | None:
        return self._tokens.get((account.provider, str(account.tenant_id), account.account_id), "x")


def _adapter(base=BASE) -> GoogleCalendarAdapter:
    return GoogleCalendarAdapter(base, _Credentials())
