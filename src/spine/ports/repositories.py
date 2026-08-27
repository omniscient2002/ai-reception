"""Repository ports (interfaces only — no implementation, no SQLAlchemy)."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from spine.domain.aggregate import AggregateRef
from spine.domain.audit import ActionExecution
from spine.domain.booking import Booking
from spine.domain.events import OutboxEvent


class BookingRepository(Protocol):
    """Persistence boundary for bookings."""

    async def insert(
        self,
        booking: Booking,
        idempotency_key: str,
        *,
        outbox: OutboxEvent | None = None,
        action: ActionExecution | None = None,
        expected_versions: frozenset[tuple[AggregateRef, int]] = frozenset(),
    ) -> Booking:
        """Persist a new booking (plus, atomically, an outbox event and an audit record).

        Returns the persisted booking (with server-assigned ``id``). If the idempotency
        key was already used for this tenant, returns the existing booking unchanged
        (and does *not* re-emit the event/audit). Raises ``SlotConflict`` if the window
        overlaps an existing booking on the resource, and ``StaleDecision`` if any
        ``expected_versions`` aggregate version no longer matches.
        """
        ...

    async def find(self, tenant_id: UUID, idempotency_key: str) -> Booking | None:
        """Return the booking for this tenant + idempotency key, or ``None``."""
        ...
