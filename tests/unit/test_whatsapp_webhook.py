"""Unit tests for WhatsApp webhook verification + normalization (no network/DB)."""

from __future__ import annotations

import hashlib
import hmac
import json
from uuid import uuid4

import pytest

from spine.adapters.effects.whatsapp import WhatsAppWebhookVerifier, normalize_whatsapp
from spine.domain.effects import IntegrationConfig
from spine.domain.webhooks import ExternalOutcome, WebhookRejected

SECRET_A = "app-secret-a"  # noqa: S105
SECRET_B = "app-secret-b"  # noqa: S105


def _config(tenant_id, account_id) -> IntegrationConfig:
    return IntegrationConfig(integration_id=uuid4(), tenant_id=tenant_id,
                             provider="whatsapp", account_id=account_id, enabled=True)


class _Integrations:
    def __init__(self, configs: list[IntegrationConfig]) -> None:
        self._configs = configs

    async def list_enabled(self, provider: str) -> list[IntegrationConfig]:
        return [c for c in self._configs if c.provider == provider]


class _Credentials:
    def __init__(self, secrets: dict[tuple, str]) -> None:
        self._secrets = secrets

    def resolve(self, account) -> str | None:
        return self._secrets.get((account.provider, account.account_id))


def _sign(secret: str, raw: bytes) -> str:
    return hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


def _body(phone_number_id: str, message_id: str, status: str) -> bytes:
    return json.dumps({
        "object": "whatsapp_business_account",
        "entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": phone_number_id},
            "statuses": [{"id": message_id, "status": status}],
        }}]}],
    }).encode()


def _headers(secret: str, raw: bytes) -> dict[str, str]:
    return {"X-Hub-Signature-256": f"sha256={_sign(secret, raw)}"}


async def _verify(configs, secrets, phone, message_id, status, sign_secret) -> None:
    raw = _body(phone, message_id, status)
    verifier = WhatsAppWebhookVerifier(_Integrations(configs), _Credentials(secrets))
    return await verifier.verify(_headers(sign_secret, raw), raw)


@pytest.mark.asyncio
async def test_valid_signature_resolves_account() -> None:
    tenant = uuid4()
    verified = await _verify([_config(tenant, "12345")], {("whatsapp", "12345"): SECRET_A},
                             "12345", "wamid.X", "delivered", SECRET_A)
    assert verified.provider == "whatsapp"
    assert verified.tenant_id == tenant
    assert verified.account_id == "12345"
    assert verified.event_id == "wamid.X:delivered"


@pytest.mark.asyncio
async def test_invalid_signature_rejected() -> None:
    tenant = uuid4()
    with pytest.raises(WebhookRejected):
        await _verify([_config(tenant, "12345")], {("whatsapp", "12345"): SECRET_A},
                      "12345", "wamid.X", "delivered", "wrong-secret")


@pytest.mark.asyncio
async def test_missing_signature_rejected() -> None:
    raw = _body("12345", "wamid.X", "delivered")
    verifier = WhatsAppWebhookVerifier(_Integrations([_config(uuid4(), "12345")]),
                                       _Credentials({("whatsapp", "12345"): SECRET_A}))
    with pytest.raises(WebhookRejected):
        await verifier.verify({}, raw)


@pytest.mark.asyncio
async def test_cross_account_signature_cannot_authenticate() -> None:
    """A body claiming account A but signed with account B's secret is rejected."""
    tenant_a, tenant_b = uuid4(), uuid4()
    configs = [_config(tenant_a, "12345"), _config(tenant_b, "67890")]
    secrets = {("whatsapp", "12345"): SECRET_A, ("whatsapp", "67890"): SECRET_B}
    raw = _body("12345", "wamid.X", "delivered")
    verifier = WhatsAppWebhookVerifier(_Integrations(configs), _Credentials(secrets))
    with pytest.raises(WebhookRejected):
        await verifier.verify(_headers(SECRET_B, raw), raw)  # B signs an event claiming A


@pytest.mark.asyncio
async def test_unconfigured_phone_number_rejected() -> None:
    tenant = uuid4()
    with pytest.raises(WebhookRejected):
        await _verify([_config(tenant, "12345")], {("whatsapp", "12345"): SECRET_A},
                      "99999", "wamid.X", "delivered", SECRET_A)


@pytest.mark.asyncio
async def test_missing_phone_number_id_rejected() -> None:
    """Without the (authenticated) phone_number_id the account is ambiguous → reject."""
    tenant_a, tenant_b = uuid4(), uuid4()
    configs = [_config(tenant_a, "12345"), _config(tenant_b, "67890")]
    secrets = {("whatsapp", "12345"): SECRET_A, ("whatsapp", "67890"): SECRET_A}  # shared secret
    raw = json.dumps({
        "entry": [{"changes": [{"value": {
            "statuses": [{"id": "wamid.X", "status": "delivered"}],  # no metadata.phone_number_id
        }}]}],
    }).encode()
    verifier = WhatsAppWebhookVerifier(_Integrations(configs), _Credentials(secrets))
    with pytest.raises(WebhookRejected):
        await verifier.verify(_headers(SECRET_A, raw), raw)


def _norm(phone, message_id, status) -> ExternalOutcome:
    raw = _body(phone, message_id, status)
    from spine.domain.webhooks import VerifiedWebhook

    verified = VerifiedWebhook("whatsapp", uuid4(), phone, f"{message_id}:{status}", "message_status", raw)
    return normalize_whatsapp(verified).outcome


def test_normalize_delivered_is_succeeded() -> None:
    assert _norm("12345", "wamid.X", "delivered") is ExternalOutcome.SUCCEEDED


def test_normalize_read_is_succeeded() -> None:
    assert _norm("12345", "wamid.X", "read") is ExternalOutcome.SUCCEEDED


def test_normalize_failed_is_failed() -> None:
    assert _norm("12345", "wamid.X", "failed") is ExternalOutcome.FAILED


def test_normalize_sent_is_pending() -> None:
    assert _norm("12345", "wamid.X", "sent") is ExternalOutcome.PENDING


def test_normalize_unknown_status_is_unknown() -> None:
    assert _norm("12345", "wamid.X", "weird") is ExternalOutcome.UNKNOWN


def test_normalize_missing_message_id_rejected() -> None:
    raw = json.dumps({"entry": [{"changes": [{"value": {"statuses": [{"status": "delivered"}]}}]}]}).encode()
    from spine.domain.webhooks import VerifiedWebhook

    verified = VerifiedWebhook("whatsapp", uuid4(), "12345", "x", "message_status", raw)
    with pytest.raises(WebhookRejected):
        normalize_whatsapp(verified)


def test_normalize_nonstring_status_does_not_crash() -> None:
    """A malformed (non-string) status must not crash the boundary; it degrades to UNKNOWN."""
    body = {
        "entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": "12345"},
            "statuses": [{"id": "wamid.X", "status": {"weird": 1}}],
        }}]}],
    }
    raw = json.dumps(body).encode()
    from spine.domain.webhooks import VerifiedWebhook

    verified = VerifiedWebhook("whatsapp", uuid4(), "12345", "e", "message_status", raw)
    event = normalize_whatsapp(verified)
    assert event.outcome is ExternalOutcome.UNKNOWN


def test_normalize_nonlist_entry_does_not_crash() -> None:
    raw = json.dumps({"entry": {"not": "a list"}}).encode()
    from spine.domain.webhooks import VerifiedWebhook

    verified = VerifiedWebhook("whatsapp", uuid4(), "12345", "e", "message_status", raw)
    with pytest.raises(WebhookRejected):
        normalize_whatsapp(verified)
