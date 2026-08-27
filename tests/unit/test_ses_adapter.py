"""Unit tests for the SES email adapter (respx — no real network)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.ses import SesAdapter
from spine.domain.effects import (
    AmbiguousEffectError,
    EffectDefinition,
    EffectIntent,
    EffectStatus,
    NonRetryableEffectError,
    ReconciliationVerdict,
    RetryableEffectError,
)

BASE = "https://email.us-east-1.amazonaws.com"
POST_URL = f"{BASE}/v2/email/outbound-emails"


def _intent() -> EffectIntent:
    return EffectIntent.derive(
        event_id=uuid4(), event_type="BookingCreated", tenant_id=uuid4(),
        payload={"to": "patient@example.com", "confirmation_code": "DM-1"},
        definition=EffectDefinition("email.send", "email"), now=datetime.now(UTC),
        account_id="us-east-1",
    )


class _Credentials:
    def __init__(self, token: str | None = "x") -> None:  # noqa: S107
        self._token = token

    def resolve(self, account) -> str | None:
        return self._token


def _adapter(token: str | None = "x") -> SesAdapter:  # noqa: S107
    return SesAdapter(BASE, _Credentials(token))


@respx.mock
@pytest.mark.asyncio
async def test_success_is_accepted_not_succeeded() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(200, json={"MessageId": "msg-123"}))
    result = await _adapter().handle(_intent())
    assert result.status is EffectStatus.ACCEPTED
    assert result.provider_reference == "msg-123"


@respx.mock
@pytest.mark.asyncio
async def test_connect_error_is_retryable() -> None:
    respx.post(POST_URL).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_read_timeout_is_ambiguous() -> None:
    respx.post(POST_URL).mock(side_effect=httpx.ReadTimeout("timeout after send"))
    with pytest.raises(AmbiguousEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_4xx_is_nonretryable() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(400))
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_5xx_is_retryable() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_429_rate_limit_is_retryable_not_terminal() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(429))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_delivery_is_match() -> None:
    respx.get(f"{BASE}/v2/email/insights/msg-123").mock(return_value=httpx.Response(200, json={
        "Insights": [{"Events": [{"Type": "SEND"}, {"Type": "DELIVERY"}]}],
    }))
    outcome = await _adapter().read_observed(_intent(), "msg-123")
    assert outcome.verdict is ReconciliationVerdict.MATCH


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_bounce_is_failed() -> None:
    respx.get(f"{BASE}/v2/email/insights/msg-123").mock(return_value=httpx.Response(200, json={
        "Insights": [{"Events": [{"Type": "SEND"}, {"Type": "BOUNCE"}]}],
    }))
    outcome = await _adapter().read_observed(_intent(), "msg-123")
    assert outcome.verdict is ReconciliationVerdict.FAILED


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_in_flight_is_unknown() -> None:
    respx.get(f"{BASE}/v2/email/insights/msg-123").mock(return_value=httpx.Response(200, json={
        "Insights": [{"Events": [{"Type": "SEND"}]}],
    }))
    outcome = await _adapter().read_observed(_intent(), "msg-123")
    assert outcome.verdict is ReconciliationVerdict.UNKNOWN


@pytest.mark.asyncio
async def test_reconcile_no_message_id_is_unknown() -> None:
    outcome = await _adapter().read_observed(_intent(), None)
    assert outcome.verdict is ReconciliationVerdict.UNKNOWN


@respx.mock
@pytest.mark.asyncio
async def test_reconcile_404_is_missing() -> None:
    respx.get(f"{BASE}/v2/email/insights/msg-123").mock(return_value=httpx.Response(404))
    outcome = await _adapter().read_observed(_intent(), "msg-123")
    assert outcome.verdict is ReconciliationVerdict.MISSING


@pytest.mark.asyncio
async def test_missing_to_payload_fails() -> None:
    intent = EffectIntent.derive(
        event_id=uuid4(), event_type="BookingCreated", tenant_id=uuid4(),
        payload={}, definition=EffectDefinition("email.send", "email"),
        now=datetime.now(UTC), account_id="us-east-1",
    )
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(intent)


@respx.mock
@pytest.mark.asyncio
async def test_missing_credentials_fails_safe() -> None:
    respx.post(POST_URL).mock(return_value=httpx.Response(200, json={"MessageId": "msg-123"}))
    with pytest.raises(NonRetryableEffectError):
        await _adapter(token=None).handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_credentials_not_in_result_or_error() -> None:
    secret = "super-secret"  # noqa: S107
    intent = _intent()
    adapter = _adapter(token=secret)
    respx.post(POST_URL).mock(return_value=httpx.Response(200, json={"MessageId": "msg-123"}))
    result = await adapter.handle(intent)
    assert secret not in str(result)
    respx.post(POST_URL).mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableEffectError) as exc:
        await adapter.handle(intent)
    assert secret not in str(exc.value)
