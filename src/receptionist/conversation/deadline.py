"""Monotonic per-turn deadline (Phase 11).

A deadline is owned by the latency controller and passed down the pipeline: each stage runs
within the *remaining* budget and may not extend the turn. ``TurnDeadline`` is a pure,
monotonic-clock helper (no wall-clock) that later phases enforce.
"""

from __future__ import annotations

import time


class TurnDeadline:
    """A monotonic deadline: ``remaining_ms`` shrinks; ``expired`` flips once crossed."""

    def __init__(self, budget_ms: float) -> None:
        if budget_ms <= 0:
            raise ValueError("budget_ms must be positive")
        self._budget_ms = budget_ms
        self._deadline = time.monotonic() + budget_ms / 1000.0

    @property
    def budget_ms(self) -> float:
        return self._budget_ms

    def remaining_ms(self) -> float:
        return max(0.0, (self._deadline - time.monotonic()) * 1000.0)

    def expired(self) -> bool:
        return time.monotonic() >= self._deadline
