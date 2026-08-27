"""Authorization-forgery tests.

Prove a caller cannot grant itself permissions, tenant identity, or ``booking.write``:
permissions and trust are derived server-side from an ``AuthenticatedIdentity``, never
accepted from the caller.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from spine.application.booking import BookingService
from spine.capabilities.registry import REGISTRY, CapabilityResolver
from spine.domain.aggregate import AggregateRef
from spine.domain.time import TimeWindow
from spine.runtime.decision.authorization import AuthorizationService
from spine.runtime.decision.context import ActorContext, AuthenticatedIdentity, TrustLevel
from spine.runtime.decision.decision import Disposition
from spine.runtime.decision.engine import DecisionEngine
from spine.runtime.decision.preconditions import slot_free
from spine.runtime.decision.proposal import Proposal
from spine.runtime.decision.snapshot import StateSnapshot


def _identity(*, actor_id=None, actor_kind="ai_employee") -> AuthenticatedIdentity:
    return AuthenticatedIdentity(tenant_id=uuid4(), actor_id=actor_id or uuid4(), actor_kind=actor_kind)


def _snapshot() -> StateSnapshot:
    now = datetime.now(UTC)
    return StateSnapshot(captured_at=now, expires_at=now + timedelta(seconds=30),
                         aggregate_versions=frozenset(), policy_version=1)


def _proposal(resource_id, window) -> Proposal:
    return Proposal("booking.create", {"resource_id": resource_id, "window": window}, "book", 0.9, "t")


def _decision_engine() -> DecisionEngine:
    return DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})


def test_book_service_accepts_identity_not_actor_context() -> None:
    params = inspect.signature(BookingService.book).parameters
    assert "identity" in params
    assert "AuthenticatedIdentity" in str(params["identity"].annotation)
    assert "context" not in params


def test_book_service_does_not_accept_caller_snapshot() -> None:
    """The StateSnapshot is server-captured; a caller cannot inject one."""
    params = inspect.signature(BookingService.book).parameters
    assert "snapshot" not in params


def test_permissions_are_derived_not_injected() -> None:
    # RBAC grants booking.write only to a specific actor; everyone else gets nothing.
    privileged_actor = uuid4()
    granted = {privileged_actor: frozenset({"booking.write"})}
    authz = AuthorizationService(
        permission_lookup=lambda i: granted.get(i.actor_id, frozenset()),
        trust_lookup=lambda _: TrustLevel.IDENTIFIED,
    )
    assert authz.resolve(_identity(actor_id=privileged_actor)).permissions == frozenset({"booking.write"})
    assert authz.resolve(_identity()).permissions == frozenset()


def test_identity_without_role_is_denied() -> None:
    engine = _decision_engine()
    # nobody has booking.write → the derived context has no permissions → UNAUTHORIZED
    authz = AuthorizationService(lambda _: frozenset(), lambda _: TrustLevel.IDENTIFIED)
    identity = _identity()
    context: ActorContext = authz.resolve(identity)
    decision = engine.decide(_proposal(uuid4(), TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))), _snapshot(), context)
    assert decision.disposition is Disposition.DENIED
    assert decision.reasons[0].code == "UNAUTHORIZED"


def test_privileged_identity_is_authorized() -> None:
    engine = _decision_engine()
    privileged = uuid4()
    authz = AuthorizationService(
        lambda i: frozenset({"booking.write"}) if i.actor_id == privileged else frozenset(),
        lambda _: TrustLevel.IDENTIFIED,
    )
    identity = _identity(actor_id=privileged)
    resource = uuid4()
    window = TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))
    snapshot = StateSnapshot(captured_at=datetime.now(UTC), expires_at=datetime.now(UTC) + timedelta(seconds=30),
                             aggregate_versions=frozenset(), policy_version=1,
                             free_windows=frozenset({(resource, TimeWindow(datetime(2026, 8, 27, 9, tzinfo=UTC), datetime(2026, 8, 27, 12, tzinfo=UTC)))}))
    decision = engine.decide(_proposal(resource, window), snapshot, authz.resolve(identity))
    assert decision.disposition is Disposition.AUTOMATIC


def test_trust_is_derived_not_injected() -> None:
    authz = AuthorizationService(lambda _: frozenset(), lambda _: TrustLevel.HUMAN_ONLY)
    assert authz.resolve(_identity()).trust is TrustLevel.HUMAN_ONLY


def test_decision_is_deterministic() -> None:
    """Same (Proposal, Snapshot, Context) → same Decision *content* (pure, replayable)."""
    engine = _decision_engine()
    privileged = uuid4()
    authz = AuthorizationService(
        lambda i: frozenset({"booking.write"}) if i.actor_id == privileged else frozenset(),
        lambda _: TrustLevel.IDENTIFIED,
    )
    identity = _identity(actor_id=privileged)
    resource = uuid4()
    window = TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))
    snapshot = StateSnapshot(captured_at=datetime.now(UTC), expires_at=datetime.now(UTC) + timedelta(seconds=30),
                             aggregate_versions=frozenset({(AggregateRef("resource", resource), 0)}), policy_version=1,
                             free_windows=frozenset({(resource, TimeWindow(datetime(2026, 8, 27, 9, tzinfo=UTC), datetime(2026, 8, 27, 12, tzinfo=UTC)))}))
    proposal = _proposal(resource, window)
    context = authz.resolve(identity)
    first = engine.decide(proposal, snapshot, context)
    second = engine.decide(proposal, snapshot, context)
    assert first.fingerprint == second.fingerprint  # content is deterministic
    assert first.decision_id != second.decision_id  # each instance has its own identity


def test_fingerprint_detects_modified_decision() -> None:
    """Any change to a binding field changes the fingerprint (a substituted decision is detectable)."""
    engine = _decision_engine()
    privileged = uuid4()
    authz = AuthorizationService(lambda i: frozenset({"booking.write"}), lambda _: TrustLevel.IDENTIFIED)
    identity = _identity(actor_id=privileged)
    resource = uuid4()
    window = TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))
    snapshot = StateSnapshot(captured_at=datetime.now(UTC), expires_at=datetime.now(UTC) + timedelta(seconds=30),
                             aggregate_versions=frozenset({(AggregateRef("resource", resource), 0)}), policy_version=1)
    base = engine.decide(_proposal(resource, window), snapshot, authz.resolve(identity))

    # same content, different tenant → different fingerprint
    other_identity = AuthenticatedIdentity(tenant_id=uuid4(), actor_id=identity.actor_id, actor_kind="ai_employee")
    other = engine.decide(_proposal(resource, window), snapshot, authz.resolve(other_identity))
    assert base.fingerprint != other.fingerprint
