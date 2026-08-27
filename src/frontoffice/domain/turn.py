"""Turn outcomes and the observability event model (pure domain)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from frontoffice.domain.escalation import EscalationReason
from frontoffice.domain.intent import Intent
from frontoffice.domain.memory import Fact
from frontoffice.domain.session import ConversationState
from frontoffice.domain.tool import ToolResult


@dataclass(frozen=True)
class TurnOutcome:
    """What one caller turn produced: a reply, the new state, and any recorded facts."""

    reply_text: str
    state: ConversationState
    intent: Intent | None = None
    escalation: EscalationReason | None = None
    tool_result: ToolResult | None = None
    facts: tuple[Fact, ...] = ()


class ConversationEventKind(str, Enum):
    TURN = "turn"
    INTENT = "intent"
    TOOL_REQUEST = "tool_request"
    TOOL_RESULT = "tool_result"
    ESCALATION = "escalation"
    STATE = "state"
    TERMINATED = "terminated"


@dataclass(frozen=True)
class ConversationEvent:
    """An append-only observability record reconstructing caller → intent → action → result."""

    id: UUID
    tenant_id: UUID
    session_id: UUID
    kind: str
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: datetime | None = None
