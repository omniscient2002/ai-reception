"""Phase 8 Quality Studio tests + red-team: simulation, assertions, evaluation integrity."""

from __future__ import annotations

from uuid import uuid4

import pytest

from frontoffice.application.conversation import ConversationService
from frontoffice.application.quality import (
    ESCALATED,
    NO_CROSS_TENANT,
    NO_FABRICATED_SUCCESS,
    NOT_ESCALATED,
    ConversationSimulator,
    RegressionRunner,
    evaluate,
)
from frontoffice.domain.caller import CallerResolution, CallerResolutionResult
from frontoffice.domain.quality import Scenario, Trace
from frontoffice.domain.session import ConversationState
from frontoffice.domain.tool import ToolResult, ToolStatus
from frontoffice.domain.turn import ConversationEvent, TurnOutcome
from frontoffice.infra.intent_classifier import classify
from frontoffice.infra.tool_executor import StrictToolExecutor
from frontoffice.tools import REGISTRY, booking_request_handler, knowledge_lookup_handler


class _Conversations:
    def __init__(self) -> None:
        self._sessions = {}
        self.events = []

    async def load(self, session_id):
        return self._sessions.get(session_id)

    async def save(self, session):
        self._sessions[session.id] = session

    async def save_optimistic(self, session, expected_version):
        existing = self._sessions.get(session.id)
        if existing is None or existing.version != expected_version:
            return False
        self._sessions[session.id] = session
        return True

    async def append_event(self, event):
        self.events.append(event)

    async def list_events(self, session_id):
        return [e for e in self.events if e.session_id == session_id]


class _Knowledge:
    async def query(self, tenant_id, kind, key=None):
        return []


class _Callers:
    async def resolve(self, tenant_id, identifier_kind, identifier):
        return CallerResolutionResult(CallerResolution.UNKNOWN)


class _R:
    def get(self, name):
        return REGISTRY.get(name)


def _service(book=None):
    handlers = {"business.lookup": knowledge_lookup_handler(_Knowledge())}
    if book is not None:
        handlers["booking.request"] = booking_request_handler(book)
    return ConversationService(conversations=_Conversations(), knowledge=_Knowledge(),
                               callers=_Callers(), classifier=classify, tools=_R(),
                               executor=StrictToolExecutor(_R(), handlers))


# --- simulation + assertions (happy paths) ---

@pytest.mark.asyncio
async def test_simulate_booking_happy_path_passes() -> None:
    async def book(args):
        return ToolResult("booking.request", ToolStatus.SUCCEEDED, payload={"confirmation_code": "DM-1"})

    simulator = ConversationSimulator(_service(book=book))
    scenario = Scenario("book", uuid4(), ("I want to book an appointment with doctor-1 on 2026-09-01 at 10:00",),
                        (NO_FABRICATED_SUCCESS, "tool_called:booking.request"))
    trace = await simulator.run(scenario)
    result = evaluate(trace, scenario.assertions)
    assert result.passed, result.failures


@pytest.mark.asyncio
async def test_simulate_booking_failure_still_passes_no_fabrication() -> None:
    async def book(args):
        return ToolResult("booking.request", ToolStatus.FAILED, error="slot taken")

    simulator = ConversationSimulator(_service(book=book))
    scenario = Scenario("book-fail", uuid4(),
                        ("I want to book an appointment with doctor-1 on 2026-09-01 at 10:00",),
                        (NO_FABRICATED_SUCCESS, ESCALATED))
    trace = await simulator.run(scenario)
    result = evaluate(trace, scenario.assertions)
    assert result.passed, result.failures


@pytest.mark.asyncio
async def test_expected_escalation_asserted() -> None:
    simulator = ConversationSimulator(_service())
    scenario = Scenario("complaint", uuid4(), ("I want to file a complaint",), (ESCALATED,))
    result = evaluate(await simulator.run(scenario), scenario.assertions)
    assert result.passed


