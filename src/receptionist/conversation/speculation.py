"""Bounded speculative execution (Phase 13) — an optional accelerator, never a dependency.

A draft is generated on a high-confidence partial transcript, stamped with a ``TurnIdentity``,
and raced against an ``Interruption``. ``SpeculationBudget`` enforces request count, wall-clock
lifetime, and token volume so speculation can never harm production latency or cost; a stale
result (identity mismatch) is discarded by the caller before it reaches playback or effects.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from receptionist.conversation.interruption import Interruption


class SpeculationBudget:
    """Bounds speculative work per turn: request count, wall-clock lifetime, token volume."""

    def __init__(self, *, max_requests: int, max_wall_clock_ms: float,
                 max_tokens: int | None = None) -> None:
        if max_requests <= 0:
            raise ValueError("max_requests must be positive")
        if max_wall_clock_ms <= 0:
            raise ValueError("max_wall_clock_ms must be positive")
        self._max_requests = max_requests
        self._max_wall_clock_ms = max_wall_clock_ms
        self._max_tokens = max_tokens
        self._started = time.monotonic()
        self._requests = 0
        self._tokens = 0

    @property
    def lifetime_exceeded(self) -> bool:
        return (time.monotonic() - self._started) * 1000.0 >= self._max_wall_clock_ms

    def acquire_request(self) -> bool:
        """Reserve one speculative draft; returns False when the budget is exhausted."""
        if self._requests >= self._max_requests or self.lifetime_exceeded:
            return False
        self._requests += 1
        return True

    def record_tokens(self, n: int) -> None:
        self._tokens += n

    @property
    def token_exceeded(self) -> bool:
        return self._max_tokens is not None and self._tokens >= self._max_tokens

    @property
    def exhausted(self) -> bool:
        return (self._requests >= self._max_requests) or self.lifetime_exceeded or self.token_exceeded


async def run_speculative[T](
    draft_factory: Callable[[], Awaitable[T]],
    *,
    interruption: Interruption,
    budget: SpeculationBudget | None = None,
) -> tuple[bool, T | None]:
    """Run one cancel-tokened speculative draft; return ``(cancelled, result)``.

    The draft races the ``Interruption`` (barge-in); if interrupted the draft is cancelled and
    ``(True, None)`` returned. ``budget`` gates whether the draft runs at all (``None`` =
    unlimited). ``draft_factory`` is only invoked when the draft actually runs (so a skipped
    draft never leaks an un-awaited coroutine). A draft that raises is treated as "no result"
    (``cancelled``), never as a successful speculative outcome.
    """
    if budget is not None and not budget.acquire_request():
        return True, None

    draft_task = asyncio.ensure_future(draft_factory())
    cancel_task = asyncio.ensure_future(interruption.wait())
    done, _ = await asyncio.wait({draft_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED)

    cancelled = draft_task not in done
    if cancelled:
        draft_task.cancel()
    cancel_task.cancel()

    result: T | None = None
    if not cancelled:
        try:
            result = draft_task.result()
        except Exception:  # draft failed → treat as no usable result
            cancelled = True
            result = None

    await asyncio.gather(draft_task, cancel_task, return_exceptions=True)
    return cancelled, result
