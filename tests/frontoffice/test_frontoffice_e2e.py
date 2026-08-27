"""End-to-end + adversarial tests: the full service over real repositories."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select

from frontoffice.application.conversation import ConversationService
from frontoffice.domain.intent import Intent
from frontoffice.domain.session import ConversationState
from frontoffice.domain.tool import ToolResult, ToolStatus
from frontoffice.infra.intent_classifier import classify
from frontoffice.infra.models import ConversationEventRow, KnowledgeRow
from frontoffice.infra.repositories import SqlCallerRepository, SqlConversationRepository, SqlKnowledgeRepository
from frontoffice.infra.tool_executor import StrictToolExecutor
from frontoffice.tools import REGISTRY, booking_request_handler, knowledge_lookup_handler


def _service(fo_session_factory, *, book=None):
    conversations = SqlConversationRepository(fo_session_factory)
    knowledge = SqlKnowledgeRepository(fo_session_factory)
    callers = SqlCallerRepository(fo_session_factory)
    handlers = {"business.lookup": knowledge_lookup_handler(knowledge)}
    if book is not None:
        handlers["booking.request"] = booking_request_handler(book)

    class R:
        def get(self, name):
            return REGISTRY.get(name)

    executor = StrictToolExecutor(R(), handlers)
    return ConversationService(conversations=conversations, knowledge=knowledge, callers=callers,
                               classifier=classify, tools=R(), executor=executor)


async def _seed_knowledge(fo_session_factory, tenant, value="We're open 9 to 5.") -> None:
    async with fo_session_factory() as s:
        s.add(KnowledgeRow(tenant_id=tenant, kind="hours", key="weekday", value=value))
        await s.commit()


@pytest.mark.asyncio
async def test_full_booking_flow_confirms_from_authoritative_result(fo_session_factory) -> None:
    tenant = uuid4()

    async def book(args):
        return ToolResult("booking.request", ToolStatus.SUCCEEDED, payload={"confirmation_code": "DM-9"})

    service = _service(fo_session_factory, book=book)
    session = await service.start(tenant, uuid4(), "voice")

    outcome = await service.handle_turn(tenant, session.id, "I want to book an appointment with doctor-1 on 2026-09-01 at 10:00")
    assert outcome.state is ConversationState.CONFIRMING_RESULT
    assert outcome.tool_result is not None and outcome.tool_result.succeeded
    assert "DM-9" in outcome.reply_text


@pytest.mark.asyncio
async def test_faq_does_not_leak_another_tenants_knowledge(fo_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    await _seed_knowledge(fo_session_factory, tenant_b, value="TENANT-B-SECRET-HOURS")

    service = _service(fo_session_factory)
    session = await service.start(tenant_a, uuid4(), "voice")
    outcome = await service.handle_turn(tenant_a, session.id, "what are your hours?")

    assert "TENANT-B-SECRET-HOURS" not in outcome.reply_text  # no cross-tenant leak
    assert outcome.escalation is not None  # missing knowledge → escalate, never invent


@pytest.mark.asyncio
async def test_resumed_session_does_not_re_execute(fo_session_factory) -> None:
    """A completed booking is not silently re-executed by a later turn."""
    tenant = uuid4()
    calls: list[int] = []

    async def book(args):
        calls.append(1)
        return ToolResult("booking.request", ToolStatus.SUCCEEDED, payload={"confirmation_code": "DM-9"})

    service = _service(fo_session_factory, book=book)
    session = await service.start(tenant, uuid4(), "voice")
    await service.handle_turn(tenant, session.id, "I want to book an appointment with doctor-1 on 2026-09-01 at 10:00")
    assert len(calls) == 1

    await service.handle_turn(tenant, session.id, "book me again please")
    assert len(calls) == 1  # no duplicate booking


@pytest.mark.asyncio
async def test_intent_events_are_recorded(fo_session_factory) -> None:
    tenant = uuid4()
    await _seed_knowledge(fo_session_factory, tenant)
    service = _service(fo_session_factory)
    session = await service.start(tenant, uuid4(), "voice")
    await service.handle_turn(tenant, session.id, "what are your hours?")

    async with fo_session_factory() as s:
        rows = (await s.execute(
            select(ConversationEventRow).where(
                ConversationEventRow.session_id == session.id, ConversationEventRow.kind == "intent"
            )
        )).scalars().all()
    assert len(rows) >= 1
    assert rows[0].payload["intent"] == Intent.FAQ.value
