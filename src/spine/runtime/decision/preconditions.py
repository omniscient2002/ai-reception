"""Precondition predicates (pure functions of proposal arguments + StateSnapshot)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from spine.domain.time import TimeWindow
from spine.runtime.decision.decision import Verdict
from spine.runtime.decision.snapshot import StateSnapshot


def slot_free(arguments: dict[str, Any], snapshot: StateSnapshot) -> Verdict:
    """booking.create precondition: the requested resource is free for the requested window.

    The snapshot's ``free_windows`` are the *speculative* availability read; the Execution
    Engine re-checks against the database at commit time (the DB is the final authority).
    """
    resource_id = arguments.get("resource_id")
    window = arguments.get("window")
    if not isinstance(resource_id, UUID) or not isinstance(window, TimeWindow):
        return Verdict.deny(
            "INVALID_ARGUMENTS",
            "booking.create requires resource_id (UUID) and window (TimeWindow)",
        )
    for rid, free_window in snapshot.free_windows:
        if rid == resource_id and free_window.covers(window):
            return Verdict.allow()
    return Verdict.deny("SLOT_NOT_FREE", f"resource {resource_id} is not free for the requested window")
