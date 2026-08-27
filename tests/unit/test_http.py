"""Shared HTTP client reuse + circuit breaker (doc rule 9)."""
import time

import pytest

from receptionist.infrastructure.http import CircuitBreaker, close_shared_client, get_shared_client


def test_circuit_breaker_opens_after_threshold():
    breaker = CircuitBreaker(failure_threshold=3, recovery_seconds=30.0)
    assert not breaker.open
    breaker.on_failure()
    breaker.on_failure()
    assert not breaker.open
    breaker.on_failure()
    assert breaker.open


def test_circuit_breaker_half_open_then_closes_on_success():
    breaker = CircuitBreaker(failure_threshold=2, recovery_seconds=30.0)
    breaker.on_failure()
    breaker.on_failure()
    assert breaker.open
    breaker._opened_at = time.monotonic() - 31.0  # recovery window elapsed
    assert not breaker.open  # re-enters half-open and allows a probe
    breaker.on_failure()
    breaker.on_failure()
    assert breaker.open
    breaker.on_success()
    assert not breaker.open


def test_shared_client_is_reused():
    assert get_shared_client() is get_shared_client()


@pytest.mark.asyncio
async def test_close_shared_client_resets_instance():
    await close_shared_client()
    first = get_shared_client()
    assert first is get_shared_client()
    await close_shared_client()
