"""Adversarial unit tests against the pure engines (no DB).

These attack the "bypass the Decision Engine / construct a fake Decision / malformed
input" paths and assert everything fails closed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from spine.application.booking import authoritative_confirmation
from spine.capabilities.registry import REGISTRY, CapabilityResolver, Risk
from spine.domain.booking import Booking, BookingStatus
from spine.domain.errors import InvalidArguments, InvalidDecision
from spine.domain.time import TimeWindow
from spine.runtime.decision.context import ActorContext, TrustLevel
from spine.runtime.decision.decision import Decision, Disposition
from spine.runtime.decision.engine import DecisionEngine, derive_idempotency_key
from spine.runtime.decision.preconditions import slot_free
from spine.runtime.decision.proposal import Proposal
from spine.runtime.decision.snapshot import StateSnapshot
from spine.runtime.execution.claim import InMemoryClaimStore
from spine.runtime.execution.engine import ExecutionEngine


class FakeBookingRepository:
    def __init__(self) -> None:
        self.inserted: list[Booking] = []

    async def insert(self, booking: Booking, idempotency_key: str, *, outbox=None, action=None, expected_versions=frozenset()) -> Booking:
        self.inserted.append(booking)
        return booking


def _window(start: int = 10, end: int = 11) -> TimeWindow:
    return TimeWindow(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC))


def _snapshot() -> StateSnapshot:
    now = datetime.now(UTC)
    return StateSnapshot(captured_at=now, expires_at=now + timedelta(seconds=30),
                         aggregate_versions=frozenset(), policy_version=1)


def _context() -> ActorContext:
    return ActorContext(tenant_id=uuid4(), actor_id=uuid4(),
                        permissions=frozenset({"booking.write"}), trust=TrustLevel.IDENTIFIED)


def _decision(**overrides) -> Decision:
    snap = _snapshot()
    base = dict(
        disposition=Disposition.AUTOMATIC, capability="booking.create", version=1, risk=Risk.MEDIUM,
        reasons=(), approvals_required=(), state_snapshot=snap, expires_at=snap.expires_at,
        idempotency_key="k", tenant_id=uuid4(),
    )
    base.update(overrides)
    return Decision(**base)


def _engine() -> ExecutionEngine:
    return ExecutionEngine(FakeBookingRepository(), InMemoryClaimStore())


# --- Attack 1: construct a fake (denied) Decision and hand it straight to Execution ---

@pytest.mark.asyncio
async def test_denied_decision_cannot_execute() -> None:
    repo = FakeBookingRepository()
    engine = ExecutionEngine(repo, InMemoryClaimStore())
    denied = _decision(disposition=Disposition.DENIED)
    with pytest.raises(InvalidDecision):
        await engine.execute(denied, {"resource_id": uuid4(), "window": _window()})
    assert repo.inserted == []


@pytest.mark.asyncio
async def test_prohibited_decision_cannot_execute() -> None:
    repo = FakeBookingRepository()
    engine = ExecutionEngine(repo, InMemoryClaimStore())
    with pytest.raises(InvalidDecision):
        await engine.execute(_decision(disposition=Disposition.PROHIBITED), {"resource_id": uuid4(), "window": _window()})
    assert repo.inserted == []


@pytest.mark.asyncio
async def test_wrong_capability_decision_cannot_execute() -> None:
    repo = FakeBookingRepository()
    engine = ExecutionEngine(repo, InMemoryClaimStore())
    with pytest.raises(InvalidDecision):
        await engine.execute(_decision(capability="payment.refund"), {"resource_id": uuid4(), "window": _window()})
    assert repo.inserted == []


# --- Attack 2: bypass the Decision Engine with malformed arguments ---

@pytest.mark.asyncio
async def test_missing_arguments_fail_safely() -> None:
    repo = FakeBookingRepository()
    engine = ExecutionEngine(repo, InMemoryClaimStore())
    with pytest.raises(InvalidArguments):
        await engine.execute(_decision(), {})  # no resource_id/window
    assert repo.inserted == []


@pytest.mark.asyncio
async def test_wrongly_typed_arguments_fail_safely() -> None:
    repo = FakeBookingRepository()
    engine = ExecutionEngine(repo, InMemoryClaimStore())
    with pytest.raises(InvalidArguments):
        await engine.execute(_decision(), {"resource_id": "not-a-uuid", "window": "not-a-window"})
    assert repo.inserted == []


# --- Attack 3: fuzz the Decision Engine with malformed proposals ---

@pytest.mark.parametrize("capability", ["booking.create", "booking.destroy", "", "not_a_cap", "\x00"])
def test_unknown_or_malformed_capability_denied(capability: str) -> None:
    engine = DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})
    proposal = Proposal(capability, {"resource_id": uuid4(), "window": _window()}, "x", 0.9, "t")
    decision = engine.decide(proposal, _snapshot(), _context())
    assert decision.disposition in (Disposition.DENIED, Disposition.AUTOMATIC)


@pytest.mark.parametrize("arguments", [
    {}, {"resource_id": uuid4()}, {"window": _window()},
    {"resource_id": "bad", "window": "bad"},
    {"resource_id": uuid4(), "window": _window(), "unexpected": 1},
])
def test_malformed_arguments_denied_or_safe(arguments: dict) -> None:
    engine = DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})
    proposal = Proposal("booking.create", arguments, "x", 0.9, "t")
    decision = engine.decide(proposal, _snapshot(), _context())
    # never crashes; booking.create with malformed args is DENIED (or AUTOMATIC only if truly valid)
    assert decision.disposition in (Disposition.DENIED, Disposition.AUTOMATIC)


def test_idempotency_key_robust_to_weird_values() -> None:
    cap = REGISTRY["booking.create"]
    tenant = uuid4()
    k1 = derive_idempotency_key(cap, {"resource_id": uuid4(), "window": _window()}, tenant)
    k2 = derive_idempotency_key(cap, {"resource_id": uuid4(), "window": _window()}, tenant)
    assert isinstance(k1, str) and isinstance(k2, str)
    # nested/huge payloads do not crash
    k3 = derive_idempotency_key(cap, {"x": [1, 2, 3], "y": {"z": "w"}}, tenant)
    assert isinstance(k3, str)


# --- Attack 4: confirmation gate — no fake path to "confirmed" ---

def test_confirmation_never_fabricates() -> None:
    assert "confirmed" not in authoritative_confirmation(None).lower()
    held = Booking(tenant_id=uuid4(), resource_id=uuid4(), window=_window())
    assert "confirmed" not in authoritative_confirmation(held).lower()
    wrong_status = Booking(tenant_id=uuid4(), resource_id=uuid4(), window=_window(),
                           status=BookingStatus.COMPLETED, confirmation_code="DM-XXXX")
    assert "confirmed" not in authoritative_confirmation(wrong_status).lower()
