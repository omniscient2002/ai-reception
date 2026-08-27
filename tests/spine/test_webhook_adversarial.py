"""Phase 3 adversarial tests — attack every trust boundary and state transition."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from spine.adapters.effects.razorpay import RazorpayWebhookVerifier, normalize_razorpay
from spine.adapters.effects.whatsapp import WhatsAppWebhookVerifier, normalize_whatsapp
from spine.domain.effects import EffectId
from spine.domain.webhooks import WebhookRejected
from spine.infra.effects_repo import EffectStateRepository
from spine.infra.integrations import SqlIntegrationConfigRepository
from spine.infra.models import EffectAttemptRow, EffectStateRow, IntegrationConfigRow, WebhookInboxRow
from spine.infra.webhook_processor import WebhookProcessor
from spine.infra.webhook_repo import WebhookInboxRepository


class _Credentials:
    def __init__(self, secrets: dict[tuple, str]) -> None:
        self._secrets = secrets

    def resolve(self, account) -> str | None:
        return self._secrets.get((account.provider, account.account_id))


class _Normalizer:
    def __init__(self, fn) -> None:
        self._fn = fn

    def normalize(self, verified):
        return self._fn(verified)


def _sign(secret: str, raw: bytes) -> str:
    return hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()


async def _seed_config(spine_session_factory, tenant, provider, account_id) -> None:
    async with spine_session_factory() as s:
        s.add(IntegrationConfigRow(tenant_id=tenant, provider=provider, account_id=account_id))
        await s.commit()


async def _seed_effect(spine_session_factory, *, tenant, provider, account_id, effect_type,
                       ref, payload=None, status="PENDING_EXTERNAL") -> str:
    event_id = uuid4()
    effect_key = EffectId(event_id, effect_type).key
    async with spine_session_factory() as s:
        s.add(EffectStateRow(effect_key=effect_key, tenant_id=tenant, event_id=event_id,
                             effect_type=effect_type, provider=provider,
                             provider_idempotency_key="pk", account_id=account_id,
                             desired_outcome="SUCCESS", payload=payload or {}, status=status))
        s.add(EffectAttemptRow(tenant_id=tenant, effect_key=effect_key, attempt_number=1,
                               observed_status="ACCEPTED", provider_reference=ref))
        await s.commit()
    return effect_key


async def _status(spine_session_factory, effect_key: str) -> str:
    async with spine_session_factory() as s:
        row = await s.get(EffectStateRow, effect_key)
        return row.status


def _wa_processor(spine_session_factory, secrets):
    verifier = WhatsAppWebhookVerifier(SqlIntegrationConfigRepository(spine_session_factory), _Credentials(secrets))
    return WebhookProcessor(WebhookInboxRepository(spine_session_factory), verifier,
                            _Normalizer(normalize_whatsapp), EffectStateRepository(spine_session_factory),
                            now=lambda: datetime.now(UTC))


def _rzp_processor(spine_session_factory, secrets):
    verifier = RazorpayWebhookVerifier(SqlIntegrationConfigRepository(spine_session_factory), _Credentials(secrets))
    return WebhookProcessor(WebhookInboxRepository(spine_session_factory), verifier,
                            _Normalizer(normalize_razorpay), EffectStateRepository(spine_session_factory),
                            now=lambda: datetime.now(UTC))


def _wa_body(phone_number_id: str, message_id: str, status: str) -> bytes:
    return json.dumps({
        "entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": phone_number_id},
            "statuses": [{"id": message_id, "status": status}],
        }}]}],
    }).encode()


def _wa_headers(secret: str, raw: bytes) -> dict[str, str]:
    return {"X-Hub-Signature-256": f"sha256={_sign(secret, raw)}"}


def _rzp_body(event: str, *, order_id: str, amount: int = 50000, currency: str = "INR",
              effect_key: str = "", payment_id: str = "pay_1") -> bytes:
    return json.dumps({"event": event, "payload": {"payment": {"entity": {
        "id": payment_id, "order_id": order_id, "amount": amount, "currency": currency,
        "status": "captured", "notes": {"effectKey": effect_key},
    }}}}).encode()


def _rzp_headers(secret: str, raw: bytes, event_id: str = "evt-1") -> dict[str, str]:
    return {"X-Razorpay-Signature": _sign(secret, raw), "X-Razorpay-Event-Id": event_id}


# --- authentication ---

@pytest.mark.asyncio
async def test_modified_raw_body_rejected(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    raw = _wa_body("12345", "wamid.X", "delivered")
    headers = _wa_headers("app-secret", raw)
    tampered = raw.replace(b"delivered", b"read")  # flip bytes, keep the old signature
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    with pytest.raises(WebhookRejected):
        await processor.accept(headers, tampered)


@pytest.mark.asyncio
async def test_reserialized_body_rejected(spine_session_factory) -> None:
    """Same JSON semantics but different bytes → signature mismatch → rejected (raw-body verify)."""
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    # Build a body with non-compact whitespace, then reserialize to compact.
    raw = json.dumps({
        "entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": "12345"},
            "statuses": [{"id": "wamid.X", "status": "delivered"}],
        }}]}],
    }, indent=2).encode()
    headers = _wa_headers("app-secret", raw)
    reserialized = json.dumps(json.loads(raw)).encode()
    assert reserialized != raw
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    with pytest.raises(WebhookRejected):
        await processor.accept(headers, reserialized)


@pytest.mark.asyncio
async def test_forged_body_tenant_and_account_fields_ignored(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")
    # extra forged fields in the signed body do not change the authenticated origin
    raw = json.dumps({
        "tenant_id": "forged", "account_id": "forged", "integration_id": "forged", "effect_id": "forged",
        "entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": "12345"},
            "statuses": [{"id": "wamid.X", "status": "delivered"}],
        }}]}],
    }).encode()
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    await processor.accept(_wa_headers("app-secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"


# --- dedupe / replay ---

@pytest.mark.asyncio
async def test_replay_100_times_single_row_and_transition(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")
    raw = _wa_body("12345", "wamid.X", "delivered")
    headers = _wa_headers("app-secret", raw)
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    for _ in range(100):
        await processor.accept(headers, raw)
    await processor.process_due()
    async with spine_session_factory() as s:
        rows = (await s.execute(select(WebhookInboxRow))).scalars().all()
        assert len(rows) == 1
    assert await _status(spine_session_factory, key) == "DONE"


# --- monotonic / terminal protection ---

@pytest.mark.asyncio
async def test_terminal_state_never_regresses(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X",
                             status="FAILED")
    raw = _wa_body("12345", "wamid.X", "delivered")
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    await processor.accept(_wa_headers("app-secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "FAILED"


# --- out-of-order ---

@pytest.mark.asyncio
async def test_whatsapp_out_of_order_failed_then_delivered(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    for status in ("failed", "delivered"):
        raw = _wa_body("12345", "wamid.X", status)
        await processor.accept(_wa_headers("app-secret", raw), raw)
        await processor.process_due()
    assert await _status(spine_session_factory, key) == "FAILED"


@pytest.mark.asyncio
async def test_whatsapp_sent_then_delivered(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    for status in ("sent", "delivered"):
        raw = _wa_body("12345", "wamid.X", status)
        await processor.accept(_wa_headers("app-secret", raw), raw)
        await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"


# --- razorpay out-of-order ---

@pytest.mark.asyncio
async def test_razorpay_captured_then_failed_does_not_regress(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_1",
                             payload={"amount": 50000, "currency": "INR"})
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "k:s"})
    raw_c = _rzp_body("payment.captured", order_id="order_1", effect_key=key)
    await processor.accept(_rzp_headers("s", raw_c), raw_c)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"
    raw_f = _rzp_body("payment.failed", order_id="order_1")
    await processor.accept(_rzp_headers("s", raw_f, event_id="evt-2"), raw_f)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"


@pytest.mark.asyncio
async def test_razorpay_failed_then_captured_does_not_regress(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_1",
                             payload={"amount": 50000, "currency": "INR"})
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "k:s"})
    raw_f = _rzp_body("payment.failed", order_id="order_1")
    await processor.accept(_rzp_headers("s", raw_f, event_id="evt-1"), raw_f)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "FAILED"
    raw_c = _rzp_body("payment.captured", order_id="order_1", effect_key=key)
    await processor.accept(_rzp_headers("s", raw_c, event_id="evt-2"), raw_c)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "FAILED"


# --- cross-provider isolation ---

@pytest.mark.asyncio
async def test_whatsapp_event_cannot_resolve_razorpay_effect(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_1",
                             payload={"amount": 50000, "currency": "INR"})
    raw = _wa_body("12345", "order_1", "delivered")  # message id collides with razorpay's ref
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "sa"})
    await processor.accept(_wa_headers("sa", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"


# --- monetary ---

@pytest.mark.asyncio
async def test_razorpay_wrong_currency_escalates(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_1",
                             payload={"amount": 50000, "currency": "INR"})
    raw = _rzp_body("payment.captured", order_id="order_1", currency="USD", effect_key=key)
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "k:s"})
    await processor.accept(_rzp_headers("s", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "ESCALATED"


@pytest.mark.asyncio
async def test_razorpay_lowercase_currency_effect_still_resolves(spine_session_factory) -> None:
    """A lowercased currency in the effect payload must not cause a false DRIFT."""
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_1",
                             payload={"amount": 50000, "currency": "inr"})
    raw = _rzp_body("payment.captured", order_id="order_1", currency="INR", effect_key=key)
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "k:s"})
    await processor.accept(_rzp_headers("s", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"


# --- fuzz / malformed ---

@pytest.mark.asyncio
async def test_fuzz_non_json_bodies_rejected_no_persist(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "k:s"})
    for body in [b"", b"{", b"null", b"[]", b"[1,2,3]", b'"hello"']:
        with pytest.raises(WebhookRejected):
            await processor.accept(_rzp_headers("s", body), body)
    async with spine_session_factory() as s:
        assert (await s.execute(select(WebhookInboxRow))).scalars().all() == []


@pytest.mark.asyncio
async def test_fuzz_malformed_semantics_no_effect_mutation(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_1",
                             payload={"amount": 50000, "currency": "INR"})
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "k:s"})
    bodies = [b'{"event": "payment.captured", "payload": null}',
              b'{"event": "payment.captured", "payload": {"payment": null}}',
              b'{"event": "payment.captured", "payload": {"payment": {"entity": null}}}',
              b'{"event": 123}',
              b'{"event": "unknown.event", "payload": {}}']
    for body in bodies:
        await processor.accept(_rzp_headers("s", body), body)  # valid JSON dict + valid sig
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"  # never mutated
