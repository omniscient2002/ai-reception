"""WhatsApp Cloud API effect adapter.

Degraded-guarantee provider (verified against current Meta docs):

- **idempotency = NONE** — no idempotency key on ``POST /{phone-number-id}/messages``.
- **reconciliation = NONE** — no "get message by id" pull endpoint; delivery status is
  push-only via webhooks. ``read_observed`` therefore returns UNKNOWN, so an ambiguous
  outcome escalates to human review rather than being blindly retried.
- **async_acceptance = true** — a 200 response means the message was *accepted* (not
  delivered); the adapter returns ``ACCEPTED``, never ``SUCCEEDED``.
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


def _message_body(intent: EffectIntent) -> dict[str, Any]:
    to = intent.payload.get("to")
    if to is None:
        raise NonRetryableEffectError("whatsapp.send requires 'to' in the payload")
    return {
        "messaging_product": "whatsapp",
        "to": str(to),
        "type": "text",
        "text": {"body": f"Your booking is confirmed. Code {intent.payload.get('confirmation_code', '')}."},
    }


class WhatsAppAdapter:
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

        phone_id, headers = self._auth(intent)
        url = f"{self._base}/{phone_id}/messages"
        body = _message_body(intent)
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
            data = response.json()
            messages = data.get("messages") or []
            wamid = messages[0].get("id") if messages else None
            # 200 = accepted, NOT delivered → ACCEPTED (never SUCCEEDED)
            return EffectResult(intent.effect_id, EffectStatus.ACCEPTED, provider_reference=wamid)
        if 400 <= response.status_code < 500:
            raise NonRetryableEffectError(f"whatsapp rejected the request: {response.status_code}")
        if response.status_code >= 500:
            self._record_failure(key)
            raise RetryableEffectError(f"whatsapp backend error: {response.status_code}")
        raise AmbiguousEffectError(f"unexpected whatsapp response: {response.status_code}")

    async def read_observed(self, intent: EffectIntent, provider_reference: str | None = None) -> ReconciliationOutcome:
        # No pull endpoint → cannot establish external truth → UNKNOWN (escalates to human).
        return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": "whatsapp has no pull reconciliation"})

    def _record_failure(self, key: str) -> None:
        if self._breaker is not None:
            self._breaker.record_failure(key)

    def _record_success(self, key: str) -> None:
        if self._breaker is not None:
            self._breaker.record_success(key)
