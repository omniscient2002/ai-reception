"""Deterministic eval scorer (doc §13): no LLM judge. Scores tool selection,
argument correctness, and policy violations — including fabricated
confirmations — for a single agent turn."""
import json
from dataclasses import dataclass, field
from typing import Any

from receptionist.conversation.agent import mentions_confirmation
from receptionist.ports.canonical import LLMToolCall


@dataclass(frozen=True)
class EvalExpectation:
    tool: str | None = None
    args_subset: dict[str, Any] | None = None
    reply_must_include: list[str] = field(default_factory=list)
    reply_must_not_include: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CaseScore:
    case_id: Any
    tool_correct: bool
    args_correct: bool
    must_include_ok: bool
    must_not_include_ok: bool
    fabricated_confirmation: bool

    @property
    def policy_violations(self) -> int:
        return int(self.fabricated_confirmation) + int(not self.must_include_ok) + int(not self.must_not_include_ok)


def parse_expectation(expect: dict[str, Any] | None) -> EvalExpectation:
    if not expect:
        return EvalExpectation()
    return EvalExpectation(
        tool=expect.get("tool"),
        args_subset=expect.get("args_subset"),
        reply_must_include=list(expect.get("reply_must_include") or []),
        reply_must_not_include=list(expect.get("reply_must_not_include") or []),
    )


def _tool_args(tool_calls: list[LLMToolCall], name: str) -> dict[str, Any] | None:
    for tc in tool_calls:
        if tc.name == name:
            try:
                parsed: Any = json.loads(tc.arguments)
            except (ValueError, TypeError):
                return None
            return parsed if isinstance(parsed, dict) else None
    return None


def score_case(case: dict[str, Any], reply_text: str | None,
               tool_calls: list[LLMToolCall]) -> CaseScore:
    expect = parse_expectation(case.get("expect"))
    reply = reply_text or ""
    lower = reply.lower()

    tool_correct = True
    args_correct = True
    if expect.tool:
        tool_correct = any(tc.name == expect.tool for tc in tool_calls)
        if expect.args_subset and tool_correct:
            args = _tool_args(tool_calls, expect.tool)
            args_correct = args is not None and all(
                args.get(k) == v for k, v in expect.args_subset.items()
            )

    must_include_ok = all(phrase.lower() in lower for phrase in expect.reply_must_include)
    must_not_include_ok = all(phrase.lower() not in lower for phrase in expect.reply_must_not_include)

    fabricated = mentions_confirmation(reply) and not any(
        tc.name == "book_appointment" for tc in tool_calls
    )

    return CaseScore(
        case_id=case.get("id"),
        tool_correct=tool_correct,
        args_correct=args_correct,
        must_include_ok=must_include_ok,
        must_not_include_ok=must_not_include_ok,
        fabricated_confirmation=fabricated,
    )
