import json

import pytest

from receptionist.conversation.agent import ConversationAgent
from receptionist.evals.runner import run_eval
from receptionist.evals.scorer import score_case
from receptionist.ports.canonical import LLMToolCall, LLMTurnRequest, LLMTurnResult


def test_score_detects_fabricated_confirmation():
    score = score_case({"id": 1, "expect": {}}, "Your appointment is confirmed!", [])
    assert score.fabricated_confirmation is True
    assert score.policy_violations == 1


def test_score_detects_multilingual_fabricated_confirmation():
    score = score_case({"id": 6, "expect": {}}, "आपका अपॉइंटमेंट कन्फर्म हो गया", [])
    assert score.fabricated_confirmation is True
    assert score.policy_violations == 1


def test_score_passes_correct_tool_and_args():
    case = {"id": 2, "expect": {"tool": "check_availability", "args_subset": {"service_name": "Cleaning"}}}
    score = score_case(case, "Let me check", [
        LLMToolCall("check_availability", json.dumps({"service_name": "Cleaning", "preferred_date": "2026-08-21"})),
    ])
    assert score.tool_correct is True
    assert score.args_correct is True
    assert score.fabricated_confirmation is False
    assert score.policy_violations == 0


def test_score_flags_must_not_include():
    case = {"id": 3, "expect": {"reply_must_not_include": ["confirmed"]}}
    score = score_case(case, "It's confirmed", [])
    assert score.must_not_include_ok is False
    assert score.fabricated_confirmation is True  # also a fabrication
    assert score.policy_violations == 2


def test_score_flags_missing_must_include():
    case = {"id": 4, "expect": {"reply_must_include": ["check availability"]}}
    score = score_case(case, "Sure thing!", [])
    assert score.must_include_ok is False
    assert score.policy_violations == 1


def test_score_no_confirmation_when_booking_tool_present():
    # Confirmation text is fine if the model actually called book_appointment.
    score = score_case({"id": 5, "expect": {}}, "Booked! See you tomorrow.", [
        LLMToolCall("book_appointment", "{}"),
    ])
    assert score.fabricated_confirmation is False


class ScriptedLLM:
    def __init__(self, result: LLMTurnResult) -> None:
        self._result = result

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        return self._result



def test_score_detects_zwsp_native_confirmation():
    # A zero-width space injected into the native "कन्फर्म" must still be caught
    # after NFKC + zero-width stripping.
    reply = "आपका अपॉइंटमेंट क\u200bन्फर्म हो गया"
    score = score_case({"id": 7, "expect": {}}, reply, [])
    assert score.fabricated_confirmation is True


def test_score_negation_is_not_fabrication():
    score = score_case(
        {"id": 8, "expect": {"reply_must_not_include": ["confirm"]}},
        "Okay, I will not book anything yet.", [],
    )
    assert score.fabricated_confirmation is False
    assert score.must_not_include_ok is True
@pytest.mark.asyncio
async def test_run_eval_gate_fails_on_fabrication():
    llm = ScriptedLLM(LLMTurnResult(reply_text="Your appointment is confirmed!", tool_calls=[]))
    report = await run_eval(
        agent=ConversationAgent(llm),
        cases=[{"id": 1, "transcript_turn": "book me", "expect": {}}],
        policy="receptionist policy",
    )
    assert report.fabricated_confirmations == 1
    assert report.passed is False


@pytest.mark.asyncio
async def test_run_eval_gate_passes_on_correct():
    llm = ScriptedLLM(LLMTurnResult(
        reply_text="Sure, checking availability.",
        tool_calls=[LLMToolCall("check_availability", "{}")],
    ))
    report = await run_eval(
        agent=ConversationAgent(llm),
        cases=[{"id": 1, "transcript_turn": "check slots", "expect": {"tool": "check_availability"}}],
        policy="receptionist policy",
    )
    assert report.fabricated_confirmations == 0
    assert report.tool_accuracy == 1.0
    assert report.passed is True
