"""The ActionExecution audit record: why the system did what it did."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class ActionExecution:
    """Append-only audit record (answers "why did the system do this?")."""

    capability: str
    capability_version: int
    disposition: str
    outcome: str
    actor_id: UUID | None
    reasons: tuple[str, ...] = ()
    decision_id: UUID | None = None
    decision_fingerprint: str = ""
