"""SQLAlchemy implementation of the ``BookingRepository`` port.

``insert`` is the concurrency-critical primitive: it relies on the database constraints
(not application logic) to guarantee idempotency and no-double-booking, writes the booking
+ outbox event + audit record in **one transaction**, and enforces optimistic-concurrency
version checks against ``spine_aggregate_versions`` in that same transaction.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql.ranges import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spine.domain.aggregate import AggregateRef
from spine.domain.audit import ActionExecution
from spine.domain.booking import Booking, BookingStatus
from spine.domain.errors import IdempotencyConflict, SlotConflict, StaleDecision
from spine.domain.events import OutboxEvent
from spine.domain.time import TimeWindow
from spine.infra.models import ActionExecutionRow, AggregateVersionRow, BookingRow, OutboxEventRow
from spine.infra.rls import bind_tenant


def _to_row(booking: Booking, idempotency_key: str) -> BookingRow:
    return BookingRow(
        tenant_id=booking.tenant_id,
        resource_id=booking.resource_id,
        window=Range(booking.window.start, booking.window.end, bounds="[)"),
        status=booking.status.value,
        version=booking.version,
        idempotency_key=idempotency_key,
        confirmation_code=booking.confirmation_code,
    )


def _to_domain(row: BookingRow) -> Booking:
    window = row.window
    if window.lower is None or window.upper is None:
        raise ValueError("persisted booking has an unbounded window")
    return Booking(
        tenant_id=row.tenant_id,
        resource_id=row.resource_id,
        window=TimeWindow(window.lower, window.upper),
        status=BookingStatus(row.status),
        version=row.version,
        id=row.id,
        confirmation_code=row.confirmation_code,
    )


def _is_constraint(exc: IntegrityError, name: str) -> bool:
    constraint_name = getattr(exc.orig, "constraint_name", None)
    return constraint_name == name or name in str(exc.orig)


def _same_payload(row: BookingRow, booking: Booking) -> bool:
    """True if the persisted row represents the same logical booking as the incoming one."""
    expected_window = Range(booking.window.start, booking.window.end, bounds="[)")
    return row.resource_id == booking.resource_id and row.window == expected_window


class SqlBookingRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def insert(
        self,
        booking: Booking,
        idempotency_key: str,
        *,
        outbox: OutboxEvent | None = None,
        action: ActionExecution | None = None,
        expected_versions: frozenset[tuple[AggregateRef, int]] = frozenset(),
    ) -> Booking:
        async with self._factory() as session:
            bind_tenant(session, booking.tenant_id)
            # Idempotency fast path — checked BEFORE the version check, because a replay of
            # the same logical request (same key) must return the existing effect even though
            # the aggregate version has since moved (at-least-once delivery).
            existing = await self._find_by_key(session, booking.tenant_id, idempotency_key)
            if existing is not None:
                if not _same_payload(existing, booking):
                    raise IdempotencyConflict("idempotency key reused with a different payload")
                return _to_domain(existing)
            # Version check applies only to genuinely-new inserts.
            await self._verify_versions(session, expected_versions)
            row = _to_row(booking, idempotency_key)
            session.add(row)
            try:
                await session.flush()  # INSERT now — triggers unique + exclusion constraints
            except IntegrityError as exc:
                await session.rollback()
                # Race: another worker inserted the same key concurrently. Idempotency wins
                # over exclusion; a different payload is rejected (invariant #13).
                existing = await self._find_by_key(session, booking.tenant_id, idempotency_key)
                if existing is not None:
                    if not _same_payload(existing, booking):
                        raise IdempotencyConflict("idempotency key reused with a different payload") from exc
                    return _to_domain(existing)
                if _is_constraint(exc, "spine_no_double_booking"):
                    raise SlotConflict() from exc
                raise
            # Booking is new — bump guarded aggregate versions, then write outbox + audit,
            # all in the same transaction.
            await self._bump_versions(session, {ref for ref, _ in expected_versions})
            if outbox is not None:
                session.add(OutboxEventRow(
                    tenant_id=booking.tenant_id,
                    aggregate_id=row.id,
                    event_type=outbox.event_type,
                    payload=outbox.payload,
                ))
            if action is not None:
                session.add(ActionExecutionRow(
                    tenant_id=booking.tenant_id,
                    booking_id=row.id,
                    actor_id=action.actor_id,
                    capability=action.capability,
                    capability_version=action.capability_version,
                    disposition=action.disposition,
                    outcome=action.outcome,
                    reasons=list(action.reasons),
                    decision_id=action.decision_id,
                    decision_fingerprint=action.decision_fingerprint,
                ))
            await session.commit()
            return _to_domain(row)

    async def _verify_versions(self, session: AsyncSession, expected: frozenset[tuple[AggregateRef, int]]) -> None:
        """Atomically verify aggregate versions match the snapshot; reject if any moved.

        Lock ordering is deterministic (sorted keys) to avoid multi-key deadlocks.
        """
        for ref, version in sorted(expected, key=lambda kv: kv[0].key):
            key = ref.key
            await session.execute(text(
                "INSERT INTO spine_aggregate_versions (aggregate_key, version) VALUES (:k, 0) "
                "ON CONFLICT (aggregate_key) DO NOTHING"
            ), {"k": key})
            current = (await session.execute(
                select(AggregateVersionRow.version).where(AggregateVersionRow.aggregate_key == key).with_for_update()
            )).scalar_one()
            if current != version:
                raise StaleDecision(f"aggregate {key}: expected version {version}, got {current}")

    async def _bump_versions(self, session: AsyncSession, refs: set[AggregateRef]) -> None:
        for ref in sorted(refs, key=lambda r: r.key):
            await session.execute(text(
                "UPDATE spine_aggregate_versions SET version = version + 1 WHERE aggregate_key = :k"
            ), {"k": ref.key})

    async def _find_by_key(self, session: AsyncSession, tenant_id: UUID, idempotency_key: str) -> BookingRow | None:
        stmt = select(BookingRow).where(
            BookingRow.tenant_id == tenant_id,
            BookingRow.idempotency_key == idempotency_key,
        )
        return (await session.execute(stmt)).scalar_one_or_none()

    async def find(self, tenant_id: UUID, idempotency_key: str) -> Booking | None:
        """Return the booking for this tenant + idempotency key, or ``None`` (server-side read)."""
        async with self._factory() as session:
            bind_tenant(session, tenant_id)
            row = await self._find_by_key(session, tenant_id, idempotency_key)
            return _to_domain(row) if row is not None else None
