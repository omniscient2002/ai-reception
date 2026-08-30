import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest

from receptionist.infrastructure.db.models import (
    Agent,
    Business,
    Call,
    Conversation,
    Customer,
    Tenant,
)


async def _make_tenant(session, label: str):
    tenant = Tenant(name=label, timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    business = Business(tenant_id=tenant.id, name=f"{label} Biz")
    session.add(business)
    await session.flush()
    agent = Agent(tenant_id=tenant.id, business_id=business.id, name="Asha")
    session.add(agent)
    await session.flush()
    return tenant, agent


async def _make_call(session, tenant, agent, status, phone=None, name=None, minutes_ago=1):
    if phone and name:
        session.add(Customer(tenant_id=tenant.id, full_name=name, phone_e164=phone))
        await session.flush()
    started = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    conversation = Conversation(
        tenant_id=tenant.id, agent_id=agent.id, channel="phone", state="ACTIVE",
        started_at=started,
    )
    session.add(conversation)
    await session.flush()
    session.add(Call(
        tenant_id=tenant.id, conversation_id=conversation.id, agent_id=agent.id,
        provider="exotel", provider_call_id=f"pc-{status}-{minutes_ago}",
        caller_phone_e164=phone, status=status, started_at=started,
    ))


@pytest.mark.asyncio
async def test_live_requires_key(client):
    response = await client.get("/v1/admin/live")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_live_lists_active_calls_only(session, client, make_api_key):
    tenant, agent = await _make_tenant(session, "LiveA")
    await _make_call(session, tenant, agent, "ACTIVE", "+919845011223", "Sarah Johnson", minutes_ago=2)
    await _make_call(session, tenant, agent, "ENDED", "+919845011224", "Ended Person", minutes_ago=10)
    await session.commit()

    key = await make_api_key(tenant.id)
    response = await client.get("/v1/admin/live", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["caller_name"] == "Sarah Johnson"
    assert item["status"] == "ACTIVE"
    assert item["elapsed_seconds"] >= 120


@pytest.mark.asyncio
async def test_live_is_tenant_scoped(session, client, make_api_key):
    tenant_a, agent_a = await _make_tenant(session, "LiveA")
    tenant_b, agent_b = await _make_tenant(session, "LiveB")
    await _make_call(session, tenant_a, agent_a, "ACTIVE", "+919845011223", "Sarah")
    await session.commit()

    key_b = await make_api_key(tenant_b.id)
    response = await client.get("/v1/admin/live", headers={"X-Admin-Key": key_b["plaintext"]})
    assert response.status_code == 200
    assert response.json()["items"] == []


@pytest.mark.asyncio
async def test_live_stream_emits_snapshot(session, client, make_api_key):
    from receptionist.api.routes.live import _stream_events

    tenant, agent = await _make_tenant(session, "StreamA")
    await _make_call(session, tenant, agent, "ACTIVE", "+919845011223", "Sarah Johnson", minutes_ago=1)
    await session.commit()

    stream = _stream_events(tenant.id)
    try:
        first = await asyncio.wait_for(anext(stream), timeout=10)
        payload = json.loads(first[len("data:"):])
        assert payload["type"] == "snapshot"
        assert len(payload["items"]) == 1
        assert payload["items"][0]["caller_name"] == "Sarah Johnson"
    finally:
        await stream.aclose()


@pytest.mark.asyncio
async def test_live_stream_requires_key(client):
    async with client.stream("GET", "/v1/admin/live/stream") as resp:
        assert resp.status_code == 401
