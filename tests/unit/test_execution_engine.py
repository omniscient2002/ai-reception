"""Unit tests for the Execution Engine (fencing, staleness, transition) — no DB."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from spine.capabilities.registry import Risk
from spine.domain.booking import Booking, BookingStatus
from spine.domain.errors import StaleDecision
from spine.domain.time import TimeWindow
from spine.runtime.decision.decision import Decision, Disposition
from spine.runtime.decision.snapshot import StateSnapshot
from spine.runtime.execution.claim import AlreadyExecuted, ExecutionClaim, InMemoryClaimStore
from spine.runtime.execution.engine import ExecutionEngine


class FakeBookingRepository:
    def __init__(self) -> None:
        self.inserted: list[Booking] = []

    async def insert(self, booking: Booking, idempotency_key: str, *, outbox=None, action=None, expected_versions=frozenset()) -> Booking:
        self.inserted.append(booking)
        return booking


def _window(start: int = 10, end: int = 11) -> TimeWindow:
    return TimeWindow(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC))


def _snapshot(expires_in: int = 30) -> StateSnapshot:
    now = datetime.now(UTC)
    return StateSnapshot(
        captured_at=now, expires_at=now + timedelta(seconds=expires_in),
        aggregate_versions=frozenset(), policy_version=1,
    )


def _decision(*, tenant_id: uuid4 | None = None, snapshot: StateSnapshot | None = None, key: str = "key-1") -> Decision:
    snap = snapshot or _snapshot()
    return Decision(
        disposition=Disposition.AUTOMATIC, capability="booking.create", version=1, risk=Risk.MEDIUM,
        reasons=(), approvals_required=(), state_snapshot=snap, expires_at=snap.expires_at,
        idempotency_key=key, tenant_id=tenant_id or uuid4(),
    )


@pytest.mark.asyncio
async def test_execute_confirms_booking() -> None:
    repo = FakeBookingRepository()
    engine = ExecutionEngine(repo, InMemoryClaimStore())
    result = await engine.execute(_decision(), {"resource_id": uuid4(), "window": _window()})
    assert result.booking.status is BookingStatus.CONFIRMED
    assert result.booking.has_confirmation
    assert len(repo.inserted) == 1


@pytest.mark.asyncio
async def test_stale_snapshot_rejected() -> None:
    repo = FakeBookingRepository()
    engine = ExecutionEngine(repo, InMemoryClaimStore())
    expired = _snapshot(expires_in=-1)  # already expired
    with pytest.raises(StaleDecision):
        await engine.execute(_decision(snapshot=expired), {"resource_id": uuid4(), "window": _window()})
    assert repo.inserted == []


@pytest.mark.asyncio
async def test_fenced_by_other_worker() -> None:
    repo = FakeBookingRepository()
    claims = InMemoryClaimStore()
    decision = _decision()
    await claims.acquire(decision.idempotency_key, "other-worker")  # another worker holds the lease
    engine = ExecutionEngine(repo, claims)
    with pytest.raises(AlreadyExecuted):
        await engine.execute(decision, {"resource_id": uuid4(), "window": _window()})
    assert repo.inserted == []


@pytest.mark.asyncio
async def test_claim_exclusive() -> None:
    store = InMemoryClaimStore()
    claim = await store.acquire("k", "w1")
    assert claim is not None
    assert await store.acquire("k", "w2") is None
    await store.release(claim)
    assert await store.acquire("k", "w2") is not None


@pytest.mark.asyncio
async def test_claim_expires_and_is_reclaimable() -> None:
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    store = InMemoryClaimStore(now=lambda: now[0])
    await store.acquire("k", "w1", lease_seconds=1)
    assert await store.acquire("k", "w2") is None  # still leased
    now[0] += timedelta(seconds=2)
    assert await store.acquire("k", "w2") is not None  # lease expired


@pytest.mark.asyncio
async def test_release_requires_matching_fencing_token() -> None:
    store = InMemoryClaimStore()
    c1 = await store.acquire("k", "w1")
    assert c1 is not None
    # a stale claim object (different token) cannot release the live claim
    stale = ExecutionClaim("k", "w1", "wrong-token", datetime(2026, 8, 27, tzinfo=UTC))
    await store.release(stale)
    assert await store.acquire("k", "w2") is None  # still held by w1
