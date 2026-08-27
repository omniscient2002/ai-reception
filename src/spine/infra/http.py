"""Minimal shared HTTP helpers: a scoped circuit breaker.

Scoped by ``(provider, account, operation)`` so one tenant's broken account cannot disable
everyone. Deliberately small — the adapter owns the request/classification; this only gates
*whether* to attempt, to avoid retry storms against a downed provider.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta


class CircuitBreaker:
    def __init__(
        self,
        failure_threshold: int = 5,
        reset_seconds: int = 60,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._threshold = failure_threshold
        self._reset = timedelta(seconds=reset_seconds)
        self._now = now or (lambda: datetime.now(UTC))
        self._failures: dict[str, int] = {}
        self._open_until: dict[str, datetime] = {}

    def allow(self, key: str) -> bool:
        opened = self._open_until.get(key)
        if opened is not None and opened > self._now():
            return False
        if opened is not None:  # reset window elapsed → half-open
            self._open_until.pop(key, None)
            self._failures.pop(key, None)
        return True

    def record_failure(self, key: str) -> None:
        failures = self._failures.get(key, 0) + 1
        self._failures[key] = failures
        if failures >= self._threshold:
            self._open_until[key] = self._now() + self._reset

    def record_success(self, key: str) -> None:
        self._failures.pop(key, None)
        self._open_until.pop(key, None)
