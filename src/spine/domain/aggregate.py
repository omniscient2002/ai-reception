"""Typed aggregate reference for optimistic-concurrency version tracking.

The version table stores a canonical string key (``kind:id``); ``AggregateRef`` is the
typed form used by the application/domain layer, so aggregate keys cannot drift or be
malformed, and are self-documenting across booking / inventory / order / payment /
customer / ticket / job aggregates.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class AggregateRef:
    """A typed reference to an aggregate whose version is tracked."""

    kind: str
    id: UUID

    def __post_init__(self) -> None:
        if not self.kind or ":" in self.kind:
            raise ValueError("AggregateRef.kind must be non-empty and must not contain ':'")

    @property
    def key(self) -> str:
        """Canonical storage key (the DB ``aggregate_key`` column value)."""
        return f"{self.kind}:{self.id}"


def resource_ref(resource_id: UUID) -> AggregateRef:
    """The aggregate a booking's availability is guarded by."""
    return AggregateRef("resource", resource_id)
