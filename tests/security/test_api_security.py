import pytest
import pytest_asyncio
from sqlalchemy import func, select, text

from receptionist.config import get_settings
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import SecurityEvent
from tests.conftest import mk_tenant_with_data


@pytest_asyncio.fixture
async def clean_redis(settings):
    from receptionist.infrastructure.redis_client import RedisClient
    client = RedisClient.from_url(settings.redis_url)
    await client._client.flushdb()
    yield client
    await client._client.flushdb()
    await client._client.aclose()


async def _security_events(kind: str) -> int:
    async with db_engine.async_session_factory() as session:
        return (await session.execute(
            select(func.count()).select_from(SecurityEvent).where(SecurityEvent.kind == kind)
        )).scalar_one()


@pytest.mark.asyncio
async def test_admin_auth_failure_records_security_event(client):
    before = await _security_events("admin_auth_failure")
    response = await client.get("/v1/admin/appointments", headers={"X-Admin-Key": "wrong-key"})
    assert response.status_code == 401
    after = await _security_events("admin_auth_failure")
    assert after == before + 1


@pytest.mark.asyncio
async def test_webhook_auth_failure_records_security_event(client):
    before = await _security_events("webhook_auth_failure")
    response = await client.post(
        "/webhooks/vapi",
        json={"message": {"type": "assistant-request"}},
        headers={"Authorization": "Bearer wrong-secret"},
    )
    assert response.status_code == 401
    after = await _security_events("webhook_auth_failure")
    assert after == before + 1


@pytest.mark.asyncio
async def test_admin_rate_limit_returns_429(client, clean_redis):
    settings = get_settings()
    original = settings.admin_rate_limit_per_minute
    settings.admin_rate_limit_per_minute = 5
    try:
        statuses = []
        for _ in range(8):
            response = await client.get("/v1/admin/appointments", headers={"X-Admin-Key": "rcpt_wrong-key"})
            statuses.append(response.status_code)
        assert 429 in statuses
        assert statuses.count(429) >= 3
    finally:
        settings.admin_rate_limit_per_minute = original


@pytest.mark.asyncio
async def test_admin_api_cross_tenant_isolation(client, _setup_db, make_api_key, clean_redis):
    """Tenant A's key must never see or mutate tenant B's data (doc §12.5)."""
    async with _setup_db() as s:
        await s.execute(text("TRUNCATE TABLE tenants CASCADE;"))
        await s.commit()
    async with _setup_db() as s:
        a = await mk_tenant_with_data(s, "Alpha")
        b = await mk_tenant_with_data(s, "Beta")

    key_a = await make_api_key(a["tenant_id"])
    headers = {"X-Admin-Key": key_a["plaintext"]}

    listing = await client.get("/v1/admin/appointments", headers=headers)
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == str(a["appointment_id"])

    direct = await client.get(f"/v1/admin/appointments/{b['appointment_id']}", headers=headers)
    assert direct.status_code == 404

    cancel = await client.post(f"/v1/admin/appointments/{b['appointment_id']}/cancel", headers=headers)
    assert cancel.status_code == 404

    async with db_engine.async_session_factory() as session:
        from receptionist.infrastructure.db.models import Appointment

        b_row = await session.get(Appointment, b["appointment_id"])
        assert b_row is not None and b_row.status == "CONFIRMED"
