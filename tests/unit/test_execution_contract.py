"""Contract tests for execution lifecycle, ambiguous outcomes, and idempotency identity."""

from __future__ import annotations

from uuid import uuid4

import pytest

from spine.domain.execution import (
    ExecutionState,
    SideEffectReceipt,
    is_legal_transition,
    is_terminal,
)
from spine.domain.idempotency import IdempotencyIdentity

# --- Execution state machine ---

@pytest.mark.parametrize(
    ("from_state", "to_state"),
    [
        (ExecutionState.PENDING, ExecutionState.CLAIMED),
        (ExecutionState.CLAIMED, ExecutionState.RUNNING),
        (ExecutionState.RUNNING, ExecutionState.COMMITTED),
        (ExecutionState.COMMITTED, ExecutionState.COMPLETED),
        (ExecutionState.COMMITTED, ExecutionState.SIDE_EFFECTS_PENDING),
        (ExecutionState.SIDE_EFFECTS_PENDING, ExecutionState.REQUIRES_RECONCILIATION),
        (ExecutionState.RUNNING, ExecutionState.FAILED),
        (ExecutionState.RUNNING, ExecutionState.TIMED_OUT),
        (ExecutionState.TIMED_OUT, ExecutionState.REQUIRES_RECONCILIATION),
        (ExecutionState.REQUIRES_RECONCILIATION, ExecutionState.COMPLETED),
        (ExecutionState.REQUIRES_RECONCILIATION, ExecutionState.FAILED),
    ],
)
def test_legal_transitions(from_state: ExecutionState, to_state: ExecutionState) -> None:
    assert is_legal_transition(from_state, to_state)


@pytest.mark.parametrize(
    ("from_state", "to_state"),
    [
        (ExecutionState.PENDING, ExecutionState.COMMITTED),
        (ExecutionState.PENDING, ExecutionState.COMPLETED),
        (ExecutionState.COMMITTED, ExecutionState.RUNNING),
        (ExecutionState.COMPLETED, ExecutionState.RUNNING),
        (ExecutionState.COMPLETED, ExecutionState.COMPLETED),
        (ExecutionState.FAILED, ExecutionState.COMPLETED),
        (ExecutionState.FAILED, ExecutionState.RUNNING),
        (ExecutionState.SIDE_EFFECTS_PENDING, ExecutionState.PENDING),
    ],
)
def test_illegal_transitions(from_state: ExecutionState, to_state: ExecutionState) -> None:
    assert not is_legal_transition(from_state, to_state)


@pytest.mark.parametrize("terminal", [ExecutionState.COMPLETED, ExecutionState.FAILED])
def test_terminal_states(terminal: ExecutionState) -> None:
    assert is_terminal(terminal)
    for target in ExecutionState:
        assert not is_legal_transition(terminal, target)


# --- Ambiguous external outcome ---

def test_unknown_outcome_requires_reconciliation() -> None:
    receipt = SideEffectReceipt(
        side_effect_id=uuid4(), provider="payments", idempotency_key="k",
        desired="SUCCESS", observed="UNKNOWN",
    )
    assert receipt.requires_reconciliation


def test_mismatched_outcome_requires_reconciliation() -> None:
    receipt = SideEffectReceipt(
        side_effect_id=uuid4(), provider="payments", idempotency_key="k",
        desired="SUCCESS", observed="FAILURE",
    )
    assert receipt.requires_reconciliation


def test_matched_outcome_does_not_require_reconciliation() -> None:
    receipt = SideEffectReceipt(
        side_effect_id=uuid4(), provider="payments", idempotency_key="k",
        desired="SUCCESS", observed="SUCCESS",
    )
    assert not receipt.requires_reconciliation


# --- Idempotency identity ---

def test_idempotency_identity_key_deterministic() -> None:
    tenant = uuid4()
    a = IdempotencyIdentity(tenant, "booking.create", "abc")
    b = IdempotencyIdentity(tenant, "booking.create", "abc")
    assert a.key == b.key


def test_idempotency_identity_differs_by_tenant_capability_fingerprint() -> None:
    tenant = uuid4()
    base = IdempotencyIdentity(tenant, "booking.create", "abc")
    assert base.key != IdempotencyIdentity(uuid4(), "booking.create", "abc").key
    assert base.key != IdempotencyIdentity(tenant, "booking.cancel", "abc").key
    assert base.key != IdempotencyIdentity(tenant, "booking.create", "def").key
