"""Unit tests for the Decision Engine (pure — no DB, no LLM)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from spine.capabilities.registry import REGISTRY, CapabilityResolver
from spine.domain.time import TimeWindow
from spine.runtime.decision.context import ActorContext, TrustLevel
from spine.runtime.decision.decision import Disposition
from spine.runtime.decision.engine import DecisionEngine, derive_idempotency_key
from spine.runtime.decision.preconditions import slot_free
from spine.runtime.decision.proposal import Proposal
from spine.runtime.decision.snapshot import StateSnapshot

ENGINE = DecisionEngine(
    CapabilityResolver(REGISTRY),
    preconditions={"slot_free": slot_free},
)


def _context(trust: TrustLevel = TrustLevel.IDENTIFIED, permissions: frozenset[str] = frozenset({"booking.write"})) -> ActorContext:
    return ActorContext(tenant_id=uuid4(), actor_id=uuid4(), permissions=permissions, trust=trust)


def _snapshot(free: frozenset[tuple[uuid4, TimeWindow]] = frozenset()) -> StateSnapshot:
    now = datetime(2026, 8, 27, tzinfo=UTC)
    return StateSnapshot(
        captured_at=now,
        expires_at=now + timedelta(seconds=30),
        aggregate_versions=frozenset(),
        policy_version=1,
        free_windows=free,
    )


def _window(start: int = 10, end: int = 11) -> TimeWindow:
    return TimeWindow(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC))


def test_valid_booking_is_automatic() -> None:
    resource = uuid4()
    window = _window()
    proposal = Proposal("booking.create", {"resource_id": resource, "window": window}, "customer wants a slot", 0.9, "t1")
    snapshot = _snapshot(free=frozenset({(resource, _window(9, 12))}))
    decision = ENGINE.decide(proposal, snapshot, _context())
    assert decision.disposition is Disposition.AUTOMATIC
    assert decision.idempotency_key != ""
    assert decision.version == 1


def test_unknown_capability_denied() -> None:
    proposal = Proposal("booking.destroy", {}, "?", 0.5, "t1")
    decision = ENGINE.decide(proposal, _snapshot(), _context())
    assert decision.disposition is Disposition.DENIED
    assert decision.reasons[0].code == "UNKNOWN_CAPABILITY"


def test_unauthorized_denied() -> None:
    resource = uuid4()
    proposal = Proposal("booking.create", {"resource_id": resource, "window": _window()}, "book", 0.9, "t1")
    decision = ENGINE.decide(proposal, _snapshot(), _context(permissions=frozenset()))
    assert decision.disposition is Disposition.DENIED
    assert decision.reasons[0].code == "UNAUTHORIZED"


def test_human_only_trust_escalates() -> None:
    proposal = Proposal("booking.create", {"resource_id": uuid4(), "window": _window()}, "book", 0.9, "t1")
    decision = ENGINE.decide(proposal, _snapshot(), _context(trust=TrustLevel.HUMAN_ONLY))
    assert decision.disposition is Disposition.HUMAN_APPROVAL


def test_high_risk_trust_denied() -> None:
    proposal = Proposal("booking.create", {"resource_id": uuid4(), "window": _window()}, "book", 0.9, "t1")
    decision = ENGINE.decide(proposal, _snapshot(), _context(trust=TrustLevel.HIGH_RISK))
    assert decision.disposition is Disposition.DENIED
    assert decision.reasons[0].code == "TRUST_HIGH_RISK"


def test_high_risk_action_requires_approval() -> None:
    proposal = Proposal("payment.refund", {"amount": 100}, "refund", 0.9, "t1")
    decision = ENGINE.decide(proposal, _snapshot(), _context(permissions=frozenset({"money.write"})))
    assert decision.disposition is Disposition.HUMAN_APPROVAL


def test_slot_not_free_denied() -> None:
    resource = uuid4()
    proposal = Proposal("booking.create", {"resource_id": resource, "window": _window(10, 11)}, "book", 0.9, "t1")
    # snapshot reports the resource free only for a non-overlapping window
    snapshot = _snapshot(free=frozenset({(resource, _window(12, 13))}))
    decision = ENGINE.decide(proposal, snapshot, _context())
    assert decision.disposition is Disposition.DENIED
    assert decision.reasons[0].code == "SLOT_NOT_FREE"


def test_invalid_arguments_denied() -> None:
    proposal = Proposal("booking.create", {"window": _window()}, "missing resource", 0.9, "t1")
    decision = ENGINE.decide(proposal, _snapshot(), _context())
    assert decision.disposition is Disposition.DENIED
    assert decision.reasons[0].code == "INVALID_ARGUMENTS"


def test_idempotency_key_deterministic() -> None:
    from spine.capabilities.registry import REGISTRY

    cap = REGISTRY["booking.create"]
    tenant = uuid4()
    args = {"resource_id": uuid4(), "window": _window()}
    k1 = derive_idempotency_key(cap, args, tenant)
    k2 = derive_idempotency_key(cap, args, tenant)
    assert k1 == k2
