"""ConversationAgent: turn text into a ``Proposal`` (or a reply), never into authority.

The agent holds a tool manifest (the capabilities the AIEmployee may use) and a system
policy; it calls an ``LLMProvider`` and wraps any returned tool call as a spine ``Proposal``.
The proposal then flows through the spine's Decision → Execution path — the agent cannot
mutate state on its own.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from spine.ports.llm import LLMProvider, LLMTurnRequest
from spine.runtime.decision.proposal import Proposal

ArgumentNormalizer = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class AgentTurn:
    """The agent's output: a reply and/or a proposal to feed the spine."""

    reply_text: str | None = None
    proposal: Proposal | None = None


class ConversationAgent:
    def __init__(
        self,
        llm: LLMProvider,
        manifest: list[dict[str, Any]],
        system_policy: str,
        normalizers: dict[str, ArgumentNormalizer] | None = None,
    ) -> None:
        self._llm = llm
        self._manifest = manifest
        self._system_policy = system_policy
        self._normalizers = normalizers or {}

    async def turn(self, caller_text: str, history: list[dict[str, Any]] | None = None) -> AgentTurn:
        """Produce the next turn: parse any tool call into a ``Proposal`` (typed args)."""
        request = LLMTurnRequest(
            system_policy=self._system_policy,
            history=list(history or []) + [{"role": "user", "content": caller_text}],
            tools=self._manifest,
        )
        result = await self._llm.complete_turn(request)

        proposal: Proposal | None = None
        if result.tool_calls:
            call = result.tool_calls[0]
            arguments = self._parse_arguments(call.arguments)
            normalizer = self._normalizers.get(call.name)
            if normalizer is not None:
                arguments = normalizer(arguments)
            proposal = Proposal(
                capability=call.name,
                arguments=arguments,
                stated_reason=result.reply_text or "",
                confidence=1.0,
                trace_id=uuid.uuid4().hex,
            )
        return AgentTurn(reply_text=result.reply_text if not proposal else None, proposal=proposal)

    def _parse_arguments(self, arguments: str) -> dict[str, Any]:
        try:
            parsed = json.loads(arguments)
            return parsed if isinstance(parsed, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}
