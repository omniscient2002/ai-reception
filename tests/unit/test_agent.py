import json

import pytest

from receptionist.application.dto import ToolResult, ToolStatus
from receptionist.conversation.agent import (
    ConversationAgent,
    ToolResultView,
    canonical_tools,
    guard_reply,
    guard_tool_result,
    handle_turn,
    run_turn,
)
from receptionist.ports.canonical import LLMToolCall, LLMTurnRequest, LLMTurnResult


class StubLLM:
    def __init__(self, result: LLMTurnResult) -> None:
        self._result = result
        self.calls: list[LLMTurnRequest] = []

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        self.calls.append(req)
        return self._result


def _result(reply: str | None = "Sure.", tool_calls: list[LLMToolCall] | None = None) -> LLMTurnResult:
    return LLMTurnResult(reply_text=reply, tool_calls=tool_calls or [])


# --- confirmation guard ---

def test_guard_replaces_confirm_without_success():
    assert guard_reply("Your appointment is confirmed!", []) is not None
    assert "confirmed" not in guard_reply("Your appointment is confirmed!", []).lower()


def test_guard_replaces_booked_without_success():
    out = guard_reply("You are all booked for tomorrow", [ToolResultView("book_appointment", "conflict")])
    assert out is not None and "booked" not in out.lower()


def test_guard_allows_confirm_with_success():
    reply = "Your appointment is confirmed! Code: SC-123"
    view = ToolResultView("book_appointment", "success", data={"confirmation_code": "SC-123"})
    assert guard_reply(reply, [view]) == reply


def test_guard_leaves_non_confirm_untouched():
    reply = "Let me check availability for you."
    assert guard_reply(reply, [ToolResultView("check_availability", "success")]) == reply


def test_guard_passes_none_through():
    assert guard_reply(None, []) is None


# --- canonical tools ---

def test_canonical_tools_has_nine_tools():
    tools = canonical_tools()
    assert len(tools) == 9
    names = {t["name"] for t in tools}
    assert "book_appointment" in names
    assert "check_availability" in names
    assert all("parameters" in t and "description" in t for t in tools)


# --- agent respond ---

@pytest.mark.asyncio
async def test_agent_respond_forwards_turn_and_tools():
    llm = StubLLM(_result(reply="Namaste!", tool_calls=[LLMToolCall("check_availability", "{}")]))
    agent = ConversationAgent(llm)
    response = await agent.respond(system_policy="be nice", caller_turn="book me")
    assert response.reply_text == "Namaste!"
    assert response.tool_calls[0].name == "check_availability"
    assert llm.calls[0].system_policy == "be nice"
    assert llm.calls[0].caller_turn == "book me"
    assert len(llm.calls[0].tools) == 9


# --- handle_turn + guard wiring ---

@pytest.mark.asyncio
async def test_handle_turn_guards_fabricated_confirmation():
    llm = StubLLM(_result(reply="Your appointment is confirmed!"))
    turn = await handle_turn(
        ConversationAgent(llm), system_policy="p", caller_turn="hi",
        tool_results=[ToolResultView("book_appointment", "rejected")],
    )
    assert turn.guarded is True
    assert "confirmed" not in (turn.reply_text or "").lower()


@pytest.mark.asyncio
async def test_handle_turn_leaves_legit_confirmation():
    llm = StubLLM(_result(reply="Confirmed! Code SC-1"))
    turn = await handle_turn(
        ConversationAgent(llm), system_policy="p", caller_turn="hi",
        tool_results=[ToolResultView("book_appointment", "success", data={"confirmation_code": "SC-1"})],
    )
    assert turn.guarded is False
    assert "confirmed" in (turn.reply_text or "").lower()


def test_guard_tool_result_tags_non_success_booking():
    out = guard_tool_result("book_appointment", {"status": "conflict", "error_code": "SLOT_CONFLICT"})
    assert out["must_not_claim_confirmed"] is True
    assert "confirmed" in out["caller_message_hint"].lower()


def test_guard_tool_result_leaves_success_untouched():
    out = guard_tool_result("book_appointment", {"status": "success"})
    assert "must_not_claim_confirmed" not in out


def test_guard_tool_result_ignores_other_tools():
    out = guard_tool_result("check_availability", {"status": "rejected"})
    assert "must_not_claim_confirmed" not in out


# --- run_turn tool loop ---

class ScriptedLLM:
    def __init__(self, results: list[LLMTurnResult]) -> None:
        self._results = list(results)
        self.calls: list[LLMTurnRequest] = []

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        self.calls.append(req)
        return self._results.pop(0)


@pytest.mark.asyncio
async def test_run_turn_executes_tool_then_replies():
    llm = ScriptedLLM([
        LLMTurnResult(reply_text=None, tool_calls=[LLMToolCall(
            name="check_availability", arguments=json.dumps({"preferred_date": "2026-08-22"}), id="c1")]),
        LLMTurnResult(reply_text="We have 10am available.", tool_calls=[]),
    ])
    agent = ConversationAgent(llm)
    executed: list[tuple[str, dict]] = []

    async def execute_tool(name: str, args: dict) -> ToolResult:
        executed.append((name, args))
        return ToolResult(status=ToolStatus.SUCCESS, data={"offers": []})

    turn, messages = await run_turn(
        agent, system_policy="p", caller_turn="book tomorrow", execute_tool=execute_tool,
    )

    assert turn.reply_text == "We have 10am available."
    assert executed == [("check_availability", {"preferred_date": "2026-08-22"})]
    assert [m["role"] for m in messages] == ["user", "assistant", "tool", "assistant"]
    assert llm.calls[1].history[1]["tool_calls"][0]["name"] == "check_availability"


@pytest.mark.asyncio
async def test_run_turn_guards_confirmation_without_booking_success():
    llm = ScriptedLLM([
        LLMTurnResult(reply_text=None, tool_calls=[LLMToolCall(
            name="book_appointment", arguments=json.dumps({}), id="c1")]),
        LLMTurnResult(reply_text="Your appointment is confirmed!", tool_calls=[]),
    ])
    agent = ConversationAgent(llm)

    async def execute_tool(name: str, args: dict) -> ToolResult:
        return ToolResult(status=ToolStatus.REJECTED, error_code="SLOT_HOLD_EXPIRED")

    turn, _ = await run_turn(
        agent, system_policy="p", caller_turn="book it", execute_tool=execute_tool,
    )

    assert turn.guarded is True
    assert "confirmed" not in (turn.reply_text or "").lower()
