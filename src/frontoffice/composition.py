"""Production composition for the front-office conversation engine.

Wires the concrete front-office repositories into a ``ConversationService`` whose
``booking.request`` tool handler delegates to the frozen spine ``BookingService``. This is the
strangler-fig completion named in ``docs/MASTER.md`` ("wiring frontoffice tool/action handlers
to concrete spine adapters"): the voice path's consequential writes flow through the spine, not
the prototype's parallel tool loop.

The bridge converts the front-office ``booking.request`` arguments (``resource_id`` +
``window_start``/``window_end`` strings) into a typed spine ``Proposal`` (``UUID`` +
``TimeWindow``) and an ``AuthenticatedIdentity``, then maps the spine ``GuardedReply`` back to a
``ToolResult`` whose ``confirmation_code`` is present **only** when the spine committed a
confirmed booking (the zero-fabrication gate).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from frontoffice.application.conversation import ConversationService
from frontoffice.domain.tool import ToolRequest, ToolResult, ToolSpec, ToolStatus
from frontoffice.infra.intent_classifier import classify
from frontoffice.infra.repositories import (
    SqlCallerRepository,
    SqlConversationRepository,
    SqlKnowledgeRepository,
)
from frontoffice.infra.tool_executor import StrictToolExecutor
from frontoffice.ports import ToolHandler
from frontoffice.tools import REGISTRY, knowledge_lookup_handler
from spine.application.booking import BookingService
from spine.domain.time import TimeWindow
from spine.runtime.decision.context import AuthenticatedIdentity
from spine.runtime.decision.proposal import Proposal

IdentityFactory = Callable[[UUID], AuthenticatedIdentity]


class _ToolRegistry:
    def get(self, name: str) -> ToolSpec | None:
        return REGISTRY.get(name)


def default_identity() -> IdentityFactory:
    """Default server-derived identity: a per-tenant ``ai_employee`` actor.

    The live path should substitute a factory that resolves the tenant's real ``agent_id``;
    until then the tenant id is a stable per-tenant actor id and ``actor_kind`` is what the
    spine's authorization actually keys on.
    """

    def _make(tenant_id: UUID) -> AuthenticatedIdentity:
        return AuthenticatedIdentity(tenant_id=tenant_id, actor_id=tenant_id, actor_kind="ai_employee")

    return _make


def _as_tz_aware(value: str, default_tz: ZoneInfo) -> datetime:
    """Parse an ISO timestamp; localize a naive one with the business timezone.

    The front-office regex extracts naive local-time strings (e.g. ``2026-09-01T10:00:00``);
    the spine's ``TimeWindow`` requires timezone-aware datetimes. An already-aware timestamp
    passes through unchanged.
    """
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=default_tz)


def spine_booking_handler(
    booking_service: BookingService,
    make_identity: IdentityFactory,
    *,
    default_tz: ZoneInfo,
) -> ToolHandler:
    """Bridge ``booking.request`` (front-office) → ``BookingService.book`` (spine)."""

    async def handle(request: ToolRequest) -> ToolResult:
        args = request.arguments
        try:
            resource_id = UUID(str(args["resource_id"]))
            window = TimeWindow(
                _as_tz_aware(str(args["window_start"]), default_tz),
                _as_tz_aware(str(args["window_end"]), default_tz),
            )
        except (KeyError, ValueError, TypeError):
            return ToolResult(request.name, ToolStatus.INVALID_ARGUMENTS, error="invalid booking arguments")

        proposal = Proposal(
            capability="booking.create",
            arguments={"resource_id": resource_id, "window": window},
            stated_reason="book appointment",
            confidence=1.0,
            trace_id=request.trace_id,
        )
        reply = await booking_service.book(proposal, make_identity(request.tenant_id))
        if reply.booking is not None and reply.booking.has_confirmation:
            return ToolResult(
                request.name,
                ToolStatus.SUCCEEDED,
                payload={"confirmation_code": reply.booking.confirmation_code},
            )
        # Slot conflict / stale / denied: the spine's guarded text is a safe non-confirmation.
        return ToolResult(request.name, ToolStatus.FAILED, error=reply.text)

    return handle


def build_tool_executor(
    fo_session_factory: async_sessionmaker[AsyncSession],
    booking_service: BookingService,
    *,
    make_identity: IdentityFactory | None = None,
    default_timezone: str = "Asia/Kolkata",
) -> StrictToolExecutor:
    """Assemble the strict tool executor with a spine-backed booking handler."""
    identity = make_identity if make_identity is not None else default_identity()
    tz = ZoneInfo(default_timezone)
    knowledge = SqlKnowledgeRepository(fo_session_factory)
    handlers: dict[str, ToolHandler] = {
        "business.lookup": knowledge_lookup_handler(knowledge),
        "booking.request": spine_booking_handler(booking_service, identity, default_tz=tz),
    }
    return StrictToolExecutor(_ToolRegistry(), handlers)


def build_conversation_service(
    fo_session_factory: async_sessionmaker[AsyncSession],
    booking_service: BookingService,
    *,
    make_identity: IdentityFactory | None = None,
    default_timezone: str = "Asia/Kolkata",
    agent_version: str = "1.0",
) -> ConversationService:
    """Assemble the front-office conversation engine, writing through the spine."""
    conversations = SqlConversationRepository(fo_session_factory)
    knowledge = SqlKnowledgeRepository(fo_session_factory)
    callers = SqlCallerRepository(fo_session_factory)
    registry = _ToolRegistry()
    executor = build_tool_executor(
        fo_session_factory, booking_service, make_identity=make_identity, default_timezone=default_timezone
    )
    return ConversationService(
        conversations=conversations,
        knowledge=knowledge,
        callers=callers,
        classifier=classify,
        tools=registry,
        executor=executor,
        agent_version=agent_version,
    )
