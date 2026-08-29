"""Production composition for the spine write path.

Wires the concrete Postgres/SQLAlchemy implementations into a ``BookingService`` — the same
assembly the spine tests construct inline. This module is the *only* place adapters are wired
to services (dependency-direction rule): nothing else imports the concrete infra types together.

Reference wiring (mirrors ``tests/spine/test_end_to_end.py``):

    repository       = SqlBookingRepository(session_factory)
    decision_engine  = DecisionEngine(CapabilityResolver(REGISTRY), preconditions={"slot_free": slot_free})
    execution_engine = ExecutionEngine(repository, PostgresClaimStore(session_factory))
    BookingService(decision_engine, execution_engine, authorization, SqlSnapshotProvider(...), resolver, repository)
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spine.application.booking import BookingService
from spine.capabilities.registry import REGISTRY, CapabilityResolver
from spine.infra.claims import PostgresClaimStore
from spine.infra.repositories import SqlBookingRepository
from spine.infra.snapshot import SqlSnapshotProvider
from spine.runtime.decision.authorization import AuthorizationService
from spine.runtime.decision.context import AuthenticatedIdentity, TrustLevel
from spine.runtime.decision.engine import DecisionEngine
from spine.runtime.decision.preconditions import slot_free
from spine.runtime.execution.claim import ClaimStore
from spine.runtime.execution.engine import ExecutionEngine


def default_authorization() -> AuthorizationService:
    """Server-side RBAC: an ``ai_employee`` may write bookings; nothing else may.

    Permissions and trust are derived server-side from the identity (never from caller
    input). The voice path resolves the tenant/agent server-side before calling the spine.
    """

    def permissions(identity: AuthenticatedIdentity) -> frozenset[str]:
        if identity.actor_kind == "ai_employee":
            return frozenset({"booking.write"})
        return frozenset()

    return AuthorizationService(permissions, lambda _: TrustLevel.IDENTIFIED)


def build_booking_service(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    authorization: AuthorizationService | None = None,
    claims: ClaimStore | None = None,
    owner: str = "receptionist-api",
    now: Callable[[], datetime] | None = None,
) -> BookingService:
    """Assemble the spine booking write path from Postgres-backed implementations.

    ``claims`` defaults to a Postgres-backed claim store (cross-process fencing); tests or a
    single-process deployment may substitute ``InMemoryClaimStore``. ``owner`` identifies this
    process for the execution lease.
    """
    repository = SqlBookingRepository(session_factory)
    resolver = CapabilityResolver(REGISTRY)
    decision_engine = DecisionEngine(resolver, preconditions={"slot_free": slot_free})
    execution_engine = ExecutionEngine(
        repository,
        claims if claims is not None else PostgresClaimStore(session_factory),
        owner=owner,
        now=now,
    )
    return BookingService(
        decision_engine,
        execution_engine,
        authorization if authorization is not None else default_authorization(),
        SqlSnapshotProvider(session_factory, now=now),
        resolver,
        repository,
    )
