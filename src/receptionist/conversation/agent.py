"""Conversation agent turn engine (doc §7–9): uses our own LLM (via the
failover router) to produce the next turn, plus the server-side hallucination
gate — the agent text can never claim a confirmation the tool didn't actually
commit. This is the "we own the conversation" layer that de-Vapis the brain."""
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from receptionist.conversation.tools.registry import TOOLS
from receptionist.ports.canonical import LLMToolCall, LLMTurnRequest, LLMUsage
from receptionist.ports.llm import LLMProvider

ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[Any]]

MAX_TOOL_ROUNDS = 5

CONFIRM_RE = re.compile(
    r"\b(confirm(ed)?|book(ed)?|reserv(ed)?|all set|all booked)\b", re.IGNORECASE
)

SAFE_FALLBACK = (
    "I'm sorry, I wasn't able to complete that. Let me check availability again "
    "and offer you the best options."
)


@dataclass(frozen=True)
class ToolResultView:
    tool_name: str
    status: str


@dataclass(frozen=True)
class AgentResponse:
    reply_text: str | None
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    usage: LLMUsage | None = None


@dataclass(frozen=True)
class AgentTurn:
    reply_text: str | None
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    usage: LLMUsage | None = None
    guarded: bool = False


def canonical_tools() -> list[dict[str, Any]]:
    return [
        {"name": t.name, "description": t.description, "parameters": t.json_schema}
        for t in TOOLS
    ]


def guard_reply(reply_text: str | None, tool_results: list[ToolResultView]) -> str | None:
    """Server-side confirmation gate (rule: never say confirmed without a
    committed transaction). If the model text asserts a confirmation but the
    booking tool did not return success, the reply is replaced with a safe
    fallback — regardless of prompt instructions, the server always wins."""
    if not reply_text:
        return reply_text
    if not CONFIRM_RE.search(reply_text):
        return reply_text
    committed = any(
        r.tool_name == "book_appointment" and r.status == "success"
        for r in tool_results
    )
    if committed:
        return reply_text
    return SAFE_FALLBACK


def guard_tool_result(tool_name: str, result: dict[str, Any]) -> dict[str, Any]:
    """Tag a non-success booking tool result so downstream models cannot
    misrepresent it. Deterministic; lives in the live webhook path."""
    if tool_name == "book_appointment" and result.get("status") != "success":
        guarded = dict(result)
        guarded["must_not_claim_confirmed"] = True
        hint = str(result.get("caller_message_hint") or "")
        if "confirmed" not in hint.lower():
            guarded["caller_message_hint"] = (
                hint + (" " if hint else "") + "Do not tell the caller it is confirmed."
            ).strip()
        return guarded
    return result


class ConversationAgent:
    def __init__(self, llm: LLMProvider) -> None:
        self._llm = llm

    async def respond(self, *, system_policy: str, caller_turn: str,
                      history: list[dict[str, str]] | None = None) -> AgentResponse:
        result = await self._llm.complete_turn(LLMTurnRequest(
            system_policy=system_policy,
            caller_turn=caller_turn,
            tools=canonical_tools(),
            history=history or [],
        ))
        return AgentResponse(
            reply_text=result.reply_text, tool_calls=result.tool_calls, usage=result.usage,
        )

    async def respond_with_history(self, *, system_policy: str,
                                   history: list[dict[str, Any]]) -> AgentResponse:
        """Single LLM call over an explicit message list (used by the tool
        loop, which already includes the caller turn and tool messages)."""
        result = await self._llm.complete_turn(LLMTurnRequest(
            system_policy=system_policy,
            caller_turn="",
            tools=canonical_tools(),
            history=history,
        ))
        return AgentResponse(
            reply_text=result.reply_text, tool_calls=result.tool_calls, usage=result.usage,
        )


async def handle_turn(agent: ConversationAgent, *, system_policy: str, caller_turn: str,
                      history: list[dict[str, str]] | None = None,
                      tool_results: list[ToolResultView] | None = None) -> AgentTurn:
    """Run a turn and apply the confirmation guard server-side."""
    response = await agent.respond(system_policy=system_policy, caller_turn=caller_turn, history=history)
    original = response.reply_text
    guarded_reply = guard_reply(original, tool_results or [])
    return AgentTurn(
        reply_text=guarded_reply,
        tool_calls=response.tool_calls,
        usage=response.usage,
        guarded=(guarded_reply != original),
    )


def _tool_status(result: Any) -> str:
    status = getattr(result, "status", None)
    if status is not None and hasattr(status, "value"):
        return str(status.value)
    return str(result)


def _tool_result_dict(tool_name: str, result: Any) -> dict[str, Any]:
    if hasattr(result, "model_dump"):
        data = result.model_dump(mode="json")
    elif isinstance(result, dict):
        data = dict(result)
    else:
        data = {"result": str(result)}
    return guard_tool_result(tool_name, data)


async def run_turn(agent: ConversationAgent, *, system_policy: str, caller_turn: str,
                   history: list[dict[str, Any]] | None = None,
                   execute_tool: ToolExecutor | None = None,
                   ) -> tuple[AgentTurn, list[dict[str, Any]]]:
    """Run a turn with the tool loop: LLM -> execute tools -> feed results back
    -> LLM, until the model produces a spoken reply (or rounds are exhausted).
    Returns the guarded turn plus the full message history to persist."""
    messages: list[dict[str, Any]] = [dict(m) for m in (history or [])]
    messages.append({"role": "user", "content": caller_turn})

    results: list[ToolResultView] = []
    final_tool_calls: list[LLMToolCall] = []
    usage: LLMUsage | None = None
    reply_text: str | None = None

    for _ in range(MAX_TOOL_ROUNDS):
        res = await agent.respond_with_history(
            system_policy=system_policy, history=messages,
        )
        usage = res.usage
        if not res.tool_calls or execute_tool is None:
            reply_text = res.reply_text
            break
        final_tool_calls = res.tool_calls
        messages.append({
            "role": "assistant", "content": res.reply_text,
            "tool_calls": [
                {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                for tc in res.tool_calls
            ],
        })
        for tc in res.tool_calls:
            args = json.loads(tc.arguments) if tc.arguments else {}
            raw = await execute_tool(tc.name, args)
            results.append(ToolResultView(tc.name, _tool_status(raw)))
            messages.append({
                "role": "tool", "tool_call_id": tc.id, "name": tc.name,
                "content": json.dumps(_tool_result_dict(tc.name, raw), default=str),
            })

    guarded = guard_reply(reply_text, results)
    if reply_text:
        messages.append({"role": "assistant", "content": guarded})
    turn = AgentTurn(
        reply_text=guarded, tool_calls=final_tool_calls, usage=usage,
        guarded=(guarded != reply_text),
    )
    return turn, messages
