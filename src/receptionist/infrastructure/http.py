"""Shared async HTTP client and circuit breaker (doc rule 9).

Adapters reuse one connection-pooled httpx.AsyncClient instead of opening a
fresh client (and TLS handshake) per request. Non-LLM provider adapters wrap
calls in a CircuitBreaker so a failing provider opens the circuit instead of
being hammered on every turn. Close the shared client from the app lifespan
via close_shared_client().
"""
from __future__ import annotations

import time

import httpx

_shared_client: httpx.AsyncClient | None = None


def get_shared_client(timeout: float = 30.0) -> httpx.AsyncClient:
    """Return a process-wide httpx.AsyncClient, created lazily on first use."""
    global _shared_client
    if _shared_client is None:
        _shared_client = httpx.AsyncClient(timeout=timeout)
    return _shared_client


async def close_shared_client() -> None:
    """Close the shared client (call from app shutdown)."""
    global _shared_client
    if _shared_client is not None:
        client, _shared_client = _shared_client, None
        await client.aclose()


class CircuitBreaker:
    """Failure-threshold breaker: open after N consecutive failures, allow a
    probe after recovery_seconds has elapsed, and fully close on success."""

    def __init__(self, *, failure_threshold: int = 5, recovery_seconds: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def open(self) -> bool:
        if self._opened_at is None:
            return False
        if time.monotonic() - self._opened_at >= self.recovery_seconds:
            self._opened_at = None
            self._failures = 0
            return False
        return True

    def on_success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def on_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold and self._opened_at is None:
            self._opened_at = time.monotonic()
