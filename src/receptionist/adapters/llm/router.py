"""LLM failover router (doc §19): primary + fallback, contract-tested
interchangeably. Retries retryable provider errors (503/timeout/rate-limit)
with backoff, then fails over to the fallback; permanent errors propagate so we
never mask an auth/misconfig problem."""
import asyncio
import time
from collections.abc import AsyncIterator

import structlog

from receptionist.ports.canonical import (
    LLMStreamEvent,
    LLMTurnRequest,
    LLMTurnResult,
    ProviderError,
    ProviderUnavailableError,
)
from receptionist.ports.llm import LLMProvider

logger = structlog.get_logger(__name__)


class LlmRouter:
    def __init__(self, primary: LLMProvider, fallback: LLMProvider | None = None,
                 *, max_retries: int = 2, retry_backoff_seconds: float = 0.4,
                 failover_cooldown_seconds: float = 10.0) -> None:
        self._primary = primary
        self._fallback = fallback
        self._max_retries = max_retries
        self._retry_backoff = retry_backoff_seconds
        self._failover_cooldown = failover_cooldown_seconds
        # After a failover, skip the (rate-limited/unhealthy) primary for a short
        # window so every turn doesn't pay the retry+backoff cost before falling over.
        self._primary_cooldown_until = 0.0

    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult:
        primary_name = type(self._primary).__name__
        last: ProviderError | None = None

        if time.monotonic() < self._primary_cooldown_until and self._fallback is not None:
            try:
                return await self._fallback.complete_turn(req)
            except ProviderError as exc:
                if exc.retryable:
                    logger.warning("llm_fallback_failed", fallback=type(self._fallback).__name__,
                                   error=str(exc))
                raise

        for attempt in range(self._max_retries + 1):
            try:
                return await self._primary.complete_turn(req)
            except ProviderError as exc:
                last = exc
                if not exc.retryable:
                    raise
                if attempt < self._max_retries:
                    logger.warning(
                        "llm_retry", primary=primary_name,
                        attempt=attempt + 1, error=str(exc),
                    )
                    await asyncio.sleep(self._retry_backoff * (2 ** attempt))
                    continue
                break

        if self._fallback is not None:
            logger.warning(
                "llm_failover", primary=primary_name,
                fallback=type(self._fallback).__name__, error=str(last),
            )
            self._primary_cooldown_until = time.monotonic() + self._failover_cooldown
            return await self._fallback.complete_turn(req)
        if last is None:
            raise ProviderUnavailableError("llm primary failed")
        raise last

    def stream_turn(self, req: LLMTurnRequest) -> AsyncIterator[LLMStreamEvent]:
        # Stream from the primary (mid-stream failover to the fallback is a later refinement).
        return self._primary.stream_turn(req)
