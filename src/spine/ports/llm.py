"""LLM port: canonical contract between the AI runtime and any LLM provider.

The AI runtime depends only on this protocol, never on a vendor SDK. A provider adapter
translates this canonical request/result to its own wire format. The LLM is a *sensor and
a mouth* — it emits text and tool calls, never authority.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class LLMToolCall:
    """A structured tool request the model emitted (to become a spine ``Proposal``)."""

    name: str
    arguments: str  # JSON string, parsed by the agent
    id: str = ""


@dataclass(frozen=True)
class LLMTurnRequest:
    system_policy: str
    history: list[dict[str, Any]]
    tools: list[dict[str, Any]]


@dataclass(frozen=True)
class LLMTurnResult:
    reply_text: str | None = None
    tool_calls: tuple[LLMToolCall, ...] = ()


class LLMProvider(Protocol):
    """A text→text / text→tool-call provider. Implemented by adapters (OpenAI, Gemini, …)."""

    async def complete_turn(self, request: LLMTurnRequest) -> LLMTurnResult:
        ...
