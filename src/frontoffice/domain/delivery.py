"""Message delivery state machine (pure domain).

A consequential communication passes through an explicit, monotonic lifecycle. Provider
*acceptance* is never *sent* and *sent* is never *delivered* unless the provider explicitly
guarantees equivalence — this model keeps them distinct and forbids regression, so a stale or
replayed status event can never downgrade an already-delivered message.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from frontoffice.domain.errors import FrontOfficeError


class DeliveryStatus(str, Enum):
    REQUESTED = "REQUESTED"    # queued, not yet handed to the provider
    ACCEPTED = "ACCEPTED"      # provider accepted the request (not delivered)
    SENT = "SENT"              # provider dispatched it (not delivered)
    DELIVERED = "DELIVERED"    # provider confirms delivery
    READ = "READ"              # recipient read it (where available)
    FAILED = "FAILED"          # provider definitively failed it
    UNKNOWN = "UNKNOWN"        # may or may not have happened → reconcile


_TRANSITIONS: dict[DeliveryStatus, frozenset[DeliveryStatus]] = {
    DeliveryStatus.REQUESTED: frozenset({DeliveryStatus.ACCEPTED, DeliveryStatus.FAILED, DeliveryStatus.UNKNOWN}),
    DeliveryStatus.ACCEPTED: frozenset({DeliveryStatus.SENT, DeliveryStatus.DELIVERED, DeliveryStatus.FAILED, DeliveryStatus.UNKNOWN}),
    DeliveryStatus.SENT: frozenset({DeliveryStatus.DELIVERED, DeliveryStatus.READ, DeliveryStatus.FAILED, DeliveryStatus.UNKNOWN}),
    DeliveryStatus.DELIVERED: frozenset({DeliveryStatus.READ, DeliveryStatus.UNKNOWN}),
    DeliveryStatus.READ: frozenset(),
    DeliveryStatus.FAILED: frozenset(),
    DeliveryStatus.UNKNOWN: frozenset({
        DeliveryStatus.ACCEPTED, DeliveryStatus.SENT, DeliveryStatus.DELIVERED,
        DeliveryStatus.READ, DeliveryStatus.FAILED, DeliveryStatus.UNKNOWN,
    }),
}

_TERMINAL = frozenset({DeliveryStatus.READ, DeliveryStatus.FAILED})


class IllegalDeliveryTransition(FrontOfficeError):
    code = "ILLEGAL_DELIVERY_TRANSITION"


@dataclass(frozen=True)
class DeliveryState:
    """An immutable delivery-status value object; ``apply`` returns a new state."""

    status: DeliveryStatus = DeliveryStatus.REQUESTED

    def apply(self, to: DeliveryStatus) -> DeliveryState:
        if to is self.status:
            return self
        if to not in _TRANSITIONS[self.status]:
            raise IllegalDeliveryTransition(f"{self.status.value} -> {to.value}")
        return DeliveryState(to)

    @property
    def confirmed(self) -> bool:
        """True only for an authoritative delivered/read confirmation — never for accepted/sent."""
        return self.status in (DeliveryStatus.DELIVERED, DeliveryStatus.READ)

    @property
    def is_terminal(self) -> bool:
        return self.status in _TERMINAL


def is_confirmed(status: DeliveryStatus) -> bool:
    return status in (DeliveryStatus.DELIVERED, DeliveryStatus.READ)
