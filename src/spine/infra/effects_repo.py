"""Effect state + attempt persistence.

``spine_effect_state`` is the mutable latest-state projection (the dispatcher/reconciler's
work item, fenced per claim). ``spine_effect_attempts`` is append-only history — observations
are never overwritten, so the timeline (UNKNOWN → reconciled → SUCCEEDED) stays auditable.

These are internal-worker tables: the dispatcher/reconciler/reaper run as the owner role
(bypassing RLS, like the existing receptionist workers); RLS still protects the tables from
the tenant-scoped application role.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spine.domain.effects import EffectId, EffectIntent
from spine.infra.models import EffectAttemptRow, EffectStateRow

PENDING = "PENDING"
DISPATCHED = "DISPATCHED"
DONE = "DONE"
FAILED = "FAILED"
REQUIRES_RECONCILIATION = "REQUIRES_RECONCILIATION"
ESCALATED = "ESCALATED"
PENDING_EXTERNAL = "PENDING_EXTERNAL"


class EffectStateRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def ensure(self, intent: EffectIntent) -> None:
        """Materialize an effect's state idempotently (no-op if it already exists)."""
        async with self._factory() as session:
            await session.execute(
                pg_insert(EffectStateRow)
                .values(
                    effect_key=intent.effect_id.key,
                    tenant_id=intent.tenant_id,
                    event_id=intent.event_id,
                    effect_type=intent.effect_type,
                    provider=intent.provider,
                    provider_idempotency_key=intent.provider_idempotency_key,
                    account_id=intent.account_id,
                    desired_outcome=intent.desired_outcome,
                    payload=intent.payload,
                )
                .on_conflict_do_nothing(index_elements=["effect_key"])
            )
            await session.commit()

    async def claim(self, effect_key: str, worker: str, now: datetime, lease_seconds: int = 30) -> EffectStateRow | None:
        """Atomically claim a PENDING effect (fencing). Returns the claimed state, or None."""
        token = uuid.uuid4().hex
        lease_until = now + timedelta(seconds=lease_seconds)
        async with self._factory() as session:
            result = await session.execute(
                update(EffectStateRow)
                .where(
                    EffectStateRow.effect_key == effect_key,
                    EffectStateRow.status == PENDING,
                    (EffectStateRow.next_retry_at.is_(None)) | (EffectStateRow.next_retry_at <= now),
                )
                .values(
                    status=DISPATCHED, worker=worker, fencing_token=token,
                    attempts=EffectStateRow.attempts + 1, next_retry_at=lease_until,
                )
                .returning(EffectStateRow)
            )
            row = result.scalars().first()
            await session.commit()
            return row

    async def settle(self, effect_key: str, fencing_token: str, *, status: str, error: str | None = None) -> bool:
        """Settle a claimed effect — only if the fencing token still matches (stale worker no-op)."""
        async with self._factory() as session:
            result = await session.execute(
                update(EffectStateRow)
                .where(
                    EffectStateRow.effect_key == effect_key,
                    EffectStateRow.fencing_token == fencing_token,
                    EffectStateRow.status == DISPATCHED,
                )
                .values(status=status, worker=None, fencing_token=None, next_retry_at=None, last_error=error)
                .returning(EffectStateRow.effect_key)
            )
            await session.commit()
            return result.first() is not None

    async def schedule_retry(self, effect_key: str, fencing_token: str, now: datetime, backoff_seconds: int) -> bool:
        """Return a retryable failure to PENDING (retry after backoff), fenced."""
        async with self._factory() as session:
            result = await session.execute(
                update(EffectStateRow)
                .where(
                    EffectStateRow.effect_key == effect_key,
                    EffectStateRow.fencing_token == fencing_token,
                    EffectStateRow.status == DISPATCHED,
                )
                .values(status=PENDING, worker=None, fencing_token=None, next_retry_at=now + timedelta(seconds=backoff_seconds))
                .returning(EffectStateRow.effect_key)
            )
            await session.commit()
            return result.first() is not None

    async def poll_dispatchable(self, now: datetime, limit: int = 100) -> list[EffectStateRow]:
        async with self._factory() as session:
            result = await session.execute(
                select(EffectStateRow)
                .where(
                    EffectStateRow.status == PENDING,
                    (EffectStateRow.next_retry_at.is_(None)) | (EffectStateRow.next_retry_at <= now),
                )
                .limit(limit)
            )
            return list(result.scalars().all())

    async def reap_stale(self, now: datetime) -> int:
        """Reap a DISPATCHED effect whose lease expired.

        Lease expiry means only that the worker stopped — NOT that the external effect did
        not happen. The worker may have crashed after the provider applied the effect but
        before settling. A blind retry here could duplicate a non-idempotent effect, so the
        reaper marks the effect UNKNOWN (→ REQUIRES_RECONCILIATION) and never PENDING. Only
        the *worker itself* may request a retry, and only for a ``RetryableEffectError``
        (which means "definitely did not land").
        """
        async with self._factory() as session:
            result = await session.execute(
                update(EffectStateRow)
                .where(EffectStateRow.status == DISPATCHED, EffectStateRow.next_retry_at <= now)
                .values(status=REQUIRES_RECONCILIATION, worker=None, fencing_token=None, next_retry_at=None)
                .returning(EffectStateRow.effect_key)
            )
            await session.commit()
            return len(result.all())

    async def poll_reconciliation(self, now: datetime, limit: int = 100) -> list[EffectStateRow]:
        async with self._factory() as session:
            result = await session.execute(
                select(EffectStateRow)
                .where(
                    EffectStateRow.status.in_([REQUIRES_RECONCILIATION, PENDING_EXTERNAL]),
                    (EffectStateRow.next_retry_at.is_(None)) | (EffectStateRow.next_retry_at <= now),
                    EffectStateRow.reconciliation_attempts < EffectStateRow.max_reconciliation_attempts,
                )
                .limit(limit)
            )
            return list(result.scalars().all())

    async def poll_exhausted(self, limit: int = 100) -> list[EffectStateRow]:
        """Effects whose reconciliation attempts are exhausted → escalate to human review."""
        async with self._factory() as session:
            result = await session.execute(
                select(EffectStateRow)
                .where(
                    EffectStateRow.status.in_([REQUIRES_RECONCILIATION, PENDING_EXTERNAL]),
                    EffectStateRow.reconciliation_attempts >= EffectStateRow.max_reconciliation_attempts,
                )
                .limit(limit)
            )
            return list(result.scalars().all())

    async def claim_reconciliation(self, effect_key: str, now: datetime, backoff_seconds: int) -> bool:
        """Bounded reconciliation claim: increments the counter, returns True if under the cap."""
        async with self._factory() as session:
            result = await session.execute(
                update(EffectStateRow)
                .where(
                    EffectStateRow.effect_key == effect_key,
                    EffectStateRow.status.in_([REQUIRES_RECONCILIATION, PENDING_EXTERNAL]),
                    EffectStateRow.reconciliation_attempts < EffectStateRow.max_reconciliation_attempts,
                )
                .values(
                    reconciliation_attempts=EffectStateRow.reconciliation_attempts + 1,
                    next_retry_at=now + timedelta(seconds=backoff_seconds),
                )
                .returning(EffectStateRow.effect_key)
            )
            await session.commit()
            return result.first() is not None

    async def settle_reconciliation(self, effect_key: str, *, status: str, error: str | None = None) -> None:
        """Settle a reconciling effect. Terminal statuses clear the backoff; a "waiting" status
        preserves it (so delivery polling does not hot-loop)."""
        async with self._factory() as session:
            if status in (DONE, FAILED):
                await session.execute(
                    update(EffectStateRow)
                    .where(EffectStateRow.effect_key == effect_key,
                           EffectStateRow.status.in_([REQUIRES_RECONCILIATION, PENDING_EXTERNAL]))
                    .values(status=status, next_retry_at=None, last_error=error)
                )
            else:
                await session.execute(
                    update(EffectStateRow)
                    .where(EffectStateRow.effect_key == effect_key,
                           EffectStateRow.status.in_([REQUIRES_RECONCILIATION, PENDING_EXTERNAL]))
                    .values(status=status, last_error=error)
                )
            await session.commit()

    async def escalate(self, effect_key: str, now: datetime) -> None:
        async with self._factory() as session:
            await session.execute(
                update(EffectStateRow)
                .where(EffectStateRow.effect_key == effect_key)
                .values(status=ESCALATED, escalated_at=now)
            )
            await session.commit()


class EffectAttemptRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def latest_reference(self, effect_key: str) -> str | None:
        """The provider reference (e.g. MessageId) from the latest attempt, if any."""
        async with self._factory() as session:
            row = (await session.execute(
                select(EffectAttemptRow.provider_reference)
                .where(EffectAttemptRow.effect_key == effect_key, EffectAttemptRow.provider_reference.is_not(None))
                .order_by(EffectAttemptRow.created_at.desc())
                .limit(1)
            )).first()
            return row[0] if row is not None else None

    async def append(
        self,
        *,
        tenant_id: uuid.UUID,
        effect_key: str,
        attempt_number: int,
        observed_status: str,
        provider_reference: str | None = None,
        detail: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        """Append an immutable observation (never mutate history)."""
        async with self._factory() as session:
            session.add(EffectAttemptRow(
                tenant_id=tenant_id,
                effect_key=effect_key,
                attempt_number=attempt_number,
                observed_status=observed_status,
                provider_reference=provider_reference,
                detail=detail or {},
                error=error,
            ))
            await session.commit()


def reconstruct_intent(state: EffectStateRow, now: datetime) -> EffectIntent:
    """Rebuild the ``EffectIntent`` from a persisted ``EffectStateRow`` (deterministic)."""
    payload = state.payload or {}
    fingerprint = hashlib.sha256(repr(sorted(payload.items())).encode()).hexdigest()
    return EffectIntent(
        effect_id=EffectId(state.event_id, state.effect_type),
        event_id=state.event_id,
        effect_type=state.effect_type,
        provider=state.provider,
        desired_outcome=state.desired_outcome,
        payload=payload,
        payload_fingerprint=fingerprint,
        provider_idempotency_key=state.provider_idempotency_key,
        tenant_id=state.tenant_id,
        created_at=state.created_at or now,
        account_id=state.account_id,
    )
