from datetime import UTC, datetime

import pytest

from receptionist.infrastructure.db.models import (
    Agent,
    Business,
    Conversation,
    Customer,
    Message,
    Tenant,
)


async def _seed(session, label="Inbox"):
    tenant = Tenant(name=label, timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    business = Business(tenant_id=tenant.id, name=f"{label} Biz")
    session.add(business)
    await session.flush()
    agent = Agent(tenant_id=tenant.id, business_id=business.id, name="Asha")
    session.add(agent)
    await session.flush()
    customer = Customer(tenant_id=tenant.id, full_name="Sarah Johnson", phone_e164="+919845011223")
    session.add(customer)
    await session.flush()
    now = datetime.now(UTC)
    conversation = Conversation(
        tenant_id=tenant.id, agent_id=agent.id, customer_id=customer.id,
        channel="phone", state="ENDED", started_at=now, ended_at=now,
    )
    session.add(conversation)
    await session.flush()
    session.add(Message(
        tenant_id=tenant.id, customer_id=customer.id, channel="sms",
        direction="outbound", body="Your appointment is confirmed.", idempotency_key="m1",
    ))
    await session.commit()
    return tenant.id, conversation.id


@pytest.mark.asyncio
async def test_conversations_requires_key(client):
    response = await client.get("/v1/admin/conversations")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_list_conversations(session, client, make_api_key):
    tenant_id, _ = await _seed(session)
    key = await make_api_key(tenant_id)
    response = await client.get("/v1/admin/conversations", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["customer_name"] == "Sarah Johnson"
    assert item["customer_phone"] == "+919845011223"
    assert item["channel"] == "phone"
    assert item["status"] == "resolved"


@pytest.mark.asyncio
async def test_get_conversation_detail(session, client, make_api_key):
    tenant_id, conversation_id = await _seed(session)
    key = await make_api_key(tenant_id)
    response = await client.get(
        f"/v1/admin/conversations/{conversation_id}", headers={"X-Admin-Key": key["plaintext"]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["customer_name"] == "Sarah Johnson"
    assert len(body["messages"]) == 1
    assert body["messages"][0]["body"] == "Your appointment is confirmed."


@pytest.mark.asyncio
async def test_conversation_404(session, client, make_api_key):
    tenant_id, _ = await _seed(session)
    key = await make_api_key(tenant_id)
    response = await client.get(
        "/v1/admin/conversations/00000000-0000-0000-0000-000000000000",
        headers={"X-Admin-Key": key["plaintext"]},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_conversations_tenant_scoped(session, client, make_api_key):
    tenant_a, _ = await _seed(session, "InboxA")
    tenant_b, _ = await _seed(session, "InboxB")
    key_b = await make_api_key(tenant_b)
    response = await client.get("/v1/admin/conversations", headers={"X-Admin-Key": key_b["plaintext"]})
    assert response.status_code == 200
    # Tenant B must only see its own conversation.
    assert len(response.json()["items"]) == 1
    assert response.json()["items"][0]["customer_name"] == "Sarah Johnson"
