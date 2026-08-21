from datetime import UTC, datetime

import pytest
from sqlalchemy import update

from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import ApiKey


@pytest.mark.asyncio
async def test_admin_api_requires_key(client):
    response = await client.get("/v1/admin/appointments")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_admin_api_rejects_unknown_key(client, seeded):
    response = await client.get("/v1/admin/appointments", headers={"X-Admin-Key": "rcpt_does-not-exist"})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_admin_api_accepts_tenant_key(client, seeded, make_api_key):
    key = await make_api_key(seeded["tenant_id"])
    response = await client.get("/v1/admin/appointments", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    assert "items" in response.json()


@pytest.mark.asyncio
async def test_admin_api_rejects_revoked_key(client, seeded, make_api_key):
    key = await make_api_key(seeded["tenant_id"])
    async with db_engine.async_session_factory() as session:
        await session.execute(
            update(ApiKey).where(ApiKey.id == key["key_id"]).values(status="revoked", revoked_at=datetime.now(UTC))
        )
        await session.commit()
    response = await client.get("/v1/admin/appointments", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 401
