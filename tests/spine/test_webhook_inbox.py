"""Integration: durable webhook inbox + generic processor (verify→persist→dedupe→claim→
correlate→ownership→fenced transition→mark processed)."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from spine.adapters.effects.razorpay import RazorpayWebhookVerifier, normalize_razorpay
from spine.adapters.effects.whatsapp import WhatsAppWebhookVerifier, normalize_whatsapp
from spine.domain.effects import EffectId
from spine.domain.webhooks import WebhookRejected
from spine.infra.effects_repo import EffectStateRepository
from spine.infra.integrations import SqlIntegrationConfigRepository
from spine.infra.models import (
    EffectAttemptRow,
    EffectStateRow,
    IntegrationConfigRow,
    WebhookInboxRow,
)
from spine.infra.rls import bind_tenant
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
        s.add(EffectStateRow(
            effect_key=effect_key, tenant_id=tenant, event_id=event_id, effect_type=effect_type,
            provider=provider, provider_idempotency_key="pk", account_id=account_id,
            desired_outcome="SUCCESS", payload=payload or {}, status=status,
        ))
        s.add(EffectAttemptRow(tenant_id=tenant, effect_key=effect_key, attempt_number=1,
                               observed_status="ACCEPTED", provider_reference=ref))
        await s.commit()
    return effect_key


async def _status(spine_session_factory, effect_key: str) -> str:
    async with spine_session_factory() as s:
        row = await s.get(EffectStateRow, effect_key)
        return row.status


def _wa_processor(spine_session_factory, secrets):
    verifier = WhatsAppWebhookVerifier(SqlIntegrationConfigRepository(spine_session_factory),
                                       _Credentials(secrets))
    return WebhookProcessor(WebhookInboxRepository(spine_session_factory), verifier,
                            _Normalizer(normalize_whatsapp), EffectStateRepository(spine_session_factory),
                            now=lambda: datetime.now(UTC))


def _rzp_processor(spine_session_factory, secrets):
    verifier = RazorpayWebhookVerifier(SqlIntegrationConfigRepository(spine_session_factory),
                                       _Credentials(secrets))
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


# --- WhatsApp ---

@pytest.mark.asyncio
async def test_whatsapp_delivered_resolves_to_done(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")

    raw = _wa_body("12345", "wamid.X", "delivered")
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    assert await processor.accept(_wa_headers("app-secret", raw), raw) is True
    assert await processor.process_due() == 1
    assert await _status(spine_session_factory, key) == "DONE"


@pytest.mark.asyncio
async def test_whatsapp_failed_resolves_to_failed(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")

    raw = _wa_body("12345", "wamid.X", "failed")
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    await processor.accept(_wa_headers("app-secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "FAILED"


@pytest.mark.asyncio
async def test_duplicate_delivery_is_a_noop(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")

    raw = _wa_body("12345", "wamid.X", "delivered")
    headers = _wa_headers("app-secret", raw)
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    assert await processor.accept(headers, raw) is True
    assert await processor.accept(headers, raw) is False  # duplicate
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"

    async with spine_session_factory() as s:
        rows = (await s.execute(select(WebhookInboxRow))).scalars().all()
        assert len(rows) == 1


@pytest.mark.asyncio
async def test_concurrent_duplicate_delivery_is_safe(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")

    raw = _wa_body("12345", "wamid.X", "delivered")
    headers = _wa_headers("app-secret", raw)
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    results = await asyncio.gather(*[processor.accept(headers, raw) for _ in range(10)])
    assert results.count(True) == 1  # exactly one accepted

    async with spine_session_factory() as s:
        rows = (await s.execute(select(WebhookInboxRow))).scalars().all()
        assert len(rows) == 1

    await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"


@pytest.mark.asyncio
async def test_cross_tenant_event_cannot_resolve_effect(spine_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    await _seed_config(spine_session_factory, tenant_a, "whatsapp", "12345")
    await _seed_config(spine_session_factory, tenant_b, "whatsapp", "67890")
    key = await _seed_effect(spine_session_factory, tenant=tenant_b, provider="whatsapp",
                             account_id="67890", effect_type="whatsapp.send", ref="wamid.X")

    raw = _wa_body("12345", "wamid.X", "delivered")  # tenant A's account, A's signature
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret-a",
                                                      ("whatsapp", "67890"): "app-secret-b"})
    await processor.accept(_wa_headers("app-secret-a", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"  # untouched


@pytest.mark.asyncio
async def test_wrong_resource_id_is_unmatched(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")

    raw = _wa_body("12345", "wamid.DIFFERENT", "delivered")
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    await processor.accept(_wa_headers("app-secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"


@pytest.mark.asyncio
async def test_stale_event_cannot_regress_terminal_state(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X",
                             status="DONE")  # already terminal

    raw = _wa_body("12345", "wamid.X", "failed")  # stale/replayed "failed" event
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    await processor.accept(_wa_headers("app-secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"  # not regressed to FAILED


@pytest.mark.asyncio
async def test_invalid_signature_rejected_no_row(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    raw = _wa_body("12345", "wamid.X", "delivered")
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    with pytest.raises(WebhookRejected):
        await processor.accept(_wa_headers("wrong-secret", raw), raw)
    async with spine_session_factory() as s:
        assert (await s.execute(select(WebhookInboxRow))).scalars().all() == []


# --- Razorpay ---

@pytest.mark.asyncio
async def test_razorpay_captured_verifies_invariants_then_done(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_123",
                             payload={"amount": 50000, "currency": "INR"})

    raw = _rzp_body("payment.captured", order_id="order_123", amount=50000, currency="INR",
                    effect_key=key)
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "rzp_key:rzp_secret"})
    await processor.accept(_rzp_headers("rzp_secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "DONE"


@pytest.mark.asyncio
async def test_razorpay_amount_mismatch_escalates_never_done(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_123",
                             payload={"amount": 50000, "currency": "INR"})

    raw = _rzp_body("payment.captured", order_id="order_123", amount=1, currency="INR",
                    effect_key=key)
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "rzp_key:rzp_secret"})
    await processor.accept(_rzp_headers("rzp_secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "ESCALATED"


@pytest.mark.asyncio
async def test_razorpay_effect_key_mismatch_escalates(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_123",
                             payload={"amount": 50000, "currency": "INR"})

    raw = _rzp_body("payment.captured", order_id="order_123", amount=50000, currency="INR",
                    effect_key="SOMEONE-ELSES-KEY")
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "rzp_key:rzp_secret"})
    await processor.accept(_rzp_headers("rzp_secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "ESCALATED"


@pytest.mark.asyncio
async def test_razorpay_refund_is_read_only(spine_session_factory) -> None:
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "razorpay", "rzp_acct")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="razorpay",
                             account_id="rzp_acct", effect_type="payment.request", ref="order_123",
                             payload={"amount": 50000, "currency": "INR"})

    raw = json.dumps({"event": "refund.processed", "payload": {"refund": {"entity": {"id": "rf_1"}}}}).encode()
    processor = _rzp_processor(spine_session_factory, {("razorpay", "rzp_acct"): "rzp_key:rzp_secret"})
    await processor.accept(_rzp_headers("rzp_secret", raw), raw)
    await processor.process_due()
    assert await _status(spine_session_factory, key) == "PENDING_EXTERNAL"  # no mutation


@pytest.mark.asyncio
async def test_rls_covers_webhook_inbox(spine_session_factory, spine_rls_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    async with spine_session_factory() as s:
        s.add(WebhookInboxRow(tenant_id=tenant_a, provider="whatsapp", account_id="12345",
                              event_id="e1", event_type="message_status", raw_body=b"{}"))
        s.add(WebhookInboxRow(tenant_id=tenant_b, provider="whatsapp", account_id="67890",
                              event_id="e1", event_type="message_status", raw_body=b"{}"))
        await s.commit()

    async with spine_rls_session_factory() as s:
        bind_tenant(s, tenant_a)
        rows = (await s.execute(select(WebhookInboxRow))).scalars().all()
        assert {r.tenant_id for r in rows} == {tenant_a}


@pytest.mark.asyncio
async def test_crash_after_claim_is_reclaimed(spine_session_factory) -> None:
    """A worker that claims but crashes (lease expires) is reclaimable, not lost."""
    tenant = uuid4()
    await _seed_config(spine_session_factory, tenant, "whatsapp", "12345")
    key = await _seed_effect(spine_session_factory, tenant=tenant, provider="whatsapp",
                             account_id="12345", effect_type="whatsapp.send", ref="wamid.X")

    raw = _wa_body("12345", "wamid.X", "delivered")
    headers = _wa_headers("app-secret", raw)
    processor = _wa_processor(spine_session_factory, {("whatsapp", "12345"): "app-secret"})
    await processor.accept(headers, raw)

    # Crash: claim the row (PROCESSING) but never mark processed; lease expires.
    inbox = WebhookInboxRepository(spine_session_factory)
    async with spine_session_factory() as s:
        row = (await s.execute(select(WebhookInboxRow))).scalars().first()
        row_id = row.id
    claimed = await inbox.claim(row_id, "worker-1", datetime.now(UTC) - timedelta(seconds=60))
    assert claimed is not None and claimed.status == "PROCESSING"

    # A later processor reclaims (lease expired) and completes the transition.
    assert await processor.process_due() == 1
    assert await _status(spine_session_factory, key) == "DONE"
