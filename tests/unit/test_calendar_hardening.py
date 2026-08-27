"""Phase 2a hardening tests: circuit breaker, credential boundary, account scoping, drift."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.google_calendar import GoogleCalendarAdapter
from spine.domain.effects import (
    EffectDefinition,
    EffectIntent,
    EffectStatus,
    NonRetryableEffectError,
    ReconciliationVerdict,
    RetryableEffectError,
)
from spine.infra.http import CircuitBreaker

BASE = "https://calendar.example.com"
URL = f"{BASE}/calendars/primary/events"


def _intent(*, tenant_id: uuid4 | None = None, account_id: str | None = None) -> EffectIntent:
    return EffectIntent.derive(
        event_id=uuid4(), event_type="BookingCreated", tenant_id=tenant_id or uuid4(),
        payload={"resource_id": str(uuid4()), "confirmation_code": "DM-1"},
        definition=EffectDefinition("calendar.sync", "calendar"), now=datetime.now(UTC),
        account_id=account_id,
    )


def _event_id(intent: EffectIntent) -> str:
    return hashlib.sha256(intent.provider_idempotency_key.encode()).hexdigest()


def _match_json(intent: EffectIntent) -> dict:
    return {
        "id": _event_id(intent),
        "extendedProperties": {"shared": {"effectKey": intent.effect_id.key, "resourceId": str(intent.payload["resource_id"])}},
    }


class _Credentials:
    def __init__(self, default: str | None = "x") -> None:  # noqa: S107
        self._default = default

    def resolve(self, account) -> str | None:
        return self._default


def _adapter(breaker: CircuitBreaker | None = None, token: str | None = "x") -> GoogleCalendarAdapter:  # noqa: S107
    return GoogleCalendarAdapter(BASE, _Credentials(token), breaker=breaker)


# --- circuit breaker ---

@respx.mock
@pytest.mark.asyncio
async def test_circuit_opens_on_repeated_5xx_and_fails_fast() -> None:
    intent = _intent()
    breaker = CircuitBreaker(failure_threshold=2)
    adapter = _adapter(breaker=breaker)
    respx.post(URL).mock(return_value=httpx.Response(500))
    for _ in range(2):
        with pytest.raises(RetryableEffectError):
            await adapter.handle(intent)
    with pytest.raises(RetryableEffectError) as exc:
        await adapter.handle(intent)
    assert "circuit open" in str(exc.value)  # fail fast, no provider call


@respx.mock
@pytest.mark.asyncio
async def test_circuit_half_open_recovers_on_success() -> None:
    intent = _intent()
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    breaker = CircuitBreaker(failure_threshold=2, reset_seconds=60, now=lambda: now[0])
    adapter = _adapter(breaker=breaker)
    respx.post(URL).mock(return_value=httpx.Response(500))
    for _ in range(2):
        with pytest.raises(RetryableEffectError):
            await adapter.handle(intent)
    with pytest.raises(RetryableEffectError):
        await adapter.handle(intent)  # open

    now[0] += timedelta(seconds=61)  # reset window elapsed → half-open probe
    respx.post(URL).mock(return_value=httpx.Response(200, json=_match_json(intent)))
    result = await adapter.handle(intent)
    assert result.status is EffectStatus.SUCCEEDED  # probe succeeded → closed


@respx.mock
@pytest.mark.asyncio
async def test_circuit_reopens_on_failed_probe() -> None:
    intent = _intent()
    now = [datetime(2026, 8, 27, tzinfo=UTC)]
    breaker = CircuitBreaker(failure_threshold=2, reset_seconds=60, now=lambda: now[0])
    adapter = _adapter(breaker=breaker)
    respx.post(URL).mock(return_value=httpx.Response(500))
    for _ in range(2):
        with pytest.raises(RetryableEffectError):
            await adapter.handle(intent)
    now[0] += timedelta(seconds=61)
    with pytest.raises(RetryableEffectError):
        await adapter.handle(intent)  # half-open probe fails → reopens


@respx.mock
@pytest.mark.asyncio
async def test_one_account_failure_does_not_disable_another() -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    breaker = CircuitBreaker(failure_threshold=2)
    adapter = _adapter(breaker=breaker)
    intent_a = _intent(tenant_id=tenant_a)
    intent_b = _intent(tenant_id=tenant_b)
    respx.post(URL).mock(return_value=httpx.Response(500))
    for _ in range(2):
        with pytest.raises(RetryableEffectError):
            await adapter.handle(intent_a)
    with pytest.raises(RetryableEffectError) as exc_a:
        await adapter.handle(intent_a)
    assert "circuit open" in str(exc_a.value)
    with pytest.raises(RetryableEffectError) as exc_b:
        await adapter.handle(intent_b)  # B's account is unaffected → actually hits the provider (500)
    assert "circuit open" not in str(exc_b.value)


# --- credential / account boundary ---

@respx.mock
@pytest.mark.asyncio
async def test_missing_credentials_fails_safe() -> None:
    intent = _intent()
    adapter = _adapter(token=None)
    with pytest.raises(NonRetryableEffectError):
        await adapter.handle(intent)
    outcome = await adapter.read_observed(intent)
    assert outcome.verdict is ReconciliationVerdict.UNKNOWN


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_uses_bound_account_calendar() -> None:
    intent = _intent(account_id="cal-a")
    event_id = _event_id(intent)
    route_a = respx.get(f"{BASE}/calendars/cal-a/events/{event_id}").mock(
        return_value=httpx.Response(200, json=_match_json(intent)))
    respx.get(f"{BASE}/calendars/cal-b/events/{event_id}").mock(return_value=httpx.Response(404))
    outcome = await _adapter().read_observed(intent)
    assert outcome.verdict is ReconciliationVerdict.MATCH
    assert route_a.called  # queried the bound calendar, not a different one


# --- drift ---

@respx.mock
@pytest.mark.asyncio
async def test_drift_wrong_material_payload() -> None:
    intent = _intent()
    respx.get(f"{BASE}/calendars/primary/events/{_event_id(intent)}").mock(return_value=httpx.Response(200, json={
        "id": _event_id(intent),
        "extendedProperties": {"shared": {"effectKey": intent.effect_id.key, "resourceId": "WRONG-RESOURCE"}},
    }))
    outcome = await _adapter().read_observed(intent)
    assert outcome.verdict is ReconciliationVerdict.DRIFT


# --- security ---

@respx.mock
@pytest.mark.asyncio
async def test_credentials_never_enter_result_or_error() -> None:
    secret = "super-secret-token"  # noqa: S107
    intent = _intent()
    adapter = _adapter(token=secret)
    respx.post(URL).mock(return_value=httpx.Response(200, json=_match_json(intent)))
    result = await adapter.handle(intent)
    assert secret not in str(result)
    respx.post(URL).mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableEffectError) as exc:
        await adapter.handle(intent)
    assert secret not in str(exc.value)
