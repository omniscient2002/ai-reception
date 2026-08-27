"""Unit tests for the conversation service + strict tool executor (in-memory fakes)."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from frontoffice.application.conversation import ConversationService
from frontoffice.domain.caller import CallerResolution, CallerResolutionResult
from frontoffice.domain.escalation import EscalationReason
from frontoffice.domain.knowledge import KnowledgeItem, KnowledgeKind
from frontoffice.domain.session import ConversationState
from frontoffice.domain.tool import ToolRequest, ToolResult, ToolStatus
from frontoffice.infra.intent_classifier import classify
from frontoffice.infra.tool_executor import StrictToolExecutor
from frontoffice.tools import REGISTRY, booking_request_handler, knowledge_lookup_handler


class _Conversations:
    def __init__(self) -> None:
        self._sessions: dict = {}
        self.events: list = []

    async def load(self, session_id):
        return self._sessions.get(session_id)

    async def save(self, session) -> None:
        self._sessions[session.id] = session

    async def save_optimistic(self, session, expected_version) -> bool:
        existing = self._sessions.get(session.id)
        if existing is None or existing.version != expected_version:
            return False
        self._sessions[session.id] = session
        return True

    async def append_event(self, event) -> None:
        self.events.append(event)

    async def list_events(self, session_id):
        return [e for e in self.events if e.session_id == session_id]


class _Knowledge:
    def __init__(self, items: dict[tuple, str] | None = None) -> None:
        self._items = items or {}

    async def query(self, tenant_id, kind, key=None):
        out = []
        for (t, k, kk), v in self._items.items():
            if t == tenant_id and k == kind and (key is None or kk == key):
                out.append(KnowledgeItem(tenant_id, kind, kk, v))
        return out


class _Callers:
    def __init__(self, result: CallerResolutionResult) -> None:
        self._result = result

    async def resolve(self, tenant_id, identifier_kind, identifier):
        return self._result


def _registry():
    class R:
        def get(self, name):
            return REGISTRY.get(name)

    return R()


def _service(*, conversations=None, knowledge=None, callers=None, extra_handlers=None, threshold=0.7) -> ConversationService:
    conversations = conversations or _Conversations()
    knowledge = knowledge or _Knowledge()
    callers = callers or _Callers(CallerResolutionResult(CallerResolution.UNKNOWN))
    handlers: dict = {"business.lookup": knowledge_lookup_handler(knowledge)}
    if extra_handlers:
        handlers.update(extra_handlers)
    executor = StrictToolExecutor(_registry(), handlers)
    return ConversationService(
        conversations=conversations, knowledge=knowledge, callers=callers,
        classifier=classify, tools=_registry(), executor=executor,
        confidence_threshold=threshold,
    )


async def _started(service: ConversationService):
    tenant = uuid4()
    return await service.start(tenant, uuid4(), "voice"), tenant


# --- knowledge path ---

@pytest.mark.asyncio
async def test_faq_answered_from_tenant_knowledge() -> None:
    tenant = uuid4()
    knowledge = _Knowledge({(tenant, KnowledgeKind.HOURS, "weekday"): "We're open 9 to 5."})
    service = _service(knowledge=knowledge)
    session = await service.start(tenant, uuid4(), "voice")
    outcome = await service.handle_turn(tenant, session.id, "what are your hours?")
    assert "9 to 5" in outcome.reply_text
    assert outcome.state is ConversationState.CONFIRMING_RESULT


@pytest.mark.asyncio
async def test_missing_knowledge_never_invented() -> None:
    service = _service()  # empty knowledge
    session, tenant = await _started(service)
    outcome = await service.handle_turn(tenant, session.id, "what are your hours?")
    assert outcome.escalation is EscalationReason.TOOL_FAILURE
    assert "9 to 5" not in outcome.reply_text  # nothing fabricated
    assert outcome.state is ConversationState.COMPLETED


# --- hallucination gate (booking) ---

@pytest.mark.asyncio
async def test_booking_success_confirms_only_from_result() -> None:
    async def book(args):
        return ToolResult("booking.request", ToolStatus.SUCCEEDED, payload={"confirmation_code": "DM-123"})

    service = _service(extra_handlers={"booking.request": booking_request_handler(book)})
    session, tenant = await _started(service)
    outcome = await service.handle_turn(tenant, session.id, "I want to book an appointment with doctor-1 on 2026-09-01 at 10:00")
    assert outcome.tool_result is not None and outcome.tool_result.succeeded
    assert "DM-123" in outcome.reply_text
    assert outcome.state is ConversationState.CONFIRMING_RESULT


@pytest.mark.asyncio
async def test_booking_failure_never_claims_confirmation() -> None:
    async def book(args):
        return ToolResult("booking.request", ToolStatus.FAILED, error="slot taken")

    service = _service(extra_handlers={"booking.request": booking_request_handler(book)})
    session, tenant = await _started(service)
    outcome = await service.handle_turn(tenant, session.id, "I want to book an appointment with doctor-1 on 2026-09-01 at 10:00")
    assert outcome.escalation is EscalationReason.TOOL_FAILURE
    assert "confirmation" not in outcome.reply_text
    assert "confirmed" not in outcome.reply_text.lower().replace("wasn't", "")  # no positive confirmation


@pytest.mark.asyncio
async def test_booking_without_details_asks_for_info() -> None:
    service = _service(extra_handlers={"booking.request": booking_request_handler(lambda a: _ok())})
    session, tenant = await _started(service)
    outcome = await service.handle_turn(tenant, session.id, "I'd like to book an appointment")
    assert outcome.state is ConversationState.COLLECTING_INFORMATION


def _ok():
    async def _f(args):
        return ToolResult("booking.request", ToolStatus.SUCCEEDED, payload={"confirmation_code": "DM-1"})

    return _f()


# --- escalation gates ---

@pytest.mark.asyncio
async def test_complaint_escalates() -> None:
    service = _service()
    session, tenant = await _started(service)
    outcome = await service.handle_turn(tenant, session.id, "I want to file a complaint")
    assert outcome.escalation is EscalationReason.SENSITIVE_REQUEST
    assert outcome.state is ConversationState.COMPLETED


@pytest.mark.asyncio
async def test_payment_request_escalates_policy() -> None:
    service = _service()
    session, tenant = await _started(service)
    outcome = await service.handle_turn(tenant, session.id, "I want to pay my bill")
    assert outcome.escalation is EscalationReason.POLICY_RESTRICTION


@pytest.mark.asyncio
async def test_transfer_request_escalates() -> None:
    service = _service()
    session, tenant = await _started(service)
    outcome = await service.handle_turn(tenant, session.id, "let me talk to a human")
    assert outcome.escalation is EscalationReason.CALLER_REQUEST


# --- low confidence / repeated misunderstanding ---

@pytest.mark.asyncio
async def test_low_confidence_asks_then_escalates() -> None:
    service = _service()
    session, tenant = await _started(service)
    first = await service.handle_turn(tenant, session.id, "zzz qqqq mumble")
    assert first.state is ConversationState.UNDERSTANDING_INTENT
    second = await service.handle_turn(tenant, session.id, "wibble wobble florp")
    assert second.escalation is EscalationReason.REPEATED_MISUNDERSTANDING


@pytest.mark.asyncio
async def test_low_confidence_consequential_action_not_executed() -> None:
    """A consequential action (booking) is never executed below the confidence threshold."""
    calls: list[int] = []

    async def book(args):
        calls.append(1)
        return ToolResult("booking.request", ToolStatus.SUCCEEDED, payload={"confirmation_code": "DM-1"})

    service = _service(extra_handlers={"booking.request": booking_request_handler(book)})
    session, tenant = await _started(service)
    # "book" alone (no "appointment") scores just below the 0.7 threshold.
    outcome = await service.handle_turn(tenant, session.id, "book doctor-1 on 2026-09-01 at 10:00")
    assert outcome.tool_result is None
    assert calls == []  # no booking was attempted


# --- terminal guard ---

@pytest.mark.asyncio
async def test_terminal_session_returns_early() -> None:
    service = _service()
    session, tenant = await _started(service)
    await service.handle_turn(tenant, session.id, "let me talk to a human")  # escalates → completed
    again = await service.handle_turn(tenant, session.id, "hello?")
    assert "already ended" in again.reply_text


# --- strict tool executor ---

@pytest.mark.asyncio
async def test_executor_unknown_tool_denied() -> None:
    executor = StrictToolExecutor(_registry(), {})
    result = await executor.execute(ToolRequest("nope", {}, uuid4(), "t"), permissions=frozenset({"knowledge.read"}))
    assert result.status is ToolStatus.DENIED


@pytest.mark.asyncio
async def test_executor_unauthorized_denied() -> None:
    executor = StrictToolExecutor(_registry(), {"booking.request": booking_request_handler(lambda a: _ok())})
    result = await executor.execute(
        ToolRequest("booking.request", {"resource_id": "r", "window_start": "s", "window_end": "e"}, uuid4(), "t"),
        permissions=frozenset({"knowledge.read"}),  # missing booking.write
    )
    assert result.status is ToolStatus.DENIED


@pytest.mark.asyncio
async def test_executor_invalid_arguments() -> None:
    executor = StrictToolExecutor(_registry(), {})
    result = await executor.execute(
        ToolRequest("business.lookup", {"kind": "not-a-kind"}, uuid4(), "t"),
        permissions=frozenset({"knowledge.read"}),
    )
    assert result.status is ToolStatus.INVALID_ARGUMENTS


@pytest.mark.asyncio
async def test_executor_timeout() -> None:
    async def slow(request):
        await asyncio.sleep(60)
        return ToolResult("business.lookup", ToolStatus.SUCCEEDED)

    executor = StrictToolExecutor(_registry(), {"business.lookup": slow})
    result = await executor.execute(
        ToolRequest("business.lookup", {"kind": "hours"}, uuid4(), "t"),
        permissions=frozenset({"knowledge.read"}),
    )
    assert result.status is ToolStatus.TIMEOUT


@pytest.mark.asyncio
async def test_executor_unclassified_exception_is_unknown() -> None:
    async def boom(request):
        raise RuntimeError("db gone")

    executor = StrictToolExecutor(_registry(), {"business.lookup": boom})
    result = await executor.execute(
        ToolRequest("business.lookup", {"kind": "hours"}, uuid4(), "t"),
        permissions=frozenset({"knowledge.read"}),
    )
    assert result.status is ToolStatus.UNKNOWN  # never claimed success
