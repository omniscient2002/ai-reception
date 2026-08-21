import hashlib
import hmac
import json

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from receptionist.config import get_settings
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import ProcessedEvent, Subscription

SECRET = "razorpay-webhook-test-secret"


@pytest.fixture
def razorpay_configured():
    settings = get_settings()
    original = settings.razorpay_webhook_secret
    settings.razorpay_webhook_secret = SecretStr(SECRET)
    yield
    settings.razorpay_webhook_secret = original


def _sign(raw: bytes) -> str:
    return hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()


def _body(tenant_id, event="subscription.activated", sub_id="sub_web_1") -> dict:
    return {
        "event": event,
        "payload": {
            "subscription": {
                "entity": "subscription", "id": sub_id, "customer_id": "cust_web_1",
                "plan_id": "starter", "notes": {"tenant_id": str(tenant_id)},
            }
        },
    }


def _post(client, body: dict, *, signature: str | None = None, event_id: str = "evt-web-1"):
    raw = json.dumps(body).encode()
    headers = {"X-Razorpay-Signature": signature or _sign(raw), "X-Razorpay-Event-Id": event_id}
    return client.post("/webhooks/razorpay", content=raw, headers=headers)


@pytest.mark.asyncio
async def test_razorpay_not_configured_returns_404(client, seeded):
    response = await _post(client, _body(seeded["tenant_id"]))
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_razorpay_activated_creates_subscription(client, seeded, razorpay_configured):
    response = await _post(client, _body(seeded["tenant_id"]))
    assert response.status_code == 200
    async with db_engine.async_session_factory() as session:
        sub = (await session.execute(select(Subscription).where(
            Subscription.provider_subscription_id == "sub_web_1",
        ))).scalars().first()
        assert sub is not None
        assert sub.tenant_id == seeded["tenant_id"]
        assert sub.status == "active"


@pytest.mark.asyncio
async def test_razorpay_invalid_signature_returns_401(client, seeded, razorpay_configured):
    response = await _post(client, _body(seeded["tenant_id"]), signature="deadbeef")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_razorpay_duplicate_event_is_idempotent(client, seeded, razorpay_configured):
    body = _body(seeded["tenant_id"])
    first = await _post(client, body)
    second = await _post(client, body)
    assert first.status_code == 200
    assert second.status_code == 200
    async with db_engine.async_session_factory() as session:
        subs = (await session.execute(select(Subscription).where(
            Subscription.provider_subscription_id == "sub_web_1",
        ))).scalars().all()
        assert len(subs) == 1
        processed = (await session.execute(select(ProcessedEvent).where(
            ProcessedEvent.consumer == "razorpay_webhook",
        ))).scalars().all()
        assert len(processed) == 1
