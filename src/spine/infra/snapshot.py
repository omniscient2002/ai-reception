"""SQL implementation of the SnapshotProvider port.

Captures a ``StateSnapshot`` from authoritative state: the current aggregate version and
the actual availability (whether a conflicting booking exists). The snapshot is therefore
server-derived — a caller cannot forge it to bypass staleness or availability checks.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql.ranges import Range
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spine.domain.aggregate import resource_ref
from spine.domain.time import TimeWindow
from spine.infra.models import AggregateVersionRow, BookingRow
from spine.infra.rls import bind_tenant
from spine.runtime.decision.proposal import Proposal
from spine.runtime.decision.snapshot import StateSnapshot


class SqlSnapshotProvider:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        now: Callable[[], datetime] | None = None,
        ttl_seconds: int = 30,
    ) -> None:
        self._factory = session_factory
        self._now = now or (lambda: datetime.now(UTC))
        self._ttl = ttl_seconds

    async def capture(self, tenant_id: UUID, proposal: Proposal) -> StateSnapshot:
        now = self._now()
        arguments = proposal.arguments if isinstance(proposal.arguments, dict) else {}
        resource_id = arguments.get("resource_id")
        window = arguments.get("window")
        if not isinstance(resource_id, UUID) or not isinstance(window, TimeWindow):
            # Malformed proposal → the Decision Engine will deny via INVALID_ARGUMENTS.
            return StateSnapshot(
                captured_at=now, expires_at=now + timedelta(seconds=self._ttl),
                aggregate_versions=frozenset(), policy_version=1, free_windows=frozenset(),
            )

        key = resource_ref(resource_id)
        async with self._factory() as session:
            bind_tenant(session, tenant_id)
            version = await self._current_version(session, key.key)
            has_conflict = await self._has_conflict(session, resource_id, window)

        free_windows = frozenset({(resource_id, window)}) if not has_conflict else frozenset()
        return StateSnapshot(
            captured_at=now,
            expires_at=now + timedelta(seconds=self._ttl),
            aggregate_versions=frozenset({(key, version)}),
            policy_version=1,
            free_windows=free_windows,
        )

    async def _current_version(self, session: AsyncSession, key: str) -> int:
        row = await session.get(AggregateVersionRow, key)
        return row.version if row is not None else 0

    async def _has_conflict(self, session: AsyncSession, resource_id: UUID, window: TimeWindow) -> bool:
        rng = Range(window.start, window.end, bounds="[)")
        stmt = select(BookingRow.id).where(
            BookingRow.resource_id == resource_id,
            BookingRow.status.in_(["HELD", "CONFIRMED"]),
            BookingRow.window.overlaps(rng),
        ).limit(1)
        return (await session.execute(stmt)).first() is not None
