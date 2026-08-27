"""Dispatcher integration tests (multi-effect, retry identity, ambiguity, fencing)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from spine.domain.effects import DEFAULT_MANIFEST, EffectId
from spine.infra.dispatcher import Dispatcher
from spine.infra.effects_repo import EffectAttemptRepository, EffectStateRepository
from spine.infra.models import EffectStateRow, OutboxEventRow
from tests.spine.effect_fakes import FakeEffectProvider


async def _seed_event(spine_session_factory) -> uuid4:
    async with spine_session_factory() as s:
        event = OutboxEventRow(tenant_id=uuid4(), event_type="BookingCreated",
                               payload={"resource_id": str(uuid4())})
        s.add(event)
        await s.commit()
        return event.id


async def _effect_keys(spine_session_factory, event_id) -> set[str]:
    async with spine_session_factory() as s:
        rows = (await s.execute(select(EffectStateRow.effect_key).where(EffectStateRow.event_id == event_id))).scalars().all()
    return set(rows)


async def _status(spine_session_factory, effect_key: str) -> str:
    async with spine_session_factory() as s:
        row = await s.get(EffectStateRow, effect_key)
        return row.status


def _dispatcher(spine_session_factory, provider, now) -> Dispatcher:
    return Dispatcher(
        EffectStateRepository(spine_session_factory),
        EffectAttemptRepository(spine_session_factory),
        provider, DEFAULT_MANIFEST, spine_session_factory,
        now=now, retry_backoff_seconds=1,
    )


@pytest.mark.asyncio
async def test_one_event_materializes_three_independent_effects(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    dispatcher = _dispatcher(spine_session_factory, FakeEffectProvider(), lambda: datetime.now(UTC))
    await dispatcher.materialize()
    keys = await _effect_keys(spine_session_factory, event_id)
    assert keys == {EffectId(event_id, "calendar.sync").key,
                    EffectId(event_id, "whatsapp.send").key,
                    EffectId(event_id, "email.send").key}


@pytest.mark.asyncio
async def test_success_dispatches_each_effect_once(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()
    dispatcher = _dispatcher(spine_session_factory, provider, lambda: datetime.now(UTC))
    await dispatcher.materialize()
    await dispatcher.dispatch()
    assert provider.applied_count == 3
    for key in await _effect_keys(spine_session_factory, event_id):
        assert await _status(spine_session_factory, key) == "DONE"


@pytest.mark.asyncio
async def test_concurrent_dispatch_claims_each_effect_once(spine_session_factory) -> None:
    """20 concurrent dispatchers must not double-dispatch an effect (DB fencing)."""
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()
    dispatcher = _dispatcher(spine_session_factory, provider, lambda: datetime.now(UTC))
    await dispatcher.materialize()

    await asyncio.gather(*[dispatcher.dispatch() for _ in range(20)])

    assert provider.applied_count == 3  # 3 effects, each applied exactly once
    for key in await _effect_keys(spine_session_factory, event_id):
        assert provider.attempt_log.count(key) == 1
        assert await _status(spine_session_factory, key) == "DONE"


@pytest.mark.asyncio
async def test_retryable_error_schedules_retry_then_succeeds(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()
    provider.set_behavior("calendar.sync", "retryable")
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    dispatcher = _dispatcher(spine_session_factory, provider, lambda: now[0])

    await dispatcher.materialize()
    await dispatcher.dispatch()
    calendar_key = EffectId(event_id, "calendar.sync").key
    assert await _status(spine_session_factory, calendar_key) == "PENDING"  # retry scheduled

    provider.set_behavior("calendar.sync", "success")
    now[0] += timedelta(seconds=2)  # backoff elapsed
    await dispatcher.dispatch()
    assert await _status(spine_session_factory, calendar_key) == "DONE"
    # same logical effect identity across the retry
    assert provider.attempt_log.count(calendar_key) == 2


@pytest.mark.asyncio
async def test_ambiguous_error_is_never_retried(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()
    provider.set_behavior("calendar.sync", "ambiguous")
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    dispatcher = _dispatcher(spine_session_factory, provider, lambda: now[0])

    await dispatcher.materialize()
    await dispatcher.dispatch()
    calendar_key = EffectId(event_id, "calendar.sync").key
    assert await _status(spine_session_factory, calendar_key) == "REQUIRES_RECONCILIATION"
    # the provider actually applied it (once), and we did NOT retry
    assert calendar_key in provider.applied
    assert provider.attempt_log.count(calendar_key) == 1

    now[0] += timedelta(seconds=60)
    await dispatcher.dispatch()  # nothing to dispatch — ambiguous is not retried
    assert provider.attempt_log.count(calendar_key) == 1


@pytest.mark.asyncio
async def test_unclassified_exception_fails_safe_to_unknown(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()

    async def boom(intent):
        raise ValueError("unexpected bug")

    provider.handle = boom  # type: ignore[method-assign]
    dispatcher = _dispatcher(spine_session_factory, provider, lambda: datetime.now(UTC))
    await dispatcher.materialize()
    await dispatcher.dispatch()
    calendar_key = EffectId(event_id, "calendar.sync").key
    assert await _status(spine_session_factory, calendar_key) == "REQUIRES_RECONCILIATION"


@pytest.mark.asyncio
async def test_stale_worker_cannot_settle_after_lease_expiry(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory)
    states = EffectStateRepository(spine_session_factory)
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    dispatcher = _dispatcher(spine_session_factory, FakeEffectProvider(), lambda: now[0])
    await dispatcher.materialize()
    calendar_key = EffectId(event_id, "calendar.sync").key

    claim_a = await states.claim(calendar_key, "worker-a", now[0], lease_seconds=1)
    assert claim_a is not None and claim_a.fencing_token is not None

    # Lease expiry → reaper marks it UNKNOWN (reconciliation), never retryable.
    now[0] += timedelta(seconds=2)
    await states.reap_stale(now[0])
    assert await _status(spine_session_factory, calendar_key) == "REQUIRES_RECONCILIATION"

    # The stale worker can no longer settle: the state moved past DISPATCHED and its
    # fencing token no longer matches.
    settled = await states.settle(calendar_key, claim_a.fencing_token, status="DONE")
    assert settled is False


@pytest.mark.asyncio
async def test_reaper_never_blind_retries_expired_dispatch(spine_session_factory) -> None:
    """A crashed worker (DISPATCHED past lease) is reconciled, NOT re-dispatched."""
    event_id = await _seed_event(spine_session_factory)
    provider = FakeEffectProvider()
    provider.set_behavior("calendar.sync", "ambiguous")  # provider applied, response lost
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    states = EffectStateRepository(spine_session_factory)
    dispatcher = _dispatcher(spine_session_factory, provider, lambda: now[0])
    await dispatcher.materialize()
    calendar_key = EffectId(event_id, "calendar.sync").key

    # Simulate a worker that claimed, called the provider (which applied), then crashed
    # before settling: the effect is left DISPATCHED past its lease.
    await states.claim(calendar_key, "worker-a", now[0], lease_seconds=1)
    now[0] += timedelta(seconds=2)
    await states.reap_stale(now[0])

    assert await _status(spine_session_factory, calendar_key) == "REQUIRES_RECONCILIATION"
    # The dispatcher does NOT re-attempt it (a blind retry would duplicate the effect).
    attempts_before = provider.attempt_log.count(calendar_key)
    await dispatcher.dispatch()
    assert provider.attempt_log.count(calendar_key) == attempts_before
