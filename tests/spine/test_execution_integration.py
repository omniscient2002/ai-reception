"""Integration tests: Decision Engine → Execution Engine → Postgres."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from spine.capabilities.registry import REGISTRY, CapabilityResolver
from spine.domain.booking import Booking, BookingStatus
from spine.domain.errors import SlotConflict
from spine.domain.time import TimeWindow
from spine.infra.repositories import SqlBookingRepository
from spine.runtime.decision.context import ActorContext, TrustLevel
from spine.runtime.decision.engine import DecisionEngine
from spine.runtime.decision.preconditions import slot_free
from spine.runtime.decision.proposal import Proposal
from spine.runtime.decision.snapshot import StateSnapshot
from spine.runtime.execution.claim import InMemoryClaimStore
from spine.runtime.execution.engine import ExecutionEngine


def _window(start: int = 10, end: int = 11) -> TimeWindow:
    return TimeWindow(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC))


def _context() -> ActorContext:
    return ActorContext(
        tenant_id=uuid4(), actor_id=uuid4(),
        permissions=frozenset({"booking.write"}), trust=TrustLevel.IDENTIFIED,
    )


def _snapshot(free: frozenset[tuple[uuid4, TimeWindow]] = frozenset()) -> StateSnapshot:
    now = datetime.now(UTC)
    return StateSnapshot(
        captured_at=now, expires_at=now + timedelta(seconds=300),
        aggregate_versions=frozenset(), policy_version=1, free_windows=free,
    )


@pytest.mark.asyncio
async def test_decide_then_execute_persists_booking(spine_session_factory) -> None:
    decision_engine = DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})
    execution_engine = ExecutionEngine(SqlBookingRepository(spine_session_factory), InMemoryClaimStore())

    context = _context()
    resource = uuid4()
    window = _window()
    proposal = Proposal("booking.create", {"resource_id": resource, "window": window}, "book", 0.9, "t1")
    snapshot = _snapshot(free=frozenset({(resource, _window(9, 12))}))

    decision = decision_engine.decide(proposal, snapshot, context)
    result = await execution_engine.execute(decision, proposal.arguments)

    assert result.booking.status is BookingStatus.CONFIRMED
    assert result.booking.id is not None
    assert result.booking.tenant_id == context.tenant_id


@pytest.mark.asyncio
async def test_duplicate_execution_is_idempotent(spine_session_factory) -> None:
    decision_engine = DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})
    execution_engine = ExecutionEngine(SqlBookingRepository(spine_session_factory), InMemoryClaimStore())

    context = _context()
    resource = uuid4()
    window = _window()
    proposal = Proposal("booking.create", {"resource_id": resource, "window": window}, "book", 0.9, "t1")
    snapshot = _snapshot(free=frozenset({(resource, _window(9, 12))}))

    decision = decision_engine.decide(proposal, snapshot, context)
    first = await execution_engine.execute(decision, proposal.arguments)
    second = await execution_engine.execute(decision, proposal.arguments)

    assert first.booking.id == second.booking.id  # same effect


@pytest.mark.asyncio
async def test_stale_snapshot_rejected_at_commit(spine_session_factory) -> None:
    """A fresh-looking decision is voided when the slot got taken after the snapshot."""
    decision_engine = DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})
    execution_engine = ExecutionEngine(SqlBookingRepository(spine_session_factory), InMemoryClaimStore())

    resource = uuid4()
    window = _window()
    # another caller already occupies the slot (different idempotency key)
    await SqlBookingRepository(spine_session_factory).insert(
        Booking(tenant_id=uuid4(), resource_id=resource, window=window).confirm("DM-OTHER"),
        idempotency_key="other-caller",
    )

    context = _context()
    proposal = Proposal("booking.create", {"resource_id": resource, "window": window}, "book", 0.9, "t1")
    # snapshot claims the slot is free (stale), so the Decision Engine approves…
    snapshot = _snapshot(free=frozenset({(resource, _window(9, 12))}))
    decision = decision_engine.decide(proposal, snapshot, context)

    # …but the database refuses at commit.
    with pytest.raises(SlotConflict):
        await execution_engine.execute(decision, proposal.arguments)
