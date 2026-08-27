"""DB-backed security/concurrency attacks against the spine."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from spine.capabilities.registry import Risk
from spine.domain.audit import ActionExecution
from spine.domain.booking import Booking
from spine.domain.errors import IdempotencyConflict, SlotConflict, StaleDecision
from spine.domain.events import OutboxEvent
from spine.domain.time import TimeWindow
from spine.infra.db import make_engine, make_session_factory
from spine.infra.models import BookingRow, OutboxEventRow
from spine.infra.repositories import SqlBookingRepository
from spine.runtime.decision.decision import Decision, Disposition
from spine.runtime.decision.snapshot import StateSnapshot
from spine.runtime.execution.claim import InMemoryClaimStore
from spine.runtime.execution.engine import ExecutionEngine


def _window(start: int = 10, end: int = 11) -> TimeWindow:
    return TimeWindow(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC))


def _booking(tenant_id, resource_id, start: int = 10, end: int = 11) -> Booking:
    return Booking(tenant_id=tenant_id, resource_id=resource_id, window=_window(start, end))


# --- idempotency-key reuse ---

@pytest.mark.asyncio
async def test_idempotency_key_reuse_different_payload_rejected(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    await repo.insert(_booking(tenant, resource, 10, 11).confirm("DM-1"), idempotency_key="K")
    with pytest.raises(IdempotencyConflict):
        await repo.insert(_booking(tenant, resource, 12, 13).confirm("DM-2"), idempotency_key="K")


@pytest.mark.asyncio
async def test_idempotency_key_reuse_same_payload_is_idempotent(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    first = await repo.insert(_booking(tenant, resource).confirm("DM-1"), idempotency_key="K")
    second = await repo.insert(_booking(tenant, resource).confirm("DM-2"), idempotency_key="K")
    assert first.id == second.id


# --- replay 100x → one effect ---

@pytest.mark.asyncio
async def test_replay_100x_one_effect(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    ids = {r.id for r in [await repo.insert(_booking(tenant, resource).confirm("DM-1"), idempotency_key="K") for _ in range(100)]}
    assert len(ids) == 1
    async with spine_session_factory() as s:
        count = (await s.execute(select(func.count()).select_from(BookingRow))).scalar_one()
    assert count == 1


# --- 1000 concurrent identical bookings → exactly one winner ---

@pytest.mark.asyncio
async def test_1000_concurrent_single_winner(spine_session_factory, spine_engine) -> None:
    # A dedicated pool sized under Postgres's default max_connections=100.
    engine = make_engine(spine_engine.url, pool_size=80, max_overflow=0)
    repo = SqlBookingRepository(make_session_factory(engine))
    resource = uuid4()
    tenant = uuid4()
    try:
        results = await asyncio.gather(*[
            repo.insert(_booking(tenant, resource).confirm(f"DM-{i}"), idempotency_key=f"k-{i}")
            for i in range(1000)
        ], return_exceptions=True)
    finally:
        await engine.dispose()
    winners = [r for r in results if isinstance(r, Booking)]
    assert len(winners) == 1, f"expected 1 winner, got {len(winners)}"
    # The invariant: the database holds exactly one booking for the resource, regardless of
    # how the 999 losers failed (SlotConflict, connection exhaustion, or timeout).
    async with spine_session_factory() as s:
        count = (await s.execute(
            select(func.count()).select_from(BookingRow).where(BookingRow.resource_id == resource)
        )).scalar_one()
    assert count == 1


# --- cross-tenant (application-level scoping) ---

@pytest.mark.asyncio
async def test_tenant_a_cannot_see_tenant_b_booking(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant_a = uuid4()
    tenant_b = uuid4()
    # different resources (a resource is tenant-scoped in reality); same idempotency key
    a_booking = await repo.insert(_booking(tenant_a, uuid4()).confirm("DM-A"), idempotency_key="KA")
    b_booking = await repo.insert(_booking(tenant_b, uuid4()).confirm("DM-B"), idempotency_key="KA")
    assert b_booking.tenant_id == tenant_b
    assert a_booking.tenant_id == tenant_a
    assert b_booking.id != a_booking.id  # tenant B got its own booking, not A's


# --- stale snapshot cannot mutate ---

@pytest.mark.asyncio
async def test_expired_snapshot_rejected(spine_session_factory) -> None:
    engine = ExecutionEngine(SqlBookingRepository(spine_session_factory), InMemoryClaimStore())
    now = datetime.now(UTC)
    expired = StateSnapshot(captured_at=now - timedelta(seconds=60), expires_at=now - timedelta(seconds=30),
                            aggregate_versions=frozenset(), policy_version=1)
    decision = Decision(Disposition.AUTOMATIC, "booking.create", 1, Risk.MEDIUM, (), (), expired,
                        expired.expires_at, "k", uuid4())
    with pytest.raises(StaleDecision):
        await engine.execute(decision, {"resource_id": uuid4(), "window": _window()})
    async with spine_session_factory() as s:
        count = (await s.execute(select(func.count()).select_from(BookingRow))).scalar_one()
    assert count == 0


# --- direct repository mutation still respects DB constraints ---

@pytest.mark.asyncio
async def test_direct_repo_mutation_still_enforces_no_double_booking(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    resource = uuid4()
    await repo.insert(_booking(uuid4(), resource, 10, 12).confirm("DM-1"), idempotency_key="k1")
    with pytest.raises(SlotConflict):
        await repo.insert(_booking(uuid4(), resource, 11, 13).confirm("DM-2"), idempotency_key="k2")


@pytest.mark.asyncio
async def test_outbox_never_duplicated_on_replay(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    for _ in range(3):
        await repo.insert(
            _booking(tenant, resource).confirm("DM-1"), idempotency_key="K",
            outbox=OutboxEvent("BookingCreated", {}),
            action=ActionExecution("booking.create", 1, "AUTOMATIC", "CONFIRMED", None),
        )
    async with spine_session_factory() as s:
        count = (await s.execute(select(func.count()).select_from(OutboxEventRow))).scalar_one()
    assert count == 1
