"""Conversation state machine (pure domain).

Explicit states with an explicit, closed transition table. Any transition not listed is
impossible — the engine rejects it rather than drifting. Terminal states cannot be left.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from uuid import UUID

from frontoffice.domain.caller import Caller
from frontoffice.domain.errors import IllegalTransition
from frontoffice.domain.memory import ConversationMemory


class ConversationState(str, Enum):
    INITIALIZING = "INITIALIZING"
    GREETING = "GREETING"
    IDENTIFYING = "IDENTIFYING"
    UNDERSTANDING_INTENT = "UNDERSTANDING_INTENT"
    COLLECTING_INFORMATION = "COLLECTING_INFORMATION"
    EXECUTING_ACTION = "EXECUTING_ACTION"
    CONFIRMING_RESULT = "CONFIRMING_RESULT"
    TRANSFERRING = "TRANSFERRING"
    ESCALATING = "ESCALATING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


_TRANSITIONS: dict[ConversationState, frozenset[ConversationState]] = {
    ConversationState.INITIALIZING: frozenset({ConversationState.GREETING, ConversationState.FAILED}),
    ConversationState.GREETING: frozenset({
        ConversationState.IDENTIFYING,
        ConversationState.UNDERSTANDING_INTENT,
        ConversationState.ESCALATING,
        ConversationState.FAILED,
    }),
    ConversationState.IDENTIFYING: frozenset({
        ConversationState.UNDERSTANDING_INTENT,
        ConversationState.ESCALATING,
        ConversationState.FAILED,
    }),
    ConversationState.UNDERSTANDING_INTENT: frozenset({
        ConversationState.COLLECTING_INFORMATION,
        ConversationState.EXECUTING_ACTION,
        ConversationState.CONFIRMING_RESULT,
        ConversationState.TRANSFERRING,
        ConversationState.ESCALATING,
        ConversationState.COMPLETED,
        ConversationState.FAILED,
    }),
    ConversationState.COLLECTING_INFORMATION: frozenset({
        ConversationState.EXECUTING_ACTION,
        ConversationState.UNDERSTANDING_INTENT,
        ConversationState.ESCALATING,
        ConversationState.FAILED,
    }),
    ConversationState.EXECUTING_ACTION: frozenset({
        ConversationState.CONFIRMING_RESULT,
        ConversationState.COLLECTING_INFORMATION,
        ConversationState.ESCALATING,
        ConversationState.FAILED,
    }),
    ConversationState.CONFIRMING_RESULT: frozenset({
        ConversationState.UNDERSTANDING_INTENT,
        ConversationState.COMPLETED,
        ConversationState.TRANSFERRING,
        ConversationState.ESCALATING,
        ConversationState.FAILED,
    }),
    ConversationState.TRANSFERRING: frozenset({ConversationState.COMPLETED, ConversationState.FAILED}),
    ConversationState.ESCALATING: frozenset({ConversationState.COMPLETED, ConversationState.FAILED}),
    ConversationState.COMPLETED: frozenset(),
    ConversationState.FAILED: frozenset(),
}

_TERMINAL = frozenset({ConversationState.COMPLETED, ConversationState.FAILED})


def legal_transitions(state: ConversationState) -> frozenset[ConversationState]:
    return _TRANSITIONS[state]


@dataclass(frozen=True)
class ConversationSession:
    """A durable conversation session (immutable value object).

    ``version`` is the optimistic-concurrency token: every transition bumps it, so a stale
    writer (a turn that raced another) can be detected and rejected rather than silently
    overwriting newer state.
    """

    id: UUID
    tenant_id: UUID
    business_id: UUID | None
    channel: str
    state: ConversationState
    agent_version: str
    version: int = 0
    caller: Caller | None = None
    memory: ConversationMemory = field(default_factory=ConversationMemory)
    termination_reason: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def transition(self, to: ConversationState) -> ConversationSession:
        """Move to a legal state, returning a new session (version + 1)."""
        if to is self.state:
            return self
        if to not in _TRANSITIONS[self.state]:
            raise IllegalTransition(f"{self.state.value} -> {to.value}")
        return replace(self, state=to, version=self.version + 1)

    def terminate(self, to: ConversationState, reason: str) -> ConversationSession:
        if to not in _TERMINAL:
            raise IllegalTransition(f"terminate target {to.value} is not terminal")
        session = self.transition(to)
        return replace(session, termination_reason=reason)

    @property
    def is_terminal(self) -> bool:
        return self.state in _TERMINAL
