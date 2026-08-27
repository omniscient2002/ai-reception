"""Google Calendar effect adapter.

Implements the provider-specific semantics verified against the Calendar API, plus the two
hardening requirements:

- **Circuit breaker** (scoped by ``provider:tenant:account:operation``): OPEN → fail fast as
  ``RetryableEffectError`` (the request was *not sent* — never UNKNOWN/ambiguous); failures
  (connect error / timeout / 5xx) open it; 2xx closes it; 4xx is neutral.
- **Credential/account boundary**: credentials are resolved by a trusted ``CredentialResolver``
  keyed on ``ProviderAccountRef`` — never from the effect payload or the provider response.

Error classification is transmission-state-based: never-sent → retryable; timeout-after-send →
ambiguous; 4xx → non-retryable; 5xx → retryable; 409 → verify (never blind-success).
"""

from __future__ import annotations

import hashlib
from typing import Any

import httpx

from spine.domain.effects import (
    AmbiguousEffectError,
    EffectIntent,
    EffectResult,
    EffectStatus,
    NonRetryableEffectError,
    ReconciliationOutcome,
    ReconciliationVerdict,
    RetryableEffectError,
)
from spine.infra.http import CircuitBreaker
from spine.ports.credentials import CredentialResolver


def _event_id(intent: EffectIntent) -> str:
    """Deterministic base32hex-safe event id derived from the provider idempotency key."""
    return hashlib.sha256(intent.provider_idempotency_key.encode()).hexdigest()


def _event_body(intent: EffectIntent, event_id: str) -> dict[str, Any]:
    shared = {"effectKey": intent.effect_id.key}
    resource_id = intent.payload.get("resource_id")
    if resource_id is not None:
        shared["resourceId"] = str(resource_id)
    return {
        "id": event_id,
        "summary": f"Booking {intent.payload.get('confirmation_code', '')}",
        "extendedProperties": {"shared": shared},
    }


def _matches(intent: EffectIntent, event: dict[str, Any]) -> bool:
    shared = (event.get("extendedProperties") or {}).get("shared") or {}
    if shared.get("effectKey") != intent.effect_id.key:
        return False
    resource_id = intent.payload.get("resource_id")
    if resource_id is not None and shared.get("resourceId") != str(resource_id):
        return False
    return True


class GoogleCalendarAdapter:
    def __init__(
        self,
        base_url: str,
        credentials: CredentialResolver,
        breaker: CircuitBreaker | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._credentials = credentials
        self._breaker = breaker
        self._client = client or httpx.AsyncClient(timeout=10.0)

    def _breaker_key(self, intent: EffectIntent) -> str:
        account = intent.account_ref
        return f"{account.provider}:{account.tenant_id}:{account.account_id}:{intent.effect_type}"

    def _auth(self, intent: EffectIntent) -> tuple[str, dict[str, str]]:
        account = intent.account_ref
        token = self._credentials.resolve(account)
        if token is None:
            raise NonRetryableEffectError(f"no credentials for provider account {account.account_id!r}")
        return account.account_id, {"Authorization": f"Bearer {token}"}

    async def handle(self, intent: EffectIntent) -> EffectResult:
        key = self._breaker_key(intent)
        if self._breaker is not None and not self._breaker.allow(key):
            raise RetryableEffectError("circuit open — request not sent")

        calendar_id, headers = self._auth(intent)
        event_id = _event_id(intent)
        url = f"{self._base}/calendars/{calendar_id}/events"
        body = _event_body(intent, event_id)
        try:
            response = await self._client.post(url, json=body, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            self._record_failure(key)
            raise RetryableEffectError("connection failed before the request was sent") from exc
        except (httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            self._record_failure(key)
            raise AmbiguousEffectError("request may have been transmitted") from exc

        if response.status_code == 200:
            self._record_success(key)
            event = response.json()
            if not _matches(intent, event):
                return EffectResult(intent.effect_id, EffectStatus.UNKNOWN, provider_reference=event_id,
                                    detail={"reason": "created event does not match effect"})
            return EffectResult(intent.effect_id, EffectStatus.SUCCEEDED, provider_reference=event_id)
        if response.status_code == 409:  # already exists → verify, do not blind-success
            return EffectResult(intent.effect_id, EffectStatus.UNKNOWN, provider_reference=event_id,
                                detail={"reason": "event id already exists"})
        if response.status_code == 429:  # rate limit is transient → retry, do not drop the effect
            self._record_failure(key)
            raise RetryableEffectError(f"calendar rate limited: {response.status_code}")
        if 400 <= response.status_code < 500:
            raise NonRetryableEffectError(f"calendar rejected the request: {response.status_code}")
        if response.status_code >= 500:
            self._record_failure(key)
            raise RetryableEffectError(f"calendar backend error: {response.status_code}")
        raise AmbiguousEffectError(f"unexpected calendar response: {response.status_code}")

    async def read_observed(self, intent: EffectIntent, provider_reference: str | None = None) -> ReconciliationOutcome:
        try:
            calendar_id, headers = self._auth(intent)
        except NonRetryableEffectError:
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": "no credentials"})
        event_id = _event_id(intent)
        url = f"{self._base}/calendars/{calendar_id}/events/{event_id}"
        try:
            response = await self._client.get(url, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout,
                httpx.PoolTimeout, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": str(exc)})

        if response.status_code == 200:
            event = response.json()
            if _matches(intent, event):
                return ReconciliationOutcome(ReconciliationVerdict.MATCH, provider_reference=event_id)
            return ReconciliationOutcome(ReconciliationVerdict.DRIFT, provider_reference=event_id)
        if response.status_code == 404:
            return ReconciliationOutcome(ReconciliationVerdict.MISSING)
        if 400 <= response.status_code < 500:
            return ReconciliationOutcome(ReconciliationVerdict.FAILED, detail={"reason": f"{response.status_code}"})
        return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": f"{response.status_code}"})

    def _record_failure(self, key: str) -> None:
        if self._breaker is not None:
            self._breaker.record_failure(key)

    def _record_success(self, key: str) -> None:
        if self._breaker is not None:
            self._breaker.record_success(key)
