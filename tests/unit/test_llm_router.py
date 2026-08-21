import pytest

from receptionist.adapters.llm.router import LlmRouter
from receptionist.ports.canonical import (
    LLMTurnRequest,
    LLMTurnResult,
    ProviderUnavailableError,
    UnauthorizedError,
)


class StubProvider:
    def __init__(self, name: str, error: Exception | None = None,
                 fails: int = 0) -> None:
        self.name = name
        self.error = error
        self.fails = fails
        self.calls = 0

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        self.calls += 1
        if self.fails > 0:
            self.fails -= 1
            raise self.error or ProviderUnavailableError("down")
        if self.error is not None:
            raise self.error
        return LLMTurnResult(reply_text=f"reply-from-{self.name}")


@pytest.mark.asyncio
async def test_router_fails_over_on_retryable():
    primary = StubProvider("primary", ProviderUnavailableError("down"))
    fallback = StubProvider("fallback")
    result = await LlmRouter(primary, fallback, max_retries=0).complete_turn(_req())
    assert result.reply_text == "reply-from-fallback"


@pytest.mark.asyncio
async def test_router_retries_then_succeeds():
    primary = StubProvider("primary", fails=2)
    fallback = StubProvider("fallback")
    result = await LlmRouter(primary, fallback, max_retries=2).complete_turn(_req())
    assert result.reply_text == "reply-from-primary"
    assert primary.calls == 3


@pytest.mark.asyncio
async def test_router_uses_primary_when_healthy():
    primary = StubProvider("primary")
    fallback = StubProvider("fallback")
    result = await LlmRouter(primary, fallback).complete_turn(_req())
    assert result.reply_text == "reply-from-primary"


@pytest.mark.asyncio
async def test_router_propagates_permanent_error():
    primary = StubProvider("primary", UnauthorizedError("bad key"))
    fallback = StubProvider("fallback")
    with pytest.raises(UnauthorizedError):
        await LlmRouter(primary, fallback).complete_turn(_req())


@pytest.mark.asyncio
async def test_router_propagates_when_no_fallback():
    primary = StubProvider("primary", ProviderUnavailableError("down"))
    with pytest.raises(ProviderUnavailableError):
        await LlmRouter(primary, None, max_retries=0).complete_turn(_req())


def _req() -> LLMTurnRequest:
    return LLMTurnRequest(system_policy="s", caller_turn="hi")
