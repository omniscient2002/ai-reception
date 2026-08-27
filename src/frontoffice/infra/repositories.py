"""SQLAlchemy implementations of the front-office repository ports."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from frontoffice.domain.caller import Caller, CallerResolution, CallerResolutionResult
from frontoffice.domain.knowledge import KnowledgeItem, KnowledgeKind
from frontoffice.domain.memory import ConversationMemory, Fact, FactSource
from frontoffice.domain.session import ConversationSession, ConversationState
from frontoffice.domain.turn import ConversationEvent
from frontoffice.infra.models import CallerRow, ConversationEventRow, ConversationRow, KnowledgeRow

# Weak identifier kinds that must never resolve to a single caller on their own.
_WEAK_IDENTIFIERS = frozenset({"name", "email"})


class SqlConversationRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def load(self, session_id: UUID) -> ConversationSession | None:
        async with self._factory() as session:
            row = await session.get(ConversationRow, session_id)
            if row is None:
                return None
            return _to_session(row)

    async def save(self, conversation: ConversationSession) -> None:
        async with self._factory() as session:
            row = await session.get(ConversationRow, conversation.id)
            if row is None:
                session.add(_to_row(conversation))
            else:
                row.tenant_id = conversation.tenant_id
                row.business_id = conversation.business_id
                row.channel = conversation.channel
                row.state = conversation.state.value
                row.agent_version = conversation.agent_version
                row.version = conversation.version
                row.caller_id = conversation.caller.caller_id if conversation.caller else None
                row.termination_reason = conversation.termination_reason
                row.memory = _serialize_memory(conversation.memory)
            await session.commit()

    async def save_optimistic(self, conversation: ConversationSession, expected_version: int) -> bool:
        """Optimistic-concurrency save: apply only if the stored version is still ``expected_version``.

        Returns False when a concurrent turn already bumped the version (caller must retry/
        reject). This fences conversation state without replacing the spine's effect idempotency.
        """
        async with self._factory() as session:
            result = await session.execute(
                update(ConversationRow)
                .where(
                    ConversationRow.id == conversation.id,
                    ConversationRow.version == expected_version,
                )
                .values(
                    state=conversation.state.value,
                    memory=_serialize_memory(conversation.memory),
                    version=conversation.version,
                    caller_id=conversation.caller.caller_id if conversation.caller else None,
                    termination_reason=conversation.termination_reason,
                )
                .returning(ConversationRow.id)
            )
            await session.commit()
            return result.first() is not None

    async def append_event(self, event: ConversationEvent) -> None:
        async with self._factory() as session:
            session.add(ConversationEventRow(
                tenant_id=event.tenant_id,
                session_id=event.session_id,
                kind=event.kind,
                payload=event.payload,
            ))
            await session.commit()

    async def list_events(self, session_id: UUID) -> list[ConversationEvent]:
        async with self._factory() as session:
            rows = (await session.execute(
                select(ConversationEventRow).where(ConversationEventRow.session_id == session_id)
            )).scalars().all()
            return [
                ConversationEvent(id=r.id, tenant_id=r.tenant_id, session_id=r.session_id,
                                  kind=r.kind, payload=r.payload, created_at=r.created_at)
                for r in rows
            ]


class SqlKnowledgeRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def query(self, tenant_id: UUID, kind: KnowledgeKind, key: str | None = None) -> list[KnowledgeItem]:
        async with self._factory() as session:
            stmt = select(KnowledgeRow).where(
                KnowledgeRow.tenant_id == tenant_id,
                KnowledgeRow.kind == kind.value,
            )
            if key is not None:
                stmt = stmt.where(KnowledgeRow.key == key)
            rows = (await session.execute(stmt)).scalars().all()
            return [
                KnowledgeItem(tenant_id=r.tenant_id, kind=KnowledgeKind(r.kind), key=r.key, value=r.value)
                for r in rows
            ]


class SqlCallerRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def resolve(self, tenant_id: UUID, identifier_kind: str, identifier: str) -> CallerResolutionResult:
        if identifier_kind in _WEAK_IDENTIFIERS:
            return CallerResolutionResult(CallerResolution.AMBIGUOUS)
        async with self._factory() as session:
            rows = (await session.execute(
                select(CallerRow).where(CallerRow.tenant_id == tenant_id, CallerRow.phone == identifier)
            )).scalars().all()
        callers = tuple(
            Caller(caller_id=r.id, tenant_id=r.tenant_id, identifiers=frozenset({identifier})) for r in rows
        )
        if not callers:
            return CallerResolutionResult(CallerResolution.UNKNOWN)
        if len(callers) == 1:
            return CallerResolutionResult(CallerResolution.KNOWN, callers)
        return CallerResolutionResult(CallerResolution.MULTIPLE, callers)


def _to_session(row: ConversationRow) -> ConversationSession:
    return ConversationSession(
        id=row.id,
        tenant_id=row.tenant_id,
        business_id=row.business_id,
        channel=row.channel,
        state=ConversationState(row.state),
        agent_version=row.agent_version,
        version=row.version,
        caller=Caller(caller_id=row.caller_id, tenant_id=row.tenant_id) if row.caller_id else None,
        memory=_deserialize_memory(row.memory or {}),
        termination_reason=row.termination_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _to_row(conversation: ConversationSession) -> ConversationRow:
    return ConversationRow(
        id=conversation.id,
        tenant_id=conversation.tenant_id,
        business_id=conversation.business_id,
        channel=conversation.channel,
        state=conversation.state.value,
        agent_version=conversation.agent_version,
        version=conversation.version,
        caller_id=conversation.caller.caller_id if conversation.caller else None,
        termination_reason=conversation.termination_reason,
        memory=_serialize_memory(conversation.memory),
    )


def _serialize_memory(memory: ConversationMemory) -> dict[str, Any]:
    return {key: {"value": fact.value, "source": fact.source.value} for key, fact in memory.facts.items()}


def _deserialize_memory(raw: dict[str, Any]) -> ConversationMemory:
    facts = {
        key: Fact(key=key, value=entry["value"], source=FactSource(entry["source"]))
        for key, entry in raw.items()
    }
    return ConversationMemory(facts=facts)


def new_session_id() -> uuid.UUID:
    return uuid.uuid4()


def utcnow() -> datetime:
    return datetime.now(UTC)
