"""Razorpay payment effect adapter.

Verified against the current Razorpay Orders API:

- **idempotency = PARTIAL** — the ``receipt`` field is treated by Razorpay as an idempotency
  key: a second ``POST /v1/orders`` with the same ``receipt`` is *rejected* (400 with
  ``error.field == "receipt"``), not replayed. The adapter detects that rejection and returns
  UNKNOWN (verify via reconciliation) — never blind-success and never blind-retry.
- **reconciliation = STRONG** — ``GET /v1/orders/{id}`` (server reference) or
  ``GET /v1/orders?receipt={receipt}`` (client-derived lookup, so an ambiguous create can still
  be resolved after a lost response). Lookup key is CLIENT_DERIVED.
- **async_acceptance = true** — a 200 on create means the *order* was created, not that money
  moved; the adapter returns ACCEPTED, never SUCCEEDED.
- **Monetary invariants** — ``amount`` (positive integer, paise) and ``currency`` (3-letter)
  are validated on send and re-verified on reconciliation; a mismatch is DRIFT, never success.
  An order is MATCH (→ DONE) only when the provider reports ``status == "paid"``.

Credentials are resolved by the trusted ``CredentialResolver`` as ``key_id:key_secret`` (Razorpay
HTTP Basic auth) — never from the payload, never stored in results/errors/logs.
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

_ORDERS_PATH = "/v1/orders"


def _receipt(intent: EffectIntent) -> str:
    """Deterministic receipt (≤40 chars) derived from the internal effect identity.

    Keyed on ``effect_id.key`` (``event_id:effect_type``) — NOT the payload fingerprint — so a
    retry of the same effect carries the same receipt (idempotent provider key) while two
    distinct logical payments (even with identical amount/currency) never collide.
    """
    return hashlib.sha256(intent.effect_id.key.encode()).hexdigest()[:40]


def _amount(intent: EffectIntent) -> int:
    amount = intent.payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise NonRetryableEffectError("payment.request requires a positive integer 'amount' (paise)")
    return amount


def _currency(intent: EffectIntent) -> str:
    currency = intent.payload.get("currency", "INR")
    if not isinstance(currency, str) or len(currency) != 3:
        raise NonRetryableEffectError("payment.request requires a 3-letter 'currency'")
    return currency.upper()


def _order_body(intent: EffectIntent, receipt: str) -> dict[str, Any]:
    return {
        "amount": _amount(intent),
        "currency": _currency(intent),
        "receipt": receipt,
        "notes": {"effectKey": intent.effect_id.key},
    }


def _matches(intent: EffectIntent, order: dict[str, Any], receipt: str, *, amount: int, currency: str) -> bool:
    """The order is exactly the one we asked for (monetary + identity invariants)."""
    notes = order.get("notes") or {}
    return (
        order.get("amount") == amount
        and (order.get("currency") or "").upper() == currency
        and order.get("receipt") == receipt
        and notes.get("effectKey") == intent.effect_id.key
    )


def _verdict(intent: EffectIntent, order: dict[str, Any], receipt: str, *, amount: int, currency: str) -> ReconciliationOutcome:
    order_id = order.get("id")
    if not _matches(intent, order, receipt, amount=amount, currency=currency):
        return ReconciliationOutcome(ReconciliationVerdict.DRIFT, provider_reference=order_id,
                                     detail={"reason": "monetary or identity mismatch"})
    status = order.get("status")
    if status == "paid":
        return ReconciliationOutcome(ReconciliationVerdict.MATCH, provider_reference=order_id)
    if status == "failed":
        return ReconciliationOutcome(ReconciliationVerdict.FAILED, provider_reference=order_id)
    return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, provider_reference=order_id,
                                 detail={"reason": f"order status {status!r}"})


def _error_field(response: httpx.Response) -> str | None:
    try:
        data = response.json()
    except ValueError:
        return None
    err = (data or {}).get("error")
    if isinstance(err, dict):
        field = err.get("field")
        return field if isinstance(field, str) else None
    return None


class RazorpayAdapter:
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

    def _auth(self, intent: EffectIntent) -> tuple[str, str]:
        account = intent.account_ref
        credential = self._credentials.resolve(account)
        if credential is None:
            raise NonRetryableEffectError(f"no credentials for provider account {account.account_id!r}")
        key_id, sep, key_secret = credential.partition(":")
        if not key_id or not sep or not key_secret:
            raise NonRetryableEffectError("razorpay credential must be 'key_id:key_secret'")
        return key_id, key_secret

    async def handle(self, intent: EffectIntent) -> EffectResult:
        key = self._breaker_key(intent)
        if self._breaker is not None and not self._breaker.allow(key):
            raise RetryableEffectError("circuit open — request not sent")

        key_id, key_secret = self._auth(intent)
        receipt = _receipt(intent)
        body = _order_body(intent, receipt)
        url = f"{self._base}{_ORDERS_PATH}"
        try:
            response = await self._client.post(url, json=body, auth=httpx.BasicAuth(key_id, key_secret))
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            self._record_failure(key)
            raise RetryableEffectError("connection failed before the request was sent") from exc
        except (httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            self._record_failure(key)
            raise AmbiguousEffectError("request may have been transmitted") from exc

        if response.status_code == 200:
            self._record_success(key)
            order = response.json() or {}
            order_id = order.get("id")
            amount = _amount(intent)
            currency = _currency(intent)
            if not _matches(intent, order, receipt, amount=amount, currency=currency):
                return EffectResult(intent.effect_id, EffectStatus.UNKNOWN, provider_reference=order_id,
                                    detail={"reason": "created order does not match effect"})
            # 200 = order created, NOT payment captured → ACCEPTED (never SUCCEEDED)
            return EffectResult(intent.effect_id, EffectStatus.ACCEPTED, provider_reference=order_id)
        if response.status_code == 429:  # rate limit is transient → retry, do not drop the effect
            self._record_failure(key)
            raise RetryableEffectError(f"razorpay rate limited: {response.status_code}")
        if 400 <= response.status_code < 500:
            if _error_field(response) == "receipt":
                # duplicate receipt → the order already exists → verify, never blind-success
                return EffectResult(intent.effect_id, EffectStatus.UNKNOWN,
                                    detail={"reason": "receipt already exists"})
            raise NonRetryableEffectError(f"razorpay rejected the request: {response.status_code}")
        if response.status_code >= 500:
            self._record_failure(key)
            raise RetryableEffectError(f"razorpay backend error: {response.status_code}")
        raise AmbiguousEffectError(f"unexpected razorpay response: {response.status_code}")

    async def read_observed(self, intent: EffectIntent, provider_reference: str | None = None) -> ReconciliationOutcome:
        try:
            key_id, key_secret = self._auth(intent)
        except NonRetryableEffectError:
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": "no credentials"})
        try:
            amount = _amount(intent)
            currency = _currency(intent)
        except NonRetryableEffectError as exc:
            return ReconciliationOutcome(ReconciliationVerdict.FAILED, detail={"reason": str(exc)})
        receipt = _receipt(intent)
        auth = httpx.BasicAuth(key_id, key_secret)

        if provider_reference is not None:
            url = f"{self._base}{_ORDERS_PATH}/{provider_reference}"
            try:
                response = await self._client.get(url, auth=auth)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout,
                    httpx.PoolTimeout, httpx.ReadError, httpx.RemoteProtocolError) as exc:
                return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": str(exc)})
            if response.status_code == 200:
                return _verdict(intent, response.json() or {}, receipt, amount=amount, currency=currency)
            if response.status_code == 404:
                return ReconciliationOutcome(ReconciliationVerdict.MISSING)
            if 400 <= response.status_code < 500:
                return ReconciliationOutcome(ReconciliationVerdict.FAILED, detail={"reason": f"{response.status_code}"})
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": f"{response.status_code}"})

        # No server reference (ambiguous create) → look up by client-derived receipt.
        url = f"{self._base}{_ORDERS_PATH}"
        try:
            response = await self._client.get(url, params={"receipt": receipt}, auth=auth)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout,
                httpx.PoolTimeout, httpx.ReadError, httpx.RemoteProtocolError) as exc:
            return ReconciliationOutcome(ReconciliationVerdict.UNKNOWN, detail={"reason": str(exc)})
        if response.status_code == 200:
            items = (response.json() or {}).get("items") or []
            for order in items:
                if order.get("receipt") == receipt:
                    return _verdict(intent, order, receipt, amount=amount, currency=currency)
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


# --- webhook ingestion (Phase 3): verify + normalize ---


def _rzp_parse_json(raw_body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw_body)
    except (ValueError, TypeError) as exc:
        raise WebhookRejected("malformed webhook body") from exc
    if not isinstance(data, dict):
        raise WebhookRejected("webhook body is not an object")
    return data


def _payment_entity(body: dict[str, Any]) -> dict[str, Any]:
    payload = body.get("payload")
    if not isinstance(payload, dict):
        return {}
    payment = payload.get("payment")
    if not isinstance(payment, dict):
        return {}
    entity = payment.get("entity")
    return entity if isinstance(entity, dict) else {}


def _event_type(body: dict[str, Any]) -> str:
    event = body.get("event")
    return event if isinstance(event, str) else ""


def _rzp_hmac_sha256_hex(secret: str, raw_body: bytes) -> str:
    return hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()


class RazorpayWebhookVerifier:
    """Verify ``X-Razorpay-Signature`` (HMAC-SHA256 raw body) against each configured account.

    Each Razorpay account's webhook secret is its ``key_secret``; the (tenant, account) whose
    secret verifies is the authenticated origin — never derived from the body.
    """

    def __init__(self, integrations: IntegrationConfigRepository, credentials: CredentialResolver) -> None:
        self._integrations = integrations
        self._credentials = credentials

    async def verify(self, headers: Mapping[str, str], raw_body: bytes) -> VerifiedWebhook:
        signature = headers.get("X-Razorpay-Signature", "")
        if not signature:
            raise WebhookRejected("missing X-Razorpay-Signature")
        body = _rzp_parse_json(raw_body)
        event_type = _event_type(body)
        for config in await self._integrations.list_enabled("razorpay"):
            credential = self._credentials.resolve(ProviderAccountRef("razorpay", config.tenant_id, config.account_id))
            if credential is None:
                continue
            _key_id, _sep, key_secret = credential.partition(":")
            if not key_secret:
                continue
            if hmac.compare_digest(_rzp_hmac_sha256_hex(key_secret, raw_body), signature):
                payment_id = _payment_entity(body).get("id") or ""
                event_id = headers.get("X-Razorpay-Event-Id") or f"{event_type}:{payment_id}"
                return VerifiedWebhook("razorpay", config.tenant_id, config.account_id,
                                       event_id, event_type, raw_body)
        raise WebhookRejected("invalid X-Razorpay-Signature")


def normalize_razorpay(verified: VerifiedWebhook) -> ExternalEvent:
    """Map a payment event to a canonical outcome with monetary/identity facts.

    Only ``payment.captured`` (SUCCEEDED, with amount+currency+effectKey facts) and
    ``payment.failed`` (FAILED) resolve an effect. Everything else (refunds, subscription
    events) is read-only → UNKNOWN (no transition).
    """
    body = _rzp_parse_json(verified.raw_body)
    event_type = _event_type(body) or verified.event_type
    entity = _payment_entity(body)
    if event_type == "payment.captured":
        order_id = entity.get("order_id")
        if not order_id:
            raise WebhookRejected("payment.captured without order_id")
        currency = entity.get("currency")
        facts = {
            "amount": entity.get("amount"),
            "currency": currency.upper() if isinstance(currency, str) else currency,
            "effectKey": (entity.get("notes") or {}).get("effectKey"),
        }
        return ExternalEvent(resource_id=order_id, outcome=ExternalOutcome.SUCCEEDED, facts=facts)
    if event_type == "payment.failed":
        order_id = entity.get("order_id")
        if not order_id:
            raise WebhookRejected("payment.failed without order_id")
        return ExternalEvent(resource_id=order_id, outcome=ExternalOutcome.FAILED)
    return ExternalEvent(resource_id="", outcome=ExternalOutcome.UNKNOWN)
