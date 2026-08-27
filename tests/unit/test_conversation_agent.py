"""Tests for the ConversationAgent (with a fake LLM — no real provider)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from spine.domain.time import TimeWindow
from spine.intelligence.agent import ConversationAgent
from spine.intelligence.normalize import normalize_booking_create
from spine.ports.llm import LLMToolCall, LLMTurnResult


class FakeLLM:
    def __init__(self, result: LLMTurnResult) -> None:
        self._result = result
        self.requests = []

    async def complete_turn(self, request):
        self.requests.append(request)
        return self._result


def _agent(llm) -> ConversationAgent:
    return ConversationAgent(llm, manifest=[], system_policy="You are a receptionist.",
                             normalizers={"booking.create": normalize_booking_create})


@pytest.mark.asyncio
async def test_agent_produces_typed_proposal() -> None:
    resource = uuid4()
    window = TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))
    args = json.dumps({"resource_id": str(resource), "window": {"start": window.start.isoformat(), "end": window.end.isoformat()}})
    llm = FakeLLM(LLMTurnResult(tool_calls=(LLMToolCall(name="booking.create", arguments=args),)))

    turn = await _agent(llm).turn("book me tomorrow at 10")

    assert turn.proposal is not None
    assert turn.proposal.capability == "booking.create"
    assert turn.proposal.arguments["resource_id"] == resource
    assert turn.proposal.arguments["window"] == window


@pytest.mark.asyncio
async def test_agent_produces_reply_without_tool() -> None:
    llm = FakeLLM(LLMTurnResult(reply_text="We close at 6pm."))
    turn = await _agent(llm).turn("what are your hours?")
    assert turn.proposal is None
    assert turn.reply_text == "We close at 6pm."


@pytest.mark.asyncio
async def test_agent_handles_malformed_arguments() -> None:
    llm = FakeLLM(LLMTurnResult(tool_calls=(LLMToolCall(name="booking.create", arguments="not-json"),)))
    turn = await _agent(llm).turn("book something")
    assert turn.proposal is not None
    assert turn.proposal.arguments == {}  # malformed → empty; the spine will deny


@pytest.mark.asyncio
async def test_agent_unknown_capability_left_untyped() -> None:
    llm = FakeLLM(LLMTurnResult(tool_calls=(LLMToolCall(name="some.unknown", arguments='{"x": 1}'),)))
    turn = await _agent(llm).turn("do something")
    assert turn.proposal is not None
    assert turn.proposal.arguments == {"x": 1}  # no normalizer → raw dict, spine rejects later
