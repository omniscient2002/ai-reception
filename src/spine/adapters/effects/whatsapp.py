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

import hashlib
import hmac
import json
from collections.abc import Mapping
from typing import Any

import httpx

from spine.domain.effects import (
    AmbiguousEffectError,
    EffectIntent,
    EffectResult,
    EffectStatus,
    NonRetryableEffectError,
    ProviderAccountRef,
    ReconciliationOutcome,
    ReconciliationVerdict,
    RetryableEffectError,
)
from spine.domain.webhooks import ExternalEvent, ExternalOutcome, VerifiedWebhook, WebhookRejected
from spine.infra.http import CircuitBreaker
from spine.ports.credentials import CredentialResolver
from spine.ports.integrations import IntegrationConfigRepository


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
        if response.status_code == 429:  # rate limit is transient → retry, do not drop the effect
            self._record_failure(key)
            raise RetryableEffectError(f"whatsapp rate limited: {response.status_code}")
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


# --- webhook ingestion (Phase 3): verify + normalize ---

_WHATSAPP_OUTCOMES = {
    "delivered": ExternalOutcome.SUCCEEDED,
    "read": ExternalOutcome.SUCCEEDED,
    "failed": ExternalOutcome.FAILED,
    "sent": ExternalOutcome.PENDING,
}


def _parse_json(raw_body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw_body)
    except (ValueError, TypeError) as exc:
        raise WebhookRejected("malformed webhook body") from exc
    if not isinstance(data, dict):
        raise WebhookRejected("webhook body is not an object")
    return data


def _status_value(body: dict[str, Any]) -> dict[str, Any] | None:
    entries = body.get("entry")
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        changes = entry.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes:
            if not isinstance(change, dict):
                continue
            value = change.get("value")
            if isinstance(value, dict) and isinstance(value.get("statuses"), list):
                return value
    return None


def _phone_number_id(body: dict[str, Any]) -> str | None:
    value = _status_value(body)
    if value is None:
        return None
    metadata = value.get("metadata")
    if not isinstance(metadata, dict):
        return None
    raw = metadata.get("phone_number_id")
    return raw if isinstance(raw, str) else None


def _whatsapp_message_id(body: dict[str, Any]) -> str | None:
    value = _status_value(body)
    if value is None:
        return None
    statuses = value.get("statuses") or []
    if not statuses or not isinstance(statuses[0], dict):
        return None
    raw = statuses[0].get("id")
    return raw if isinstance(raw, str) else None


def _whatsapp_status(body: dict[str, Any]) -> str | None:
    value = _status_value(body)
    if value is None:
        return None
    statuses = value.get("statuses") or []
    if not statuses or not isinstance(statuses[0], dict):
        return None
    raw = statuses[0].get("status")
    return raw if isinstance(raw, str) else None


def _hmac_sha256_hex(secret: str, raw_body: bytes) -> str:
    return hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()


class WhatsAppWebhookVerifier:
    """Verify ``X-Hub-Signature-256`` against each configured WhatsApp account's app secret.

    The (tenant, account) origin is resolved from the *authenticated* integration whose secret
    verifies — never from the body. The body's ``phone_number_id`` is used only to disambiguate
    which account's secret to try.
    """

    def __init__(self, integrations: IntegrationConfigRepository, credentials: CredentialResolver) -> None:
        self._integrations = integrations
        self._credentials = credentials

    async def verify(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedWebhook:
        signature = headers.get("X-Hub-Signature-256", "")
        if not signature.startswith("sha256="):
            raise WebhookRejected("missing X-Hub-Signature-256")
        expected = signature[len("sha256="):]
        body = _parse_json(raw_body)
        phone_number_id = _phone_number_id(body)
        if phone_number_id is None:
            raise WebhookRejected("missing phone_number_id")
        for config in await self._integrations.list_enabled("whatsapp"):
            if config.account_id != phone_number_id:
                continue
            secret = self._credentials.resolve(ProviderAccountRef("whatsapp", config.tenant_id, config.account_id))
            if secret is None:
                continue
            if hmac.compare_digest(_hmac_sha256_hex(secret, raw_body), expected):
                message_id = _whatsapp_message_id(body)
                status = _whatsapp_status(body) or ""
                event_id = f"{message_id}:{status}" if message_id else ""
                return VerifiedWebhook("whatsapp", config.tenant_id, config.account_id,
                                       event_id, "message_status", raw_body)
        raise WebhookRejected("invalid X-Hub-Signature-256")


def normalize_whatsapp(verified: VerifiedWebhook) -> ExternalEvent:
    """Map a WhatsApp message status to a canonical outcome. ``sent`` → no transition."""
    body = _parse_json(verified.raw_body)
    message_id = _whatsapp_message_id(body)
    if not message_id:
        raise WebhookRejected("whatsapp status without message id")
    status = _whatsapp_status(body)
    outcome = _WHATSAPP_OUTCOMES.get(status or "", ExternalOutcome.UNKNOWN)
    return ExternalEvent(resource_id=message_id, outcome=outcome)
