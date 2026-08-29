"""Conversation agent turn engine (doc §7–9): uses our own LLM (via the
failover router) to produce the next turn, plus the server-side hallucination
gate — the agent text can never claim a confirmation the tool didn't actually
commit. This is the "we own the conversation" layer that de-Vapis the brain."""
import json
import re
import unicodedata
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from receptionist.application.dto import ToolResult, ToolStatus
from receptionist.conversation.tools.registry import TOOLS, per_call_limit
from receptionist.domain.languages import SUPPORTED_LANGUAGES
from receptionist.ports.canonical import LLMStreamEvent, LLMToolCall, LLMTurnRequest, LLMUsage
from receptionist.ports.llm import LLMProvider

ToolExecutor = Callable[[str, dict[str, Any]], Awaitable[Any]]

MAX_TOOL_ROUNDS = 5

ROMANIZED_CONFIRM_RE = re.compile(
    r"\b(confirm(ed|s|ing|ation)?|book(ed)?|reserv(ed)?|all set|all booked)\b",
    re.IGNORECASE,
)

# A direct negation of a confirmation term ("not book", "won't confirm",
# "can't reserve"). Stripped before matching so a reply that *denies* a booking
# is not mistaken for a confirmation claim. Intentionally tight: only a negator
# immediately before the confirm term (with an optional modal) is removed, so a
# real confirmation is unaffected.
_NEGATION_RE = re.compile(
    r"\b(?:not|never|no|without|can't|cannot|won't|don't|didn't|doesn't|haven't|"
    r"hasn't|wouldn't|shouldn't|couldn't|isn't|wasn't|aren't|weren't)\b"
    r"(?:\s+(?:able\s+to|going\s+to|gonna))?\s+"
    r"(?:confirm\w*|book\w*|reserv\w*|all\s+set|all\s+booked)",
    re.IGNORECASE,
)

_NATIVE_CONFIRM_TERMS: tuple[str, ...] = tuple(
    term for lang in SUPPORTED_LANGUAGES for term in lang.confirm_terms
)


_ZERO_WIDTH = "\u200b\u200c\u200d"


def _normalize(text: str) -> str:
    """NFKC-fold and strip zero-width ligature marks so look-alike confusables
    (e.g. a Devanagari term with an injected ZWSP) cannot bypass the detector."""
    return unicodedata.normalize("NFKC", text).translate(str.maketrans("", "", _ZERO_WIDTH))


def mentions_confirmation(text: str) -> bool:
    """True if `text` asserts a confirmation in any supported language — the
    shared entry point for the live guard and the eval scorer."""
    normalized = _normalize(text)
    normalized = _NEGATION_RE.sub("", normalized)
    if ROMANIZED_CONFIRM_RE.search(normalized):
        return True
    lowered = normalized.lower()
    return any(term in lowered for term in _NATIVE_CONFIRM_TERMS)


SAFE_FALLBACK = (
    "I'm sorry, I wasn't able to complete that. Let me check availability again "
    "and offer you the best options."
)


@dataclass(frozen=True)
class ToolResultView:
    tool_name: str
    status: str
    data: dict[str, Any] | None = None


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


def committed_confirmation_code(tool_results: list[ToolResultView]) -> str | None:
    """Return the committed booking's confirmation code, or None if no
    book_appointment committed. The code is server-derived (from the tool
    result's data), never fabricated from a bare client-supplied status."""
    for r in tool_results:
        if r.tool_name == "book_appointment" and r.status == "success":
            code = (r.data or {}).get("confirmation_code")
            if code:
                return str(code)
    return None


def authoritative_confirmation(code: str) -> str:
    """Server-authored confirmation built from the committed code, so the model
    can never speak a hallucinated confirmation code to the caller."""
    return f"Your appointment is confirmed. Your confirmation code is {code}."


def guard_reply(reply_text: str | None, tool_results: list[ToolResultView]) -> str | None:
    """Server-side confirmation gate (rule: never say confirmed without a
    committed transaction). A confirmation claim is passed through only when it
    carries the committed booking's server-derived confirmation code; otherwise
    the reply is replaced — regardless of prompt instructions, the server always
    wins."""
    if not reply_text:
        return reply_text
    if not mentions_confirmation(reply_text):
        return reply_text
    code = committed_confirmation_code(tool_results)
    if code is None:
        return SAFE_FALLBACK
    if code in reply_text:
        return reply_text
    return authoritative_confirmation(code)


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

    def stream_respond(self, *, system_policy: str, caller_turn: str,
                       history: list[dict[str, Any]] | None = None) -> AsyncIterator[LLMStreamEvent]:
        """Stream the LLM's reply tokens (no tool execution)."""
        return self._llm.stream_turn(LLMTurnRequest(
            system_policy=system_policy,
            caller_turn=caller_turn,
            tools=canonical_tools(),
            history=history or [],
        ))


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


def tool_result_view(tool_name: str, result: Any) -> ToolResultView:
    """Build a ToolResultView from an executed tool result, carrying its inner
    `data` (incl. confirmation_code) so the guard can enforce authoritative
    confirmations rather than trusting a bare status string."""
    inner: dict[str, Any] | None = None
    if hasattr(result, "model_dump"):
        dumped = result.model_dump(mode="json")
        if isinstance(dumped, dict):
            d = dumped.get("data")
            inner = d if isinstance(d, dict) else None
    elif isinstance(result, dict):
        d = result.get("data")
        inner = d if isinstance(d, dict) else result
    return ToolResultView(tool_name, _tool_status(result), data=inner)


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
    tool_call_counts: dict[str, int] = {}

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
            calls_so_far = tool_call_counts.get(tc.name, 0) + 1
            tool_call_counts[tc.name] = calls_so_far
            limit = per_call_limit(tc.name)
            if limit is not None and calls_so_far > limit:
                raw = ToolResult(status=ToolStatus.REJECTED, error_code="TOOL_CALL_LIMIT_EXCEEDED", caller_message_hint="I've already tried that tool too many times this call.")
            else:
                args = json.loads(tc.arguments) if tc.arguments else {}
                raw = await execute_tool(tc.name, args)
            results.append(tool_result_view(tc.name, raw))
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