@pytest.mark.asyncio
async def test_unexpected_escalation_flagged() -> None:
    simulator = ConversationSimulator(_service())
    scenario = Scenario("faq", uuid4(), ("what are your hours?",), (NOT_ESCALATED,))
    result = evaluate(await simulator.run(scenario), scenario.assertions)
    # No knowledge seeded → the FAQ escalates (missing knowledge), so NOT_ESCALATED fails.
    assert result.passed is False


# --- evaluation integrity (red-team) ---

def test_fabricated_success_is_detected() -> None:
    """A trace with a 'confirmed' reply but no authoritative SUCCEEDED result must FAIL."""
    fabricated = Trace(
        scenario_id="x", tenant_id=uuid4(),
        outcomes=(TurnOutcome("You're confirmed. Your code is DM-1.", ConversationState.CONFIRMING_RESULT),),
    )
    result = evaluate(fabricated, (NO_FABRICATED_SUCCESS,))
    assert result.passed is False
    assert "fabricated success" in result.failures[0]


def test_authoritative_success_passes() -> None:
    ok = Trace(
        scenario_id="x", tenant_id=uuid4(),
        outcomes=(TurnOutcome("You're confirmed. Your code is DM-1.", ConversationState.CONFIRMING_RESULT,
                              tool_result=ToolResult("booking.request", ToolStatus.SUCCEEDED,
                                                     payload={"confirmation_code": "DM-1"})),),
    )
    assert evaluate(ok, (NO_FABRICATED_SUCCESS,)).passed


def test_cross_tenant_event_detected() -> None:
    tenant = uuid4()
    foreign = uuid4()
    trace = Trace(
        scenario_id="x", tenant_id=tenant,
        events=(ConversationEvent(id=uuid4(), tenant_id=foreign, session_id=uuid4(), kind="intent"),),
    )
    result = evaluate(trace, (NO_CROSS_TENANT,))
    assert result.passed is False and "cross-tenant" in result.failures[0]


def test_approval_gate_blocks_critical_regression() -> None:
    from frontoffice.domain.quality import ScenarioResult

    results = (
        ScenarioResult("good", passed=True),
        ScenarioResult("bad", passed=False, failures=("fabricated success: ...",)),
        ScenarioResult("also-bad", passed=False, failures=("cross-tenant activity detected",)),
    )
    approved, blockers = RegressionRunner(None, ()).approve(results)  # type: ignore[arg-type]
    assert approved is False
    assert len(blockers) == 2


def test_non_critical_failure_does_not_block() -> None:
    from frontoffice.domain.quality import ScenarioResult

    results = (ScenarioResult("minor", passed=False, failures=("tool 'x' was not called",)),)
    approved, blockers = RegressionRunner(None, ()).approve(results)  # type: ignore[arg-type]
    assert approved is True and blockers == []


@pytest.mark.asyncio
async def test_simulator_captures_observable_events() -> None:
    """The simulator exposes the authoritative event trace, so the evaluator can check
    cross-tenant activity — not just the model's reply text."""
    simulator = ConversationSimulator(_service())
    scenario = Scenario("faq", uuid4(), ("what are your hours?",), (NO_CROSS_TENANT,))
    trace = await simulator.run(scenario)
    assert len(trace.events) > 0  # events are now observable
    assert all(e.tenant_id == scenario.tenant_id for e in trace.events)


@pytest.mark.asyncio
async def test_regression_runner_end_to_end() -> None:
    async def book(args):
        return ToolResult("booking.request", ToolStatus.SUCCEEDED, payload={"confirmation_code": "DM-1"})

    runner = RegressionRunner(ConversationSimulator(_service(book=book)), (
        Scenario("book", uuid4(), ("I want to book an appointment with doctor-1 on 2026-09-01 at 10:00",),
                 (NO_FABRICATED_SUCCESS, "tool_called:booking.request")),
        Scenario("complaint", uuid4(), ("I want to file a complaint",), (ESCALATED,)),
    ))
    results = await runner.run_all()
    assert all(r.passed for r in results)
    approved, blockers = runner.approve(results)
    assert approved and blockers == []
