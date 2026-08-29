"""Phase 9 integration: the front-office conversation engine writes through the frozen spine.

Proves the strangler-fig completion (``docs/spine/HANDOFF.md`` "Next task"): a ``booking.request``
through the front-office executor reaches ``spine.BookingService`` and lands in ``spine_bookings``
with the zero-fabrication confirmation gate, slot-conflict safety, and single-winner concurrency.

Self-contained fixtures (own Postgres container) so this test does not depend on the receptionist
app's alembic-migrated database; RLS isolation is covered separately by each package's own tests.
"""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from testcontainers.postgres import PostgresContainer

from frontoffice.composition import build_conversation_service, build_tool_executor
from frontoffice.domain.session import ConversationState
from frontoffice.domain.tool import ToolRequest, ToolStatus
from frontoffice.infra.models import FrontOfficeBase
from spine.composition import build_booking_service
from spine.infra.models import (
    ActionExecutionRow,
    BookingRow,
    OutboxEventRow,
    SpineBase,
)

_TRUNCATE = (
    "TRUNCATE TABLE spine_bookings, spine_outbox_events, spine_action_executions, "
    "spine_execution_claims, spine_aggregate_versions, fo_conversations, fo_conversation_events, "
    "fo_knowledge, fo_callers"
)


@pytest.fixture(scope="module")
def pg() -> PostgresContainer:
    with PostgresContainer("postgres:16-alpine") as postgres:
        yield postgres


@pytest_asyncio.fixture(scope="module")
async def session_factory(pg: PostgresContainer) -> async_sessionmaker[AsyncSession]:
    url = pg.get_connection_url().replace("postgresql+psycopg2", "postgresql+asyncpg")
    engine = create_async_engine(url, pool_size=20, max_overflow=20)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS btree_gist"))
        await conn.run_sync(SpineBase.metadata.create_all)
        await conn.run_sync(FrontOfficeBase.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest_asyncio.fixture
async def clean(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        await session.execute(text(_TRUNCATE))
        await session.commit()


async def _count(session_factory, model) -> int:
    async with session_factory() as session:
        return (await session.execute(select(func.count()).select_from(model))).scalar_one()


async def _book(service, tenant, resource_hex: str) -> object:
    session = await service.start(tenant, uuid4(), "voice")
    return await service.handle_turn(
        tenant, session.id,
        f"I want to book an appointment with doctor {resource_hex} on 2026-09-01 at 10:00",
    )


@pytest.mark.asyncio
async def test_booking_flow_confirms_from_spine(session_factory, clean) -> None:
    booking_service = build_booking_service(session_factory)
    service = build_conversation_service(session_factory, booking_service)
    tenant = uuid4()
    resource_hex = uuid4().hex

    outcome = await _book(service, tenant, resource_hex)

    assert outcome.state is ConversationState.CONFIRMING_RESULT
    assert "confirmed" in outcome.reply_text.lower()
    assert "DM-" in outcome.reply_text  # server-derived confirmation code
    assert await _count(session_factory, BookingRow) == 1
    assert await _count(session_factory, OutboxEventRow) == 1
    assert await _count(session_factory, ActionExecutionRow) == 1


@pytest.mark.asyncio
async def test_slot_conflict_is_safe_no_fabrication(session_factory, clean) -> None:
    booking_service = build_booking_service(session_factory)
    service = build_conversation_service(session_factory, booking_service)
    resource_hex = uuid4().hex

    await _book(service, uuid4(), resource_hex)  # first caller occupies the slot

    outcome = await _book(service, uuid4(), resource_hex)  # second caller, same slot

    assert outcome.state is not ConversationState.CONFIRMING_RESULT
    assert "confirmed" not in outcome.reply_text.lower()
    assert await _count(session_factory, BookingRow) == 1


@pytest.mark.asyncio
async def test_concurrent_single_winner(session_factory, clean) -> None:
    executor = build_tool_executor(session_factory, build_booking_service(session_factory))
    resource_hex = uuid4().hex
    args = {
        "resource_id": resource_hex,
        "window_start": "2026-09-01T10:00:00",
        "window_end": "2026-09-01T10:30:00",
    }

    results = await asyncio.gather(*[
        executor.execute(
            ToolRequest("booking.request", args, uuid4(), str(i)),
            permissions=frozenset({"booking.write"}),
        )
        for i in range(100)
    ], return_exceptions=True)

    succeeded = [r for r in results if getattr(r, "status", None) is ToolStatus.SUCCEEDED]
    failed = [r for r in results if getattr(r, "status", None) is ToolStatus.FAILED]
    unexpected = [r for r in results if getattr(r, "status", None) not in (ToolStatus.SUCCEEDED, ToolStatus.FAILED)]

    assert unexpected == [], f"unexpected results: {unexpected[:3]}"
    assert len(succeeded) == 1, f"expected exactly 1 winner, got {len(succeeded)}"
    assert len(failed) == 99, f"expected 99 conflicts, got {len(failed)}"
    assert await _count(session_factory, BookingRow) == 1
