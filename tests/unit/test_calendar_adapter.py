"""Unit tests for the Google Calendar adapter (respx — no real network)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.google_calendar import GoogleCalendarAdapter
from spine.domain.effects import (
    AmbiguousEffectError,
    EffectDefinition,
    EffectIntent,
    EffectStatus,
    NonRetryableEffectError,
    ReconciliationVerdict,
    RetryableEffectError,
)

BASE = "https://calendar.example.com"
URL = f"{BASE}/calendars/primary/events"


def _intent() -> EffectIntent:
    return EffectIntent.derive(
        event_id=uuid4(), event_type="BookingCreated", tenant_id=uuid4(),
        payload={"resource_id": str(uuid4()), "confirmation_code": "DM-1"},
        definition=EffectDefinition("calendar.sync", "calendar"), now=datetime.now(UTC),
    )


def _event_id(intent: EffectIntent) -> str:
    return hashlib.sha256(intent.provider_idempotency_key.encode()).hexdigest()


@respx.mock
@pytest.mark.asyncio
async def test_success_returns_reference() -> None:
    intent = _intent()
    respx.post(URL).mock(return_value=httpx.Response(200, json={
        "id": _event_id(intent), "extendedProperties": {"shared": {"effectKey": intent.effect_id.key}},
    }))
    result = await GoogleCalendarAdapter(BASE).handle(intent)
    assert result.status is EffectStatus.SUCCEEDED
    assert result.provider_reference == _event_id(intent)


@respx.mock
@pytest.mark.asyncio
async def test_connect_error_is_retryable() -> None:
    intent = _intent()
    respx.post(URL).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(RetryableEffectError):
        await GoogleCalendarAdapter(BASE).handle(intent)


@respx.mock
@pytest.mark.asyncio
async def test_read_timeout_is_ambiguous() -> None:
    intent = _intent()
    respx.post(URL).mock(side_effect=httpx.ReadTimeout("timeout after send"))
    with pytest.raises(AmbiguousEffectError):
        await GoogleCalendarAdapter(BASE).handle(intent)


@respx.mock
@pytest.mark.asyncio
async def test_4xx_is_nonretryable() -> None:
    intent = _intent()
    respx.post(URL).mock(return_value=httpx.Response(400))
    with pytest.raises(NonRetryableEffectError):
        await GoogleCalendarAdapter(BASE).handle(intent)


@respx.mock
@pytest.mark.asyncio
async def test_5xx_is_retryable() -> None:
    intent = _intent()
    respx.post(URL).mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableEffectError):
        await GoogleCalendarAdapter(BASE).handle(intent)


@respx.mock
@pytest.mark.asyncio
async def test_409_already_exists_is_not_blind_success() -> None:
    intent = _intent()
    respx.post(URL).mock(return_value=httpx.Response(409))
    result = await GoogleCalendarAdapter(BASE).handle(intent)
    assert result.status is EffectStatus.UNKNOWN  # must reconcile, not succeed


@respx.mock
@pytest.mark.asyncio
async def test_200_with_mismatched_event_is_unknown() -> None:
    intent = _intent()
    respx.post(URL).mock(return_value=httpx.Response(200, json={
        "id": _event_id(intent), "extendedProperties": {"shared": {"effectKey": "SOMEONE-ELSE"}},
    }))
    result = await GoogleCalendarAdapter(BASE).handle(intent)
    assert result.status is EffectStatus.UNKNOWN


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_match() -> None:
    intent = _intent()
    event_id = _event_id(intent)
    respx.get(f"{BASE}/calendars/primary/events/{event_id}").mock(return_value=httpx.Response(200, json={
        "id": event_id, "extendedProperties": {"shared": {"effectKey": intent.effect_id.key}},
    }))
    outcome = await GoogleCalendarAdapter(BASE).read_observed(intent)
    assert outcome.verdict is ReconciliationVerdict.MATCH


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_mismatch_is_drift() -> None:
    intent = _intent()
    event_id = _event_id(intent)
    respx.get(f"{BASE}/calendars/primary/events/{event_id}").mock(return_value=httpx.Response(200, json={
        "id": event_id, "extendedProperties": {"shared": {"effectKey": "OTHER-EFFECT"}},
    }))
    outcome = await GoogleCalendarAdapter(BASE).read_observed(intent)
    assert outcome.verdict is ReconciliationVerdict.DRIFT


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_missing() -> None:
    intent = _intent()
    respx.get(f"{BASE}/calendars/primary/events/{_event_id(intent)}").mock(return_value=httpx.Response(404))
    outcome = await GoogleCalendarAdapter(BASE).read_observed(intent)
    assert outcome.verdict is ReconciliationVerdict.MISSING


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_provider_error_is_unknown() -> None:
    intent = _intent()
    respx.get(f"{BASE}/calendars/primary/events/{_event_id(intent)}").mock(side_effect=httpx.ReadTimeout("t"))
    outcome = await GoogleCalendarAdapter(BASE).read_observed(intent)
    assert outcome.verdict is ReconciliationVerdict.UNKNOWN
