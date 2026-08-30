from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.dialects.postgresql.ranges import Range

from receptionist.infrastructure.db.models import (
    Agent,
    Appointment,
    Business,
    Call,
    Conversation,
    Customer,
    Doctor,
    Service,
    Tenant,
    ToolExecution,
)


async def _seed_tenant(session, label="Analytics"):
    tenant = Tenant(name=label, timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    business = Business(tenant_id=tenant.id, name=f"{label} Biz")
    session.add(business)
    await session.flush()
    agent = Agent(tenant_id=tenant.id, business_id=business.id, name="Asha")
    session.add(agent)
    await session.flush()
    doctor = Doctor(tenant_id=tenant.id, business_id=business.id, full_name="Dr Mehta")
    session.add(doctor)
    await session.flush()
    service = Service(tenant_id=tenant.id, name="Checkup", duration_min=20, price_paise=50000)
    session.add(service)
    await session.flush()
    customer = Customer(tenant_id=tenant.id, full_name="Patient", phone_e164="+919000000001")
    session.add(customer)
    await session.commit()
    return {
        "tenant": tenant, "business": business, "agent": agent,
        "doctor": doctor, "service": service, "customer": customer,
    }


async def _make_call(session, data, status, started_at):
    conversation = Conversation(
        tenant_id=data["tenant"].id, agent_id=data["agent"].id, channel="phone",
        state="ENDED", started_at=started_at, ended_at=started_at,
    )
    session.add(conversation)
    await session.flush()
    call = Call(
        tenant_id=data["tenant"].id, conversation_id=conversation.id, agent_id=data["agent"].id,
        provider="exotel", provider_call_id=f"pc-{status}-{started_at.timestamp()}",
        status=status, started_at=started_at, ended_at=started_at,
    )
    session.add(call)
    await session.flush()
    return call


@pytest.mark.asyncio
async def test_analytics_requires_key(client):
    response = await client.get("/v1/admin/analytics/summary")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_analytics_summary(session, client, make_api_key):
    data = await _seed_tenant(session)
    now = datetime.now(UTC)
    call_a = await _make_call(session, data, "ENDED", now - timedelta(days=1))
    await _make_call(session, data, "FAILED", now - timedelta(days=1))

    start = now - timedelta(days=1)
    session.add(Appointment(
        tenant_id=data["tenant"].id, business_id=data["business"].id,
        customer_id=data["customer"].id, doctor_id=data["doctor"].id,
        service_id=data["service"].id,
        slot=Range(start, start + timedelta(minutes=20), bounds="[)"),
        start_at=start, end_at=start + timedelta(minutes=20),
        appointment_day=start.date(), confirmation_code="SC-A",
    ))
    session.add(ToolExecution(
        tenant_id=data["tenant"].id, call_id=call_a.id,
        conversation_id=call_a.conversation_id, tool_name="calendar_lookup", args={},
        idempotency_key="ik-1", status="FAILED", latency_ms=420,
    ))
    await session.commit()

    key = await make_api_key(data["tenant"].id)
    response = await client.get(
        "/v1/admin/analytics/summary", headers={"X-Admin-Key": key["plaintext"]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["calls_total"] == 2
    assert body["appointments_total"] == 1
    assert body["conversion_pct"] == 50.0
    assert body["revenue_paise"] == 50000
    assert body["failed_actions"] == 1
    assert body["avg_tool_latency_ms"] == 420.0
    assert len(body["calls_trend"]) == 30
    assert body["funnel"][0]["value"] == 2
    assert body["funnel"][2]["value"] == 1


@pytest.mark.asyncio
async def test_analytics_is_tenant_scoped(session, client, make_api_key):
    data_a = await _seed_tenant(session, "AnaA")
    data_b = await _seed_tenant(session, "AnaB")
    await _make_call(session, data_a, "ENDED", datetime.now(UTC) - timedelta(days=1))
    await session.commit()

    key_b = await make_api_key(data_b["tenant"].id)
    response = await client.get(
        "/v1/admin/analytics/summary", headers={"X-Admin-Key": key_b["plaintext"]},
    )
    assert response.status_code == 200
    assert response.json()["calls_total"] == 0
