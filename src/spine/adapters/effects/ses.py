"""Amazon SES (v2) email effect adapter.

Verified delivery semantics:

- **idempotency = NONE** — `SendEmail` has no idempotency key; a retry can send a second email.
- **reconciliation = PARTIAL** — `GetMessageInsights` (`GET /v2/email/insights/{MessageId}`)
  returns the message's events (SEND/DELIVERY/BOUNCE/COMPLAINT/…), *only if* the `MessageId` is
  known. On an ambiguous outcome (send returned an error/timeout) we have no MessageId → escalate.
- **async_acceptance = true** — a 200 returns a `MessageId` but SES "may accept a message without
  sending it"; the adapter returns ``ACCEPTED``, never ``SUCCEEDED``.
"""

from __future__ import annotations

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


def _email_body(intent: EffectIntent) -> dict[str, Any]:
    to = intent.payload.get("to")
    if to is None:
        raise NonRetryableEffectError("email.send requires 'to' in the payload")
    return {
        "FromEmailAddress": intent.payload.get("from", "no-reply@example.com"),
        "Destination": {"ToAddresses": [str(to)]},
        "Content": {"Simple": {
            "Subject": {"Data": f"Booking {intent.payload.get('confirmation_code', '')}"},
            "Body": {"Text": {"Data": f"Your booking is confirmed. Code {intent.payload.get('confirmation_code', '')}."}},
        }},
    }


class SesAdapter:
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

        _account, headers = self._auth(intent)
        url = f"{self._base}/v2/email/outbound-emails"
        body = _email_body(intent)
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
            message_id = (response.json() or {}).get("MessageId")
            # 200 = accepted, not delivered → ACCEPTED (never SUCCEEDED)
            return EffectResult(intent.effect_id, EffectStatus.ACCEPTED, provider_reference=message_id)
        if response.status_code == 429:  # rate limit is transient → retry, do not drop the effect
            self._record_failure(key)
            raise RetryableEffectError(f"ses rate limited: {response.status_code}")
        if 400 <= response.status_code < 500:
            raise NonRetryableEffectError(f"ses rejected the request: {response.status_code}")
        if response.status_code >= 500:
            self._record_failure(key)
            raise RetryableEffectError(f"ses backend error: {response.status_code}")
        raise AmbiguousEffectError(f"unexpected ses response: {response.status_code}")

    async def read_observed(self, intent: EffectIntent, provider_reference: str | None = None) -> ReconciliationOutcome:
        if provider_reference is None:
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": "no MessageId"})
        try:
            _account, headers = self._auth(intent)
        except NonRetryableEffectError:
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": "no credentials"})
        url = f"{self._base}/v2/email/insights/{provider_reference}"
        try:
            response = await self._client.get(url, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout,
                httpx.PoolTimeout, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": str(exc)})

        if response.status_code == 200:
            events = [e.get("Type") for ins in (response.json() or {}).get("Insights", [])
                      for e in ins.get("Events", [])]
            if "DELIVERY" in events:
                return ReconciliationOutcome(ReconciliationVerdict.MATCH, provider_reference=provider_reference)
            if any(t in events for t in ("BOUNCE", "COMPLAINT", "REJECT")):
                return ReconciliationOutcome(ReconciliationVerdict.FAILED, provider_reference=provider_reference)
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, provider_reference=provider_reference,
                                         detail={"reason": "in flight"})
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
