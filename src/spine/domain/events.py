"""Domain events emitted by the spine (transactional outbox)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class OutboxEvent:
    """A domain event to be persisted atomically with its state change.

    Written in the same transaction as the booking, so a committed booking never loses
    its event (and vice versa) — the transactional-outbox guarantee.
    """

    event_type: str
    payload: dict[str, Any] = field(default_factory=dict)
