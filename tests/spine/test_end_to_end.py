"""End-to-end tests: identity → idempotency → snapshot → Decision → Execution → Postgres → reply.

Also verifies the transactional-outbox + audit guarantee: a committed booking always
has exactly one outbox event and one action-execution record.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from spine.application.booking import BookingService
from spine.capabilities.registry import REGISTRY, CapabilityResolver
from spine.domain.booking import Booking, BookingStatus
from spine.domain.time import TimeWindow
from spine.infra.models import ActionExecutionRow, BookingRow, OutboxEventRow
from spine.infra.repositories import SqlBookingRepository
from spine.infra.snapshot import SqlSnapshotProvider
from spine.runtime.decision.authorization import AuthorizationService
from spine.runtime.decision.context import AuthenticatedIdentity, TrustLevel
from spine.runtime.decision.engine import DecisionEngine
from spine.runtime.decision.preconditions import slot_free
from spine.runtime.decision.proposal import Proposal
from spine.runtime.execution.claim import InMemoryClaimStore
from spine.runtime.execution.engine import ExecutionEngine


def _window(start: int = 10, end: int = 11) -> TimeWindow:
    return TimeWindow(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC))


def _identity() -> AuthenticatedIdentity:
    return AuthenticatedIdentity(tenant_id=uuid4(), actor_id=uuid4(), actor_kind="ai_employee")


def _authorization() -> AuthorizationService:
    def permissions(identity: AuthenticatedIdentity) -> frozenset[str]:
        return frozenset({"booking.write", "knowledge.read"}) if identity.actor_kind == "ai_employee" else frozenset()

    return AuthorizationService(permissions, lambda _: TrustLevel.IDENTIFIED)


def _service(spine_session_factory) -> BookingService:
    repository = SqlBookingRepository(spine_session_factory)
    decision_engine = DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})
    execution_engine = ExecutionEngine(repository, InMemoryClaimStore())
    return BookingService(
        decision_engine, execution_engine, _authorization(),
        SqlSnapshotProvider(spine_session_factory), CapabilityResolver(REGISTRY), repository,
    )


async def _count(spine_session_factory, model) -> int:
    async with spine_session_factory() as session:
        return (await session.execute(select(func.count()).select_from(model))).scalar_one()


@pytest.mark.asyncio
async def test_book_confirms_and_records_audit(spine_session_factory) -> None:
    service = _service(spine_session_factory)
    resource = uuid4()
    proposal = Proposal("booking.create", {"resource_id": resource, "window": _window()}, "book", 0.9, "t1")

    reply = await service.book(proposal, _identity())

    assert "confirmed" in reply.text.lower()
    assert reply.booking is not None and reply.booking.status is BookingStatus.CONFIRMED
    assert await _count(spine_session_factory, BookingRow) == 1
    assert await _count(spine_session_factory, OutboxEventRow) == 1
    assert await _count(spine_session_factory, ActionExecutionRow) == 1


@pytest.mark.asyncio
async def test_slot_conflict_produces_safe_reply(spine_session_factory) -> None:
    service = _service(spine_session_factory)
    resource = uuid4()
    # another caller already occupies the slot (same resource, regardless of tenant)
    await SqlBookingRepository(spine_session_factory).insert(
        Booking(tenant_id=uuid4(), resource_id=resource, window=_window()).confirm("DM-OTHER"),
        idempotency_key="other-caller",
    )

    proposal = Proposal("booking.create", {"resource_id": resource, "window": _window()}, "book", 0.9, "t1")
    reply = await service.book(proposal, _identity())

    assert "confirmed" not in reply.text.lower()
    assert reply.booking is None


@pytest.mark.asyncio
async def test_malformed_proposal_produces_safe_reply(spine_session_factory) -> None:
    service = _service(spine_session_factory)
    proposal = Proposal("booking.create", {"resource_id": "not-a-uuid"}, "book", 0.9, "t1")
    reply = await service.book(proposal, _identity())
    assert "confirmed" not in reply.text.lower()
    assert reply.booking is None


@pytest.mark.asyncio
async def test_duplicate_booking_does_not_duplicate_outbox(spine_session_factory) -> None:
    service = _service(spine_session_factory)
    identity = _identity()
    resource = uuid4()
    proposal = Proposal("booking.create", {"resource_id": resource, "window": _window()}, "book", 0.9, "t1")

    first = await service.book(proposal, identity)
    second = await service.book(proposal, identity)  # replay → service-level idempotency

    assert first.booking is not None and second.booking is not None
    assert first.booking.id == second.booking.id
    assert await _count(spine_session_factory, BookingRow) == 1
    assert await _count(spine_session_factory, OutboxEventRow) == 1
    assert await _count(spine_session_factory, ActionExecutionRow) == 1
