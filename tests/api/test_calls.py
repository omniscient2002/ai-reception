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


async def _seed_call(session, phone: str | None, name: str | None):
    tenant = Tenant(name="Calls", timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    business = Business(tenant_id=tenant.id, name="Calls Biz")
    session.add(business)
    await session.flush()
    agent = Agent(tenant_id=tenant.id, business_id=business.id, name="Asha")
    session.add(agent)
    await session.flush()
    if phone and name:
        session.add(Customer(tenant_id=tenant.id, full_name=name, phone_e164=phone))
        await session.flush()
    started = datetime.now(UTC) - timedelta(minutes=5)
    conversation = Conversation(
        tenant_id=tenant.id, agent_id=agent.id, channel="phone", state="ENDED",
        started_at=started, ended_at=started,
    )
    session.add(conversation)
    await session.flush()
    call = Call(
        tenant_id=tenant.id, conversation_id=conversation.id, agent_id=agent.id,
        provider="exotel", provider_call_id="pc-123", direction="inbound",
        caller_phone_e164=phone, status="ENDED", started_at=started, ended_at=started,
        duration_seconds=42, outcome="appointment_booked", summary="Booked a checkup",
        transcript_text="AI: hi\nUser: hello",
    )
    session.add(call)
    await session.commit()
    return tenant.id


@pytest.mark.asyncio
async def test_list_calls_requires_key(client):
    response = await client.get("/v1/admin/calls")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_calls_enriched(session, client, make_api_key):
    tenant_id = await _seed_call(session, "+919845011223", "Sarah Johnson")
    key = await make_api_key(tenant_id)
    response = await client.get("/v1/admin/calls", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["caller_name"] == "Sarah Johnson"
    assert item["caller_phone_e164"] == "+919845011223"
    assert item["status"] == "ENDED"
    assert item["duration_seconds"] == 42
    assert item["outcome"] == "appointment_booked"
    assert item["started_at"] is not None
    assert "transcript" not in item


@pytest.mark.asyncio
async def test_get_call_detail_enriched(session, client, make_api_key):
    tenant_id = await _seed_call(session, "+919845011223", "Sarah Johnson")
    key = await make_api_key(tenant_id)
    response = await client.get("/v1/admin/calls", headers={"X-Admin-Key": key["plaintext"]})
    call_id = response.json()["items"][0]["id"]

    detail = await client.get(f"/v1/admin/calls/{call_id}", headers={"X-Admin-Key": key["plaintext"]})
    assert detail.status_code == 200
    body = detail.json()
    assert body["transcript"] == "AI: hi\nUser: hello"
    assert body["summary"] == "Booked a checkup"
    assert body["caller_name"] == "Sarah Johnson"


@pytest.mark.asyncio
async def test_get_call_404(session, client, make_api_key):
    tenant_id = await _seed_call(session, None, None)
    key = await make_api_key(tenant_id)
    response = await client.get(
        "/v1/admin/calls/00000000-0000-0000-0000-000000000000",
        headers={"X-Admin-Key": key["plaintext"]},
    )
    assert response.status_code == 404
