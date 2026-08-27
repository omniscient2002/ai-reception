"""End-to-end: text → ConversationAgent → typed Proposal → spine → confirmed booking.

The "AI" is a fake LLM emitting a booking.create tool call; everything else (normalization,
decision, execution, DB constraints, confirmation gate) is the real spine.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from spine.application.booking import BookingService
from spine.capabilities.registry import REGISTRY, CapabilityResolver
from spine.domain.booking import Booking
from spine.domain.time import TimeWindow
from spine.infra.models import BookingRow
from spine.infra.repositories import SqlBookingRepository
from spine.infra.snapshot import SqlSnapshotProvider
from spine.intelligence.agent import ConversationAgent
from spine.intelligence.normalize import normalize_booking_create
from spine.ports.llm import LLMToolCall, LLMTurnResult
from spine.runtime.decision.authorization import AuthorizationService
from spine.runtime.decision.context import AuthenticatedIdentity, TrustLevel
from spine.runtime.decision.engine import DecisionEngine
from spine.runtime.decision.preconditions import slot_free
from spine.runtime.execution.claim import InMemoryClaimStore
from spine.runtime.execution.engine import ExecutionEngine


class BookingLLM:
    def __init__(self, resource_id, window: TimeWindow) -> None:
        self._resource_id = resource_id
        self._window = window

    async def complete_turn(self, request):
        args = json.dumps({
            "resource_id": str(self._resource_id),
            "window": {"start": self._window.start.isoformat(), "end": self._window.end.isoformat()},
        })
        return LLMTurnResult(tool_calls=(LLMToolCall(name="booking.create", arguments=args),))


def _service(spine_session_factory) -> BookingService:
    repository = SqlBookingRepository(spine_session_factory)
    decision_engine = DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})
    execution_engine = ExecutionEngine(repository, InMemoryClaimStore())
    authz = AuthorizationService(
        lambda i: frozenset({"booking.write"}) if i.actor_kind == "ai_employee" else frozenset(),
        lambda _: TrustLevel.IDENTIFIED,
    )
    return BookingService(decision_engine, execution_engine, authz,
                          SqlSnapshotProvider(spine_session_factory), CapabilityResolver(REGISTRY), repository)


@pytest.mark.asyncio
async def test_text_to_booking_end_to_end(spine_session_factory) -> None:
    service = _service(spine_session_factory)
    identity = AuthenticatedIdentity(tenant_id=uuid4(), actor_id=uuid4(), actor_kind="ai_employee")

    resource = uuid4()
    window = TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))
    agent = ConversationAgent(BookingLLM(resource, window), manifest=[], system_policy="You are a receptionist.",
                              normalizers={"booking.create": normalize_booking_create})

    turn = await agent.turn("Please book me for tomorrow at 10 am")
    assert turn.proposal is not None

    reply = await service.book(turn.proposal, identity)

    assert "confirmed" in reply.text.lower()
    assert reply.booking is not None
    async with spine_session_factory() as s:
        count = (await s.execute(select(func.count()).select_from(BookingRow))).scalar_one()
    assert count == 1


@pytest.mark.asyncio
async def test_text_to_booking_conflict_is_safe(spine_session_factory) -> None:
    service = _service(spine_session_factory)
    identity = AuthenticatedIdentity(tenant_id=uuid4(), actor_id=uuid4(), actor_kind="ai_employee")

    resource = uuid4()
    window = TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))
    # occupy the slot first
    await SqlBookingRepository(spine_session_factory).insert(
        Booking(tenant_id=uuid4(), resource_id=resource, window=window).confirm("DM-OTHER"),
        idempotency_key="other",
    )

    agent = ConversationAgent(BookingLLM(resource, window), manifest=[], system_policy="You are a receptionist.",
                              normalizers={"booking.create": normalize_booking_create})
    turn = await agent.turn("Book me tomorrow at 10 am")
    reply = await service.book(turn.proposal, identity)

    assert "confirmed" not in reply.text.lower()
    assert reply.booking is None
