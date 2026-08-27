"""The Booking aggregate (pure domain — no DB, no runtime).

A Booking occupies a window on exactly one resource. Correctness properties that the
database re-encodes as constraints live here as *pure* logic, so they are unit-testable
without SQL:

- a state machine with explicit legal transitions (``IllegalTransition`` otherwise);
- ``version`` bumps on every transition (the optimistic-concurrency token);
- ``conflicts_with`` = same resource AND overlapping window (the rule behind the
  Postgres ``EXCLUDE (resource_id =, window &&)`` constraint).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from uuid import UUID

from spine.domain.errors import IllegalTransition
from spine.domain.time import TimeWindow


class BookingStatus(str, Enum):
    """Lifecycle status of a booking (serialized to a text column later)."""

    HELD = "HELD"
    CONFIRMED = "CONFIRMED"
    CHECKED_IN = "CHECKED_IN"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


_TRANSITIONS: dict[BookingStatus, frozenset[BookingStatus]] = {
    BookingStatus.HELD: frozenset({BookingStatus.CANCELLED}),
    BookingStatus.CONFIRMED: frozenset({BookingStatus.CHECKED_IN, BookingStatus.CANCELLED, BookingStatus.NO_SHOW}),
    BookingStatus.CHECKED_IN: frozenset({BookingStatus.COMPLETED, BookingStatus.NO_SHOW}),
    BookingStatus.COMPLETED: frozenset(),
    BookingStatus.CANCELLED: frozenset(),
    BookingStatus.NO_SHOW: frozenset(),
}

_TERMINAL: frozenset[BookingStatus] = frozenset({BookingStatus.COMPLETED, BookingStatus.CANCELLED, BookingStatus.NO_SHOW})


@dataclass(frozen=True)
class Booking:
    """An immutable booking value object.

    ``transition`` and ``confirm`` return a *new* Booking with ``version + 1``; the caller
    never mutates in place. The Execution Engine compares ``version`` to detect stale writes.
    """

    tenant_id: UUID
    resource_id: UUID
    window: TimeWindow
    status: BookingStatus = BookingStatus.HELD
    version: int = 0
    id: UUID | None = None
    confirmation_code: str | None = None

    def transition(self, to: BookingStatus) -> Booking:
        """Move to a legal status. Reaching CONFIRMED is forbidden here — use ``confirm()``."""
        if to is BookingStatus.CONFIRMED:
            raise IllegalTransition("must use confirm(code) to reach CONFIRMED")
        if to not in _TRANSITIONS[self.status]:
            raise IllegalTransition(f"{self.status.value} -> {to.value}")
        return replace(self, status=to, version=self.version + 1)

    def confirm(self, code: str) -> Booking:
        """Confirm a HELD booking, assigning its confirmation code (the only path to CONFIRMED)."""
        if self.status is not BookingStatus.HELD:
            raise IllegalTransition(f"{self.status.value} -> CONFIRMED")
        return replace(self, status=BookingStatus.CONFIRMED, version=self.version + 1, confirmation_code=code)

    def conflicts_with(self, other: Booking) -> bool:
        """Two bookings conflict iff same resource and overlapping windows."""
        return self.resource_id == other.resource_id and self.window.overlaps(other.window)

    @property
    def is_terminal(self) -> bool:
        return self.status in _TERMINAL

    @property
    def has_confirmation(self) -> bool:
        """True only when the booking is CONFIRMED and carries a confirmation code."""
        return self.status is BookingStatus.CONFIRMED and bool(self.confirmation_code)
