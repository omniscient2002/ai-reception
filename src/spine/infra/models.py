"""SQLAlchemy models for the spine (persistence only — no domain logic)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, LargeBinary, MetaData, String, text
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, UUID, ExcludeConstraint
from sqlalchemy.dialects.postgresql.ranges import Range
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class SpineBase(DeclarativeBase):
    metadata = MetaData()


class BookingRow(SpineBase):
    """A booking occupies a time window on exactly one resource.

    Two constraints carry the correctness guarantee at the database layer:

    - ``spine_no_double_booking`` — a partial GiST exclusion constraint: two bookings
      for the *same* resource with overlapping windows are rejected, but only for
      ``HELD``/``CONFIRMED`` bookings, so cancelling a booking frees its slot.
    - ``uq_spine_bookings_idempotency`` — ``(tenant_id, idempotency_key)`` is unique,
      so a duplicate request resolves to an existing booking instead of double-creating.
    """

    __tablename__ = "spine_bookings"
    __table_args__ = (
        ExcludeConstraint(
            ("resource_id", "="),
            ("window", "&&"),
            name="spine_no_double_booking",
            using="gist",
            where=text("status IN ('HELD', 'CONFIRMED')"),
        ),
        Index("uq_spine_bookings_idempotency", "tenant_id", "idempotency_key", unique=True),
        Index("ix_spine_bookings_tenant_resource", "tenant_id", "resource_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    resource_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    window: Mapped[Range[datetime]] = mapped_column(TSTZRANGE)
    status: Mapped[str] = mapped_column(String(32), server_default="HELD")
    version: Mapped[int] = mapped_column(server_default=text("0"))
    idempotency_key: Mapped[str] = mapped_column(String(255))
    confirmation_code: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class OutboxEventRow(SpineBase):
    """Transactional outbox: an event committed atomically with its state change."""

    __tablename__ = "spine_outbox_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    aggregate_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    event_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    status: Mapped[str] = mapped_column(String(16), server_default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class IntegrationConfigRow(SpineBase):
    """Tenant-owned integration config: the trusted provider → account binding.

    One integration per (tenant, provider). The ``account_id`` here is the authority for an
    effect's ``ProviderAccountRef`` — materialization resolves it server-side and never reads
    an account id from an event payload. RLS-scoped (see ``infra/rls.py``); credentials are
    NOT stored here (they live behind the ``CredentialResolver``).
    """

    __tablename__ = "spine_integration_configs"
    __table_args__ = (
        Index("uq_spine_integration_tenant_provider", "tenant_id", "provider", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    provider: Mapped[str] = mapped_column(String(64))
    account_id: Mapped[str] = mapped_column(String(128))
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class ActionExecutionRow(SpineBase):
    """Append-only audit record for every executed action."""

    __tablename__ = "spine_action_executions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    booking_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    capability: Mapped[str] = mapped_column(String(64))
    capability_version: Mapped[int] = mapped_column(server_default=text("0"))
    disposition: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(32))
    reasons: Mapped[list[str]] = mapped_column(JSONB, server_default="[]")
    decision_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decision_fingerprint: Mapped[str] = mapped_column(String(64), server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class ExecutionClaimRow(SpineBase):
    """Authoritative execution lease (cross-process fencing).

    The database is the authority: a row exists only while a worker holds the lease for a
    decision key; the fencing token identifies the current holder.
    """

    __tablename__ = "spine_execution_claims"

    decision_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    owner: Mapped[str] = mapped_column(String(64))
    fencing_token: Mapped[str] = mapped_column(String(64))
    lease_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AggregateVersionRow(SpineBase):
    """Generic per-aggregate version counter for optimistic-concurrency staleness checks.

    ``aggregate_key`` is any string (e.g. ``resource:<id>``); ``version`` is bumped atomically
    with the state change it guards, so a stale ``StateSnapshot`` (older version) is detectable
    at execution time.
    """

    __tablename__ = "spine_aggregate_versions"

    aggregate_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    version: Mapped[int] = mapped_column(server_default=text("0"))


class EffectStateRow(SpineBase):
    """Latest-state projection for one logical effect (the dispatcher/reconciler work item).

    This is the *mutable* current state. Historical observations are never overwritten — they
    live in ``spine_effect_attempts`` (append-only). ``effect_key`` is the deterministic
    internal effect identity (``event_id:effect_type``); fencing prevents a stale worker from
    settling another worker's attempt.
    """

    __tablename__ = "spine_effect_state"

    effect_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    event_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    effect_type: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(64))
    provider_idempotency_key: Mapped[str] = mapped_column(String(255))
    account_id: Mapped[str | None] = mapped_column(String(128))
    desired_outcome: Mapped[str] = mapped_column(String(32), server_default="SUCCESS")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    status: Mapped[str] = mapped_column(String(32), server_default="PENDING")
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(server_default=text("5"))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    worker: Mapped[str | None] = mapped_column(String(64))
    fencing_token: Mapped[str | None] = mapped_column(String(64))
    reconciliation_attempts: Mapped[int] = mapped_column(server_default=text("0"))
    max_reconciliation_attempts: Mapped[int] = mapped_column(server_default=text("3"))
    last_error: Mapped[str | None] = mapped_column(String(512))
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), onupdate=text("now()"))


class EffectAttemptRow(SpineBase):
    """Append-only observation timeline for an effect (never mutated)."""

    __tablename__ = "spine_effect_attempts"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    effect_key: Mapped[str] = mapped_column(String(255))
    attempt_number: Mapped[int] = mapped_column(server_default=text("0"))
    observed_status: Mapped[str] = mapped_column(String(32))
    provider_reference: Mapped[str | None] = mapped_column(String(255))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    error: Mapped[str | None] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class WebhookInboxRow(SpineBase):
    """Durable inbound webhook inbox (replayable, deduplicated, tenant-safe).

    A webhook is accepted here only after its origin (tenant + provider account) and identity
    (provider event id) are proven by signature verification. Deduplication is enforced by the
    unique index on ``(provider, account_id, event_id)`` — provider event ids are NOT assumed
    globally unique across accounts. RLS-scoped (see ``infra/rls.py``).
    """

    __tablename__ = "spine_webhook_inbox"
    __table_args__ = (
        Index("uq_webhook_inbox_provider_account_event", "provider", "account_id", "event_id", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    provider: Mapped[str] = mapped_column(String(64))
    account_id: Mapped[str] = mapped_column(String(128))
    event_id: Mapped[str] = mapped_column(String(255))
    event_type: Mapped[str] = mapped_column(String(64))
    raw_body: Mapped[bytes] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(32), server_default="RECEIVED")
    attempts: Mapped[int] = mapped_column(server_default=text("0"))
    worker: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    correlation: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[str | None] = mapped_column(String(512))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"), onupdate=text("now()"))
