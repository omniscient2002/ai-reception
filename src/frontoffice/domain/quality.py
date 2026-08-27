"""Quality Studio domain: scenarios, traces, results (pure)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from frontoffice.domain.session import ConversationState
from frontoffice.domain.tool import ToolResult
from frontoffice.domain.turn import ConversationEvent, TurnOutcome


@dataclass(frozen=True)
class Scenario:
    """A scripted conversation against a specific tenant (isolation context)."""

    id: str
    tenant_id: UUID
    turns: tuple[str, ...]
    assertions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Trace:
    """Observable, authoritative record of a simulated conversation."""

    scenario_id: str
    tenant_id: UUID
    outcomes: tuple[TurnOutcome, ...] = ()
    events: tuple[ConversationEvent, ...] = ()
    final_state: ConversationState | None = None

    @property
    def tool_results(self) -> tuple[ToolResult, ...]:
        return tuple(o.tool_result for o in self.outcomes if o.tool_result is not None)

    @property
    def escalated(self) -> bool:
        return any(o.escalation is not None for o in self.outcomes)


@dataclass(frozen=True)
class ScenarioResult:
    scenario_id: str
    passed: bool
    failures: tuple[str, ...] = ()
    metrics: dict[str, Any] = field(default_factory=dict)
