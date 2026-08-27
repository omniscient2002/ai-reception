from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from receptionist.infrastructure.db.models import Appointment, Business, Customer, Doctor, Service, Tenant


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
        appointment_day=date(2026, 8, 19),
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
        appointment_day=date(2026, 8, 20),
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
        appointment_day=date(2026, 8, 19),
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
        appointment_day=date(2026, 8, 19),
        confirmation_code="SC-CANCEL2",
    )
    session.add(second)
    await session.commit()


@pytest.mark.db
@pytest.mark.asyncio
async def test_foreign_key_blocks_orphan_appointment(session, seeded):
    from uuid import uuid4

    from sqlalchemy import select

    tenant_id = seeded["tenant_id"]
    doctor_id = (await session.execute(select(Doctor.id).where(Doctor.tenant_id == tenant_id))).scalars().first()
    business_id = (await session.execute(select(Business.id).where(Business.tenant_id == tenant_id))).scalar_one()
    service_id = (await session.execute(select(Service.id).where(Service.tenant_id == tenant_id))).scalars().first()
    start = datetime(2026, 8, 18, 10, 0, tzinfo=UTC)
    end = start + timedelta(minutes=40)
    orphan = Appointment(
        tenant_id=tenant_id, business_id=business_id, customer_id=uuid4(),
        doctor_id=doctor_id, service_id=service_id,
        slot=func.tstzrange(start, end, "[)"), start_at=start, end_at=end,
        appointment_day=date(2026, 8, 18),
        confirmation_code="SC-ORPHAN",
    )
    session.add(orphan)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


@pytest.mark.db
@pytest.mark.asyncio
async def test_one_per_day_uses_tenant_timezone(session):
    from zoneinfo import ZoneInfo

    tenant = Tenant(name="NYC Dental", timezone="America/New_York")
    session.add(tenant)
    await session.flush()
    business = Business(tenant_id=tenant.id, name="NYC Biz")
    session.add(business)
    await session.flush()
    doctor = Doctor(tenant_id=tenant.id, business_id=business.id, full_name="Dr NY")
    session.add(doctor)
    await session.flush()
    service = Service(tenant_id=tenant.id, name="NY Cleaning", duration_min=30)
    session.add(service)
    await session.flush()
    customer = Customer(tenant_id=tenant.id, full_name="NY Patient", phone_e164="+12125551234")
    session.add(customer)
    await session.flush()

    ny = ZoneInfo("America/New_York")

    def mk(start_utc, code):
        end = start_utc + timedelta(minutes=30)
        return Appointment(
            tenant_id=tenant.id, business_id=business.id, customer_id=customer.id,
            doctor_id=doctor.id, service_id=service.id,
            slot=func.tstzrange(start_utc, end, "[)"), start_at=start_utc, end_at=end,
            appointment_day=start_utc.astimezone(ny).date(), confirmation_code=code,
        )

    # Same New York local day (Aug 20), different UTC days — the unique index must
    # key on the tenant-local day, not UTC and not the old hardcoded Asia/Kolkata.
    first = mk(datetime(2026, 8, 20, 4, 30, tzinfo=UTC), "NY-1")   # 2026-08-20 00:30 EDT
    second = mk(datetime(2026, 8, 21, 1, 0, tzinfo=UTC), "NY-2")   # 2026-08-20 21:00 EDT
    assert first.appointment_day == second.appointment_day == date(2026, 8, 20)

    session.add(first)
    await session.flush()
    session.add(second)
    with pytest.raises(IntegrityError) as exc:
        await session.flush()
    assert "appointments_one_per_day" in str(exc.value.orig)
    await session.rollback()
