"""SQLAlchemy models for the front-office conversation engine (persistence only)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, MetaData, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class FrontOfficeBase(DeclarativeBase):
    metadata = MetaData()


class ConversationRow(FrontOfficeBase):
    """One durable conversation session (mutable latest state; events are append-only)."""

    __tablename__ = "fo_conversations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    business_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    channel: Mapped[str] = mapped_column(String(32))
    state: Mapped[str] = mapped_column(String(32))
    agent_version: Mapped[str] = mapped_column(String(32))
    version: Mapped[int] = mapped_column(server_default=text("0"))
    caller_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    termination_reason: Mapped[str | None] = mapped_column(String(64))
    memory: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), onupdate=text("now()"))

    __table_args__ = (Index("ix_fo_conversations_tenant", "tenant_id"),)


class ConversationEventRow(FrontOfficeBase):
    """Append-only observability record (reconstruct caller → intent → action → result)."""

    __tablename__ = "fo_conversation_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))

    __table_args__ = (Index("ix_fo_events_session", "tenant_id", "session_id"),)


class KnowledgeRow(FrontOfficeBase):
    """Tenant-scoped business knowledge (authoritative, curated)."""

    __tablename__ = "fo_knowledge"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(32))
    key: Mapped[str] = mapped_column(String(128))
    value: Mapped[str] = mapped_column(String(2048))

    __table_args__ = (Index("uq_fo_knowledge_tenant_kind_key", "tenant_id", "kind", "key", unique=True),)


class CallerRow(FrontOfficeBase):
    """A known caller, keyed by a verified identifier (phone). NOT unique on phone: a shared
    number (family/office) may map to several callers, so resolution can be MULTIPLE."""

    __tablename__ = "fo_callers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    phone: Mapped[str] = mapped_column(String(32))
    name: Mapped[str | None] = mapped_column(String(128))

    __table_args__ = (Index("ix_fo_callers_tenant_phone", "tenant_id", "phone"),)


class BusinessConfigRow(FrontOfficeBase):
    """One business configuration per tenant with draft/publish + versioning.

    ``status`` is DRAFT or PUBLISHED; ``version`` is the optimistic-concurrency token so a
    concurrent/stale edit cannot silently overwrite a newer config. RLS-scoped. (Multi-location
    is deferred; the primary/location config is the single row per tenant.)
    """

    __tablename__ = "fo_business_configs"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    version: Mapped[int] = mapped_column(server_default=text("0"))
    status: Mapped[str] = mapped_column(String(16), server_default="DRAFT")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), onupdate=text("now()"))
