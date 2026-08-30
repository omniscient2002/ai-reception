from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.dialects.postgresql.ranges import Range

from receptionist.infrastructure.db.models import (
    Appointment,
    Business,
    Customer,
    Doctor,
    Service,
    Tenant,
)


async def _seed(session, label="CA"):
    tenant = Tenant(name=label, timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    business = Business(tenant_id=tenant.id, name=f"{label} Biz")
    session.add(business)
    await session.flush()
    doctor = Doctor(tenant_id=tenant.id, business_id=business.id, full_name="Dr Mehta")
    session.add(doctor)
    await session.flush()
    service = Service(tenant_id=tenant.id, name="General Checkup", duration_min=20)
    session.add(service)
    await session.flush()
    customer = Customer(tenant_id=tenant.id, full_name="Sarah Johnson", phone_e164="+919845011223")
    session.add(customer)
    await session.flush()
    start = datetime.now(UTC) + timedelta(days=1)
    appointment = Appointment(
        tenant_id=tenant.id, business_id=business.id, customer_id=customer.id,
        doctor_id=doctor.id, service_id=service.id,
        slot=Range(start, start + timedelta(minutes=20), bounds="[)"),
        start_at=start, end_at=start + timedelta(minutes=20),
        appointment_day=start.date(), confirmation_code="SC-ABC", source="ai_call",
    )
    session.add(appointment)
    await session.commit()
    return tenant.id


@pytest.mark.asyncio
async def test_appointments_enriched(session, client, make_api_key):
    tenant_id = await _seed(session)
    key = await make_api_key(tenant_id)
    response = await client.get("/v1/admin/appointments", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["customer_name"] == "Sarah Johnson"
    assert item["service_name"] == "General Checkup"
    assert item["doctor_name"] == "Dr Mehta"
    assert item["booked_by"] == "ai"
    assert item["confirmation_status"] == "sent"
    assert item["status"] == "CONFIRMED"


@pytest.mark.asyncio
async def test_customers_enriched(session, client, make_api_key):
    tenant_id = await _seed(session)
    key = await make_api_key(tenant_id)
    response = await client.get("/v1/admin/customers", headers={"X-Admin-Key": key["plaintext"]})
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    item = items[0]
    assert item["name"] == "Sarah Johnson"
    assert item["phone_e164"] == "+919845011223"
    assert item["appointments_count"] == 1
    assert item["calls_count"] == 0
