"""Unit tests for the WhatsApp adapter (respx — no real network)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
import respx

from spine.adapters.effects.whatsapp import WhatsAppAdapter
from spine.domain.effects import (
    AmbiguousEffectError,
    EffectDefinition,
    EffectIntent,
    EffectStatus,
    NonRetryableEffectError,
    ReconciliationVerdict,
    RetryableEffectError,
)

BASE = "https://graph.facebook.com/v21.0"
URL = f"{BASE}/12345/messages"


def _intent() -> EffectIntent:
    return EffectIntent.derive(
        event_id=uuid4(), event_type="BookingCreated", tenant_id=uuid4(),
        payload={"to": "+919999999999", "confirmation_code": "DM-1"},
        definition=EffectDefinition("whatsapp.send", "whatsapp"), now=datetime.now(UTC),
        account_id="12345",
    )


class _Credentials:
    def __init__(self, token: str | None = "x") -> None:  # noqa: S107
        self._token = token

    def resolve(self, account) -> str | None:
        return self._token


def _adapter(token: str | None = "x") -> WhatsAppAdapter:  # noqa: S107
    return WhatsAppAdapter(BASE, _Credentials(token))


@respx.mock
@pytest.mark.asyncio
async def test_success_is_accepted_not_succeeded() -> None:
    intent = _intent()
    respx.post(URL).mock(return_value=httpx.Response(200, json={"messages": [{"id": "wamid.HBgL..."}]}))
    result = await _adapter().handle(intent)
    assert result.status is EffectStatus.ACCEPTED  # never SUCCEEDED
    assert result.provider_reference == "wamid.HBgL..."


@respx.mock
@pytest.mark.asyncio
async def test_connect_error_is_retryable() -> None:
    respx.post(URL).mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_read_timeout_is_ambiguous() -> None:
    respx.post(URL).mock(side_effect=httpx.ReadTimeout("timeout after send"))
    with pytest.raises(AmbiguousEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_4xx_is_nonretryable() -> None:
    respx.post(URL).mock(return_value=httpx.Response(400))
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_5xx_is_retryable() -> None:
    respx.post(URL).mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_429_rate_limit_is_retryable_not_terminal() -> None:
    respx.post(URL).mock(return_value=httpx.Response(429))
    with pytest.raises(RetryableEffectError):
        await _adapter().handle(_intent())


@pytest.mark.asyncio
async def test_read_observed_is_always_unknown() -> None:
    outcome = await _adapter().read_observed(_intent())
    assert outcome.verdict is ReconciliationVerdict.UNKNOWN


@pytest.mark.asyncio
async def test_missing_to_payload_fails() -> None:
    intent = EffectIntent.derive(
        event_id=uuid4(), event_type="BookingCreated", tenant_id=uuid4(),
        payload={}, definition=EffectDefinition("whatsapp.send", "whatsapp"),
        now=datetime.now(UTC), account_id="12345",
    )
    with pytest.raises(NonRetryableEffectError):
        await _adapter().handle(intent)


@respx.mock
@pytest.mark.asyncio
async def test_missing_credentials_fails_safe() -> None:
    respx.post(URL).mock(return_value=httpx.Response(200, json={"messages": [{"id": "wamid"}]}))
    with pytest.raises(NonRetryableEffectError):
        await _adapter(token=None).handle(_intent())


@respx.mock
@pytest.mark.asyncio
async def test_credentials_not_in_result_or_error() -> None:
    secret = "super-secret"  # noqa: S107
    intent = _intent()
    adapter = _adapter(token=secret)
    respx.post(URL).mock(return_value=httpx.Response(200, json={"messages": [{"id": "wamid"}]}))
    result = await adapter.handle(intent)
    assert secret not in str(result)
    respx.post(URL).mock(return_value=httpx.Response(500))
    with pytest.raises(RetryableEffectError) as exc:
        await adapter.handle(intent)
    assert secret not in str(exc.value)
