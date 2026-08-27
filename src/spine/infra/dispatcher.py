"""The effect dispatcher: materialize event → effects, dispatch each with fencing.

- Materialization is idempotent (one durable event → one or more ``EffectState`` rows).
- Dispatch claims a PENDING effect atomically (fencing) before calling the handler, so only
  one worker attempts an effect at a time.
- Settlement is classified: retryable → backoff; non-retryable → FAILED; ambiguous → UNKNOWN
  → REQUIRES_RECONCILIATION. Any unclassified failure fails safe toward UNKNOWN.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spine.domain.effects import (
    AmbiguousEffectError,
    EffectIntent,
    EffectManifest,
    EffectStatus,
    NonRetryableEffectError,
    RetryableEffectError,
)
from spine.infra.effects_repo import (
    DONE,
    FAILED,
    PENDING_EXTERNAL,
    REQUIRES_RECONCILIATION,
    EffectAttemptRepository,
    EffectStateRepository,
    reconstruct_intent,
)
from spine.infra.models import EffectStateRow, OutboxEventRow
from spine.ports.effects import SideEffectHandler


class Dispatcher:
    def __init__(
        self,
        states: EffectStateRepository,
        attempts: EffectAttemptRepository,
        handler: SideEffectHandler,
        manifest: EffectManifest,
        events_factory: async_sessionmaker[AsyncSession],
        worker: str = "worker-1",
        now: Callable[[], datetime] | None = None,
        lease_seconds: int = 30,
        retry_backoff_seconds: int = 1,
    ) -> None:
        self._states = states
        self._attempts = attempts
        self._handler = handler
        self._manifest = manifest
        self._events_factory = events_factory
        self._worker = worker
        self._now = now or (lambda: datetime.now(UTC))
        self._lease_seconds = lease_seconds
        self._retry_backoff = retry_backoff_seconds

    async def materialize(self, limit: int = 100) -> int:
        """Derive effect intents from PENDING outbox events (idempotent)."""
        async with self._events_factory() as session:
            rows = (await session.execute(
                select(OutboxEventRow).where(OutboxEventRow.status == "PENDING").limit(limit)
            )).scalars().all()
        count = 0
        for event in rows:
            for definition in self._manifest.get(event.event_type, ()):
                intent = EffectIntent.derive(
                    event_id=event.id,
                    event_type=event.event_type,
                    tenant_id=event.tenant_id,
                    payload=event.payload,
                    definition=definition,
                    now=self._now(),
                )
                await self._states.ensure(intent)
                count += 1
            await self._mark_materialized(event.id)
        return count

    async def dispatch(self, limit: int = 100) -> int:
        due = await self._states.poll_dispatchable(self._now(), limit)
        dispatched = 0
        for state in due:
            if await self._dispatch_one(state):
                dispatched += 1
        return dispatched

    async def reap(self) -> int:
        """Reap expired DISPATCHED effects → REQUIRES_RECONCILIATION (unknown, never retry)."""
        return await self._states.reap_stale(self._now())

    async def _dispatch_one(self, state: EffectStateRow) -> bool:
        claimed = await self._states.claim(state.effect_key, self._worker, self._now(), self._lease_seconds)
        if claimed is None:
            return False
        token = claimed.fencing_token
        if token is None:
            return False  # cannot happen after a successful claim; fail safe
        intent = reconstruct_intent(claimed, self._now())
        try:
            result = await self._handler.handle(intent)
        except RetryableEffectError as exc:
            await self._attempts.append(tenant_id=claimed.tenant_id, effect_key=claimed.effect_key,
                                        attempt_number=claimed.attempts, observed_status="RETRYABLE", error=str(exc))
            await self._states.schedule_retry(claimed.effect_key, token, self._now(), self._retry_backoff)
            return True
        except NonRetryableEffectError as exc:
            await self._attempts.append(tenant_id=claimed.tenant_id, effect_key=claimed.effect_key,
                                        attempt_number=claimed.attempts, observed_status="FAILED", error=str(exc))
            await self._states.settle(claimed.effect_key, token, status=FAILED, error=str(exc))
            return True
        except AmbiguousEffectError as exc:
            await self._attempts.append(tenant_id=claimed.tenant_id, effect_key=claimed.effect_key,
                                        attempt_number=claimed.attempts, observed_status="UNKNOWN", error=str(exc))
            await self._states.settle(claimed.effect_key, token, status=REQUIRES_RECONCILIATION, error=str(exc))
            return True
        except Exception as exc:  # unclassified → fail-safe toward UNKNOWN, never assume "didn't happen"
            await self._attempts.append(tenant_id=claimed.tenant_id, effect_key=claimed.effect_key,
                                        attempt_number=claimed.attempts, observed_status="UNKNOWN", error=str(exc))
            await self._states.settle(claimed.effect_key, token, status=REQUIRES_RECONCILIATION, error=str(exc))
            return True

        await self._attempts.append(tenant_id=claimed.tenant_id, effect_key=claimed.effect_key,
                                    attempt_number=claimed.attempts, observed_status=result.status.value,
                                    provider_reference=result.provider_reference, detail=result.detail)
        if result.status is EffectStatus.SUCCEEDED:
            await self._states.settle(claimed.effect_key, token, status=DONE)
        elif result.status is EffectStatus.FAILED:
            await self._states.settle(claimed.effect_key, token, status=FAILED)
        elif result.status is EffectStatus.ACCEPTED:
            await self._states.settle(claimed.effect_key, token, status=PENDING_EXTERNAL)
        else:
            await self._states.settle(claimed.effect_key, token, status=REQUIRES_RECONCILIATION)
        return True

    async def _mark_materialized(self, event_id: UUID) -> None:
        async with self._events_factory() as session:
            await session.execute(
                update(OutboxEventRow).where(OutboxEventRow.id == event_id, OutboxEventRow.status == "PENDING")
                .values(status="DISPATCHED")
            )
            await session.commit()
