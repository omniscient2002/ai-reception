from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.dialects.postgresql.ranges import Range

from receptionist.api.routes.overview import IST, _day_bounds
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
)


async def _seed_tenant(session, name: str = "Overview") -> dict[str, object]:
    tenant = Tenant(name=name, timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    business = Business(tenant_id=tenant.id, name=f"{name} Biz")
    session.add(business)
    await session.flush()
    agent = Agent(tenant_id=tenant.id, business_id=business.id, name="Asha")
    session.add(agent)
    await session.flush()
    doctor = Doctor(tenant_id=tenant.id, business_id=business.id, full_name="Dr Mehta")
    session.add(doctor)
    await session.flush()
    service = Service(tenant_id=tenant.id, name="Checkup", duration_min=20)
    session.add(service)
    await session.flush()
    customer = Customer(
        tenant_id=tenant.id, full_name="Patient", phone_e164="+919000000001",
        created_at=datetime.now(UTC),
    )
    session.add(customer)
    await session.flush()
    await session.commit()
    return {
        "tenant_id": tenant.id, "business_id": business.id, "agent_id": agent.id,
        "doctor_id": doctor.id, "service_id": service.id, "customer_id": customer.id,
    }


async def _insert_call(session, tenant_id, agent_id, status, started_at) -> None:
    conversation = Conversation(
        tenant_id=tenant_id, agent_id=agent_id, channel="phone", state="ENDED",
        started_at=started_at, ended_at=started_at,
    )
    session.add(conversation)
    await session.flush()
    session.add(Call(
        tenant_id=tenant_id, conversation_id=conversation.id, agent_id=agent_id,
        provider="exotel", provider_call_id=f"pc-{status}-{started_at.timestamp()}",
        status=status, started_at=started_at, ended_at=started_at, duration_seconds=30,
    ))


@pytest.mark.asyncio
async def test_overview_requires_key(client):
    response = await client.get("/v1/admin/overview")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_overview_aggregates_today(session, client, make_api_key):
    data = await _seed_tenant(session)
    tenant_id = data["tenant_id"]
    today_start, today_end = _day_bounds(datetime.now(UTC))
    inside_today = today_start + timedelta(hours=1)

    await _insert_call(session, tenant_id, data["agent_id"], "ENDED", inside_today)
    await _insert_call(session, tenant_id, data["agent_id"], "FAILED", inside_today)
    await _insert_call(session, tenant_id, data["agent_id"], "ACTIVE", inside_today)
    session.add(Appointment(
        tenant_id=tenant_id, business_id=data["business_id"], customer_id=data["customer_id"],
        doctor_id=data["doctor_id"], service_id=data["service_id"],
        slot=Range(inside_today, inside_today + timedelta(minutes=20), bounds="[)"),
        start_at=inside_today, end_at=inside_today + timedelta(minutes=20),
        appointment_day=inside_today.astimezone(IST).date(), confirmation_code="SC-TEST1",
    ))
    await session.commit()

    key = await make_api_key(tenant_id)
    response = await client.get("/v1/admin/overview", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    body = response.json()

    assert body["calls_today"] == 3
    assert body["answer_rate_pct"] == 66.7
    assert body["appointments_today"] == 1
    assert body["leads_today"] == 1
    assert body["live_calls"] == 1
    assert "deltas" in body
    assert isinstance(body["activity"], list)
    assert sum(b["calls"] for b in body["activity"]) == 3


@pytest.mark.asyncio
async def test_overview_is_tenant_scoped(session, client, make_api_key):
    data_a = await _seed_tenant(session, "TenantA")
    data_b = await _seed_tenant(session, "TenantB")
    today_start, _ = _day_bounds(datetime.now(UTC))
    inside_today = today_start + timedelta(hours=1)

    await _insert_call(session, data_a["tenant_id"], data_a["agent_id"], "ENDED", inside_today)

    key_b = await make_api_key(data_b["tenant_id"])
    response = await client.get("/v1/admin/overview", headers={"X-Admin-Key": key_b["plaintext"]})
    assert response.status_code == 200
    body = response.json()
    # Tenant B must not see Tenant A's call.
    assert body["calls_today"] == 0
