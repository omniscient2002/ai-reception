"""StateSnapshot: the immutable, versioned view of authoritative state a Decision is based on."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from spine.domain.aggregate import AggregateRef
from spine.domain.time import TimeWindow


@dataclass(frozen=True)
class StateSnapshot:
    captured_at: datetime
    expires_at: datetime
    aggregate_versions: frozenset[tuple[AggregateRef, int]]
    policy_version: int
    free_windows: frozenset[tuple[UUID, TimeWindow]] = frozenset()

    def is_expired(self, now: datetime) -> bool:
        return now >= self.expires_at
