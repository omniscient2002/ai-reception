"""Google Calendar effect adapter.

Implements the provider-specific semantics verified against the Calendar API:

- **idempotency = PARTIAL** — a client-generated event ``id`` is supplied on insert (base32hex
  derived from our provider idempotency key); a re-insert of the same id returns 409. Docs warn
  collisions "may not be detected", so reconciliation is the primary correctness layer.
- **reconciliation = STRONG** — ``events.get`` by the client event id, with a *match* check: the
  returned event must carry our ``extendedProperties.shared.effectKey``. Exists-but-mismatched →
  DRIFT, never SUCCESS.
- **error classification** is transmission-state-based, not HTTP-status-based:
  - never sent (connect error/refused) → retryable
  - timeout after send → ambiguous
  - 4xx → non-retryable
  - 5xx → retryable (the insert did not create the event)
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


def _event_id(intent: EffectIntent) -> str:
    """Deterministic base32hex-safe event id derived from the provider idempotency key.

    SHA-256 hexdigest is [0-9a-f] ⊂ [0-9a-v], so it is a valid Calendar event id.
    """
    return hashlib.sha256(intent.provider_idempotency_key.encode()).hexdigest()


def _calendar_id(intent: EffectIntent) -> str:
    return str(intent.payload.get("calendar_id", "primary"))


def _event_body(intent: EffectIntent, event_id: str) -> dict[str, Any]:
    return {
        "id": event_id,
        "summary": f"Booking {intent.payload.get('confirmation_code', '')}",
        "extendedProperties": {"shared": {"effectKey": intent.effect_id.key}},
    }


def _matches(intent: EffectIntent, event: dict[str, Any]) -> bool:
    shared = (event.get("extendedProperties") or {}).get("shared") or {}
    return shared.get("effectKey") == intent.effect_id.key


class GoogleCalendarAdapter:
    def __init__(self, base_url: str, client: httpx.AsyncClient | None = None) -> None:
        self._base = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=10.0)

    async def handle(self, intent: EffectIntent) -> EffectResult:
        event_id = _event_id(intent)
        calendar_id = _calendar_id(intent)
        url = f"{self._base}/calendars/{calendar_id}/events"
        body = _event_body(intent, event_id)
        try:
            response = await self._client.post(url, json=body)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise RetryableEffectError("connection failed before the request was sent") from exc
        except (httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            raise AmbiguousEffectError("request may have been transmitted") from exc

        if response.status_code == 200:
            event = response.json()
            if not _matches(intent, event):
                return EffectResult(intent.effect_id, EffectStatus.UNKNOWN, provider_reference=event_id,
                                    detail={"reason": "created event does not match effect"})
            return EffectResult(intent.effect_id, EffectStatus.SUCCEEDED, provider_reference=event_id)
        if response.status_code == 409:  # already exists → verify, do not blind-success
            return EffectResult(intent.effect_id, EffectStatus.UNKNOWN, provider_reference=event_id,
                                detail={"reason": "event id already exists"})
        if 400 <= response.status_code < 500:
            raise NonRetryableEffectError(f"calendar rejected the request: {response.status_code}")
        if response.status_code >= 500:
            raise RetryableEffectError(f"calendar backend error: {response.status_code}")
        raise AmbiguousEffectError(f"unexpected calendar response: {response.status_code}")

    async def read_observed(self, intent: EffectIntent) -> ReconciliationOutcome:
        event_id = _event_id(intent)
        calendar_id = _calendar_id(intent)
        url = f"{self._base}/calendars/{calendar_id}/events/{event_id}"
        try:
            response = await self._client.get(url)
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
