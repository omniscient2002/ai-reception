"""DB/integration tests: session persistence, RLS isolation, knowledge scoping, callers."""

from __future__ import annotations

from dataclasses import replace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from frontoffice.domain.caller import CallerResolution
from frontoffice.domain.knowledge import KnowledgeKind
from frontoffice.domain.memory import FactSource
from frontoffice.domain.session import ConversationSession, ConversationState
from frontoffice.infra.models import CallerRow, ConversationRow, KnowledgeRow
from frontoffice.infra.repositories import SqlCallerRepository, SqlConversationRepository, SqlKnowledgeRepository
from frontoffice.infra.rls import bind_tenant


def _session(tenant_id) -> ConversationSession:
    return ConversationSession(
        id=uuid4(), tenant_id=tenant_id, business_id=uuid4(), channel="voice",
        state=ConversationState.GREETING, agent_version="1.0",
    )


@pytest.mark.asyncio
async def test_session_persists_and_round_trips_with_memory(fo_session_factory) -> None:
    repo = SqlConversationRepository(fo_session_factory)
    tenant = uuid4()
    base = _session(tenant)
    session = replace(base, memory=base.memory.remember("name", "Alice", FactSource.USER_PROVIDED))

    await repo.save(session)
    loaded = await repo.load(session.id)
    assert loaded is not None
    assert loaded.tenant_id == tenant
    assert loaded.state is ConversationState.GREETING
    assert loaded.memory.get("name") is not None
    assert loaded.memory.get("name").value == "Alice"


@pytest.mark.asyncio
async def test_rls_scopes_conversations_to_tenant(fo_session_factory, fo_rls_session_factory) -> None:
    a, b = uuid4(), uuid4()
    async with fo_session_factory() as s:
        s.add(ConversationRow(id=uuid4(), tenant_id=a, channel="voice", state="GREETING", agent_version="1"))
        s.add(ConversationRow(id=uuid4(), tenant_id=b, channel="voice", state="GREETING", agent_version="1"))
        await s.commit()

    async with fo_rls_session_factory() as s:
        bind_tenant(s, a)
        rows = (await s.execute(select(ConversationRow))).scalars().all()
        assert {r.tenant_id for r in rows} == {a}


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_insert(fo_rls_session_factory) -> None:
    a, b = uuid4(), uuid4()
    with pytest.raises(DBAPIError):
        async with fo_rls_session_factory() as s:
            bind_tenant(s, a)
            s.add(ConversationRow(id=uuid4(), tenant_id=b, channel="voice", state="GREETING", agent_version="1"))
            await s.flush()


@pytest.mark.asyncio
async def test_knowledge_is_tenant_scoped(fo_session_factory) -> None:
    repo = SqlKnowledgeRepository(fo_session_factory)
    a, b = uuid4(), uuid4()
    async with fo_session_factory() as s:
        s.add(KnowledgeRow(tenant_id=a, kind="hours", key="weekday", value="A: 9-5"))
        s.add(KnowledgeRow(tenant_id=b, kind="hours", key="weekday", value="B: 10-6"))
        await s.commit()

    items_a = await repo.query(a, KnowledgeKind.HOURS)
    items_b = await repo.query(b, KnowledgeKind.HOURS)
    assert [i.value for i in items_a] == ["A: 9-5"]
    assert [i.value for i in items_b] == ["B: 10-6"]


@pytest.mark.asyncio
async def test_caller_resolution_known_unknown_multiple_ambiguous(fo_session_factory) -> None:
    repo = SqlCallerRepository(fo_session_factory)
    tenant = uuid4()
    async with fo_session_factory() as s:
        s.add(CallerRow(tenant_id=tenant, phone="+911111111111", name="Alice"))
        s.add(CallerRow(tenant_id=tenant, phone="+912222222222", name="Bob1"))
        s.add(CallerRow(tenant_id=tenant, phone="+912222222222", name="Bob2"))
        await s.commit()

    known = await repo.resolve(tenant, "phone", "+911111111111")
    assert known.resolution is CallerResolution.KNOWN and known.single is not None

    unknown = await repo.resolve(tenant, "phone", "+919999999999")
    assert unknown.resolution is CallerResolution.UNKNOWN

    multiple = await repo.resolve(tenant, "phone", "+912222222222")
    assert multiple.resolution is CallerResolution.MULTIPLE and len(multiple.callers) == 2

    ambiguous = await repo.resolve(tenant, "name", "Alice")
    assert ambiguous.resolution is CallerResolution.AMBIGUOUS


@pytest.mark.asyncio
async def test_caller_resolution_is_tenant_scoped(fo_session_factory) -> None:
    repo = SqlCallerRepository(fo_session_factory)
    a, b = uuid4(), uuid4()
    async with fo_session_factory() as s:
        s.add(CallerRow(tenant_id=b, phone="+911111111111", name="OtherTenant"))
        await s.commit()
    result = await repo.resolve(a, "phone", "+911111111111")
    assert result.resolution is CallerResolution.UNKNOWN  # B's caller never leaks into A


@pytest.mark.asyncio
async def test_rls_covers_knowledge_and_callers(fo_session_factory, fo_rls_session_factory) -> None:
    a, b = uuid4(), uuid4()
    async with fo_session_factory() as s:
        s.add(KnowledgeRow(tenant_id=b, kind="faq", key="k", value="secret"))
        s.add(CallerRow(tenant_id=b, phone="+911111111111"))
        await s.commit()
    async with fo_rls_session_factory() as s:
        bind_tenant(s, a)
        assert (await s.execute(select(KnowledgeRow))).scalars().all() == []
        assert (await s.execute(select(CallerRow))).scalars().all() == []


@pytest.mark.asyncio
async def test_save_optimistic_cas_fences_concurrent_turns(fo_session_factory) -> None:
    """Optimistic-concurrency: a stale writer (version N) is rejected once version moved on."""
    repo = SqlConversationRepository(fo_session_factory)
    base = _session(uuid4())  # version 0
    await repo.save(base)

    turn_a = replace(base, state=ConversationState.UNDERSTANDING_INTENT, version=1)
    assert await repo.save_optimistic(turn_a, expected_version=0) is True

    # A second turn that read the same version 0 is now stale.
    turn_b = replace(base, state=ConversationState.COLLECTING_INFORMATION, version=2)
    assert await repo.save_optimistic(turn_b, expected_version=0) is False

    # A fresh read (version 1) applies cleanly.
    assert await repo.save_optimistic(turn_b, expected_version=1) is True
    loaded = await repo.load(base.id)
    assert loaded is not None and loaded.version == 2
