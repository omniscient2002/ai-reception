from typing import Protocol

from receptionist.ports.canonical import LLMTurnRequest, LLMTurnResult


class LLMProvider(Protocol):
    """Conversation brain (doc §19). Canonical types only; no SDK leaks."""

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        ...
