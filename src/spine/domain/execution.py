"""Execution lifecycle, outcome, and side-effect reconciliation contract.

This is the *generic contract* that future payment/calendar/messaging providers will
implement. It is deliberately free of provider specifics; the current spine exercises
only the in-process, single-transaction states (PENDING → … → COMPLETED).

Key principle for external side effects: an **ambiguous** outcome (we cannot tell whether
the external call succeeded or failed) must never be silently retried — it is marked
``UNKNOWN`` / ``REQUIRES_RECONCILIATION`` and resolved by reconciliation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from uuid import UUID


class ExecutionState(str, Enum):
    """Authoritative lifecycle of an execution (persisted in the full system)."""

    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    RUNNING = "RUNNING"
    COMMITTED = "COMMITTED"
    SIDE_EFFECTS_PENDING = "SIDE_EFFECTS_PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    REQUIRES_RECONCILIATION = "REQUIRES_RECONCILIATION"


class ExecutionOutcome(str, Enum):
    """Business outcome of an execution."""

    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"  # ambiguous external outcome → requires reconciliation


_TRANSITIONS: dict[ExecutionState, frozenset[ExecutionState]] = {
    ExecutionState.PENDING: frozenset({ExecutionState.CLAIMED, ExecutionState.FAILED}),
    ExecutionState.CLAIMED: frozenset({ExecutionState.RUNNING, ExecutionState.TIMED_OUT}),
    ExecutionState.RUNNING: frozenset({ExecutionState.COMMITTED, ExecutionState.FAILED, ExecutionState.TIMED_OUT}),
    ExecutionState.COMMITTED: frozenset({ExecutionState.COMPLETED, ExecutionState.SIDE_EFFECTS_PENDING}),
    ExecutionState.SIDE_EFFECTS_PENDING: frozenset({ExecutionState.COMPLETED, ExecutionState.REQUIRES_RECONCILIATION}),
    ExecutionState.COMPLETED: frozenset(),
    ExecutionState.FAILED: frozenset(),
    ExecutionState.TIMED_OUT: frozenset({ExecutionState.REQUIRES_RECONCILIATION, ExecutionState.FAILED}),
    ExecutionState.REQUIRES_RECONCILIATION: frozenset({ExecutionState.COMPLETED, ExecutionState.FAILED}),
}

_TERMINAL: frozenset[ExecutionState] = frozenset({ExecutionState.COMPLETED, ExecutionState.FAILED})


def is_legal_transition(from_state: ExecutionState, to_state: ExecutionState) -> bool:
    return to_state in _TRANSITIONS[from_state]


def is_terminal(state: ExecutionState) -> bool:
    return state in _TERMINAL


class IllegalExecutionTransition(Exception):
    """An execution state transition that the state machine forbids."""


@dataclass(frozen=True)
class SideEffectReceipt:
    """Desired-vs-observed record for one external side effect (drift detection).

    ``observed`` is the provider's *actual* state as far as we know it; ``UNKNOWN`` means
    we cannot tell whether the effect happened (the network died mid-call, etc.). Such a
    receipt demands reconciliation, never an automatic retry.
    """

    side_effect_id: UUID
    provider: str
    idempotency_key: str
    desired: str
    observed: str  # "SUCCESS" | "FAILURE" | "UNKNOWN"
    observed_at: datetime | None = None
    request_id: str = ""

    @property
    def requires_reconciliation(self) -> bool:
        return self.observed == "UNKNOWN" or self.observed != self.desired
