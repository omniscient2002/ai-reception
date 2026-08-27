from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Protocol

from receptionist.ports.canonical import LLMStreamEvent, LLMTurnRequest, LLMTurnResult


async def materialize_stream(
    complete_turn: Callable[[LLMTurnRequest], Awaitable[LLMTurnResult]],
    req: LLMTurnRequest,
) -> AsyncIterator[LLMStreamEvent]:
    """Batch fallback: replay `complete_turn` as a single-delta stream so any
    provider satisfies the streaming contract without a native SSE/WS stream."""
    result = await complete_turn(req)
    if result.reply_text:
        yield LLMStreamEvent(delta=result.reply_text)
    yield LLMStreamEvent(
        tool_calls=list(result.tool_calls), usage=result.usage, finished=True,
    )


class LLMProvider(Protocol):
    """Conversation brain (doc §19). Canonical types only; no SDK leaks."""

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        ...

    def stream_turn(self, req: LLMTurnRequest) -> AsyncIterator[LLMStreamEvent]:
        """Stream token deltas then a terminal event. Adapters without native
        streaming delegate to :func:`materialize_stream`."""
        ...
