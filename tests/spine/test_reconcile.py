"""Reconciliation tests: settle UNKNOWN from provider truth, bounded + idempotent."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from spine.domain.effects import DEFAULT_MANIFEST, EffectId
from spine.infra.dispatcher import Dispatcher
from spine.infra.effects_repo import EffectAttemptRepository, EffectStateRepository
from spine.infra.models import EffectStateRow, OutboxEventRow
from spine.infra.reconcile import Reconciler
from tests.spine.effect_fakes import FakeEffectProvider


async def _seed_event(spine_session_factory) -> uuid4:
    async with spine_session_factory() as s:
        event = OutboxEventRow(tenant_id=uuid4(), event_type="BookingCreated",
                               payload={"resource_id": str(uuid4())})
        s.add(event)
        await s.commit()
        return event.id


async def _status(spine_session_factory, effect_key: str) -> str:
    async with spine_session_factory() as s:
        row = await s.get(EffectStateRow, effect_key)
        return row.status


@pytest.mark.asyncio
async def test_reconcile_unknown_to_success(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()
    provider.set_behavior("calendar.sync", "ambiguous")
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    states = EffectStateRepository(spine_session_factory)
    attempts = EffectAttemptRepository(spine_session_factory)
    dispatcher = Dispatcher(states, attempts, provider, DEFAULT_MANIFEST, spine_session_factory, now=lambda: now[0])
    reconciler = Reconciler(states, attempts, provider, now=lambda: now[0])

    await dispatcher.materialize()
    await dispatcher.dispatch()
    calendar_key = EffectId(event_id, "calendar.sync").key
    assert await _status(spine_session_factory, calendar_key) == "REQUIRES_RECONCILIATION"

    await reconciler.reconcile()
    # provider truth says SUCCESS → reconciled to DONE, no duplicate effect
    assert await _status(spine_session_factory, calendar_key) == "DONE"
    assert calendar_key in provider.applied  # applied exactly once, no duplicate


@pytest.mark.asyncio
async def test_reconcile_is_idempotent(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()
    provider.set_behavior("calendar.sync", "ambiguous")
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    states = EffectStateRepository(spine_session_factory)
    attempts = EffectAttemptRepository(spine_session_factory)
    dispatcher = Dispatcher(states, attempts, provider, DEFAULT_MANIFEST, spine_session_factory, now=lambda: now[0])
    reconciler = Reconciler(states, attempts, provider, now=lambda: now[0])

    await dispatcher.materialize()
    await dispatcher.dispatch()
    calendar_key = EffectId(event_id, "calendar.sync").key

    await reconciler.reconcile()
    first = await _status(spine_session_factory, calendar_key)
    await reconciler.reconcile()  # second run must be a no-op
    second = await _status(spine_session_factory, calendar_key)
    assert first == second == "DONE"
    assert calendar_key in provider.applied  # applied exactly once, no duplicate


@pytest.mark.asyncio
async def test_reconcile_bounded_then_escalates(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()
    provider.set_behavior("calendar.sync", "ambiguous")
    # observer never learns the truth
    async def unknown(intent):
        from spine.domain.effects import ReconciliationOutcome, ReconciliationVerdict

        return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN)

    provider.read_observed = unknown  # type: ignore[method-assign]

    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    states = EffectStateRepository(spine_session_factory)
    attempts = EffectAttemptRepository(spine_session_factory)
    dispatcher = Dispatcher(states, attempts, provider, DEFAULT_MANIFEST, spine_session_factory, now=lambda: now[0])
    reconciler = Reconciler(states, attempts, provider, now=lambda: now[0], backoff_seconds=1)

    await dispatcher.materialize()
    await dispatcher.dispatch()
    calendar_key = EffectId(event_id, "calendar.sync").key
    assert await _status(spine_session_factory, calendar_key) == "REQUIRES_RECONCILIATION"

    for _ in range(4):  # max_reconciliation_attempts = 3 (default)
        await reconciler.reconcile()
        now[0] += timedelta(seconds=2)
    await reconciler.escalate_exhausted()
    assert await _status(spine_session_factory, calendar_key) == "ESCALATED"
