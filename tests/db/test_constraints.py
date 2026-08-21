from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from receptionist.infrastructure.db.models import Appointment, Business, Customer, Doctor, Service


@pytest.mark.db
@pytest.mark.asyncio
async def test_exclusion_constraint_blocks_overlap(session, seeded):
    tenant_id = seeded["tenant_id"]
    from sqlalchemy import select
    doctor_id = (await session.execute(select(Doctor.id).where(Doctor.tenant_id == tenant_id))).scalars().first()
    business_id = (await session.execute(select(Business.id))).scalars().first()
    
    customer = Customer(tenant_id=tenant_id, full_name="Test", phone_e164="+919999999999")
    session.add(customer)
    await session.flush()
    
    service = Service(tenant_id=tenant_id, name="Test Service", duration_min=40, price_paise=100)
    session.add(service)
    await session.flush()
    
    start1 = datetime(2026, 8, 19, 10, 0, tzinfo=UTC)
    end1 = start1 + timedelta(minutes=40)
    
    appt1 = Appointment(
        tenant_id=tenant_id, business_id=business_id, customer_id=customer.id,
        doctor_id=doctor_id, service_id=service.id,
        slot=func.tstzrange(start1, end1, '[)'), start_at=start1, end_at=end1,
        confirmation_code="SC-111111"
    )
    session.add(appt1)
    await session.commit()

    # Second overlapping
    start2 = datetime(2026, 8, 19, 10, 30, tzinfo=UTC)
    end2 = start2 + timedelta(minutes=40)
    appt2 = Appointment(
        tenant_id=tenant_id, business_id=business_id, customer_id=customer.id,
        doctor_id=doctor_id, service_id=service.id,
        slot=func.tstzrange(start2, end2, '[)'), start_at=start2, end_at=end2,
        confirmation_code="SC-222222"
    )
    session.add(appt2)
    with pytest.raises(IntegrityError) as exc:
        await session.commit()
    assert "exclusion_violation" in str(exc.value.orig) or "no_double_booking" in str(exc.value.orig)

@pytest.mark.db
@pytest.mark.asyncio
async def test_cancel_frees_slot(session, seeded):
    from sqlalchemy import select

    tenant_id = seeded["tenant_id"]
    doctor_id = (await session.execute(select(Doctor.id).where(Doctor.tenant_id == tenant_id))).scalars().first()
    business_id = (await session.execute(select(Business.id).where(Business.tenant_id == tenant_id))).scalars().first()
    service = Service(tenant_id=tenant_id, name="Cancellation Service", duration_min=30, price_paise=100)
    first_customer = Customer(tenant_id=tenant_id, full_name="First", phone_e164="+919999999991")
    second_customer = Customer(tenant_id=tenant_id, full_name="Second", phone_e164="+919999999992")
    session.add_all([service, first_customer, second_customer])
    await session.flush()
    start = datetime(2026, 8, 19, 10, 0, tzinfo=UTC)
    end = start + timedelta(minutes=30)
    first = Appointment(
        tenant_id=tenant_id, business_id=business_id, customer_id=first_customer.id,
        doctor_id=doctor_id, service_id=service.id,
        slot=func.tstzrange(start, end, "[)"), start_at=start, end_at=end,
        confirmation_code="SC-CANCEL1",
    )
    session.add(first)
    await session.commit()
    first.status = "CANCELLED"
    await session.commit()
    second = Appointment(
        tenant_id=tenant_id, business_id=business_id, customer_id=second_customer.id,
        doctor_id=doctor_id, service_id=service.id,
        slot=func.tstzrange(start, end, "[)"), start_at=start, end_at=end,
        confirmation_code="SC-CANCEL2",
    )
    session.add(second)
    await session.commit()
