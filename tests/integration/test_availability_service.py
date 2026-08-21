import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from receptionist.application.availability_service import search_slots
from receptionist.application.booking_service import BookAppointmentArgs, TenantContext, book
from receptionist.application.uow import UnitOfWork
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import Business, Doctor, Service

NOW = datetime(2026, 8, 19, 6, 0, tzinfo=UTC)
DAY = date(2026, 8, 20)


async def base_ids(session, tenant_id):
    business_id = (await session.execute(select(Business.id).where(Business.tenant_id == tenant_id))).scalar_one()
    service_id = (await session.execute(select(Service.id).where(Service.tenant_id == tenant_id))).scalars().first()
    return business_id, service_id


async def slots(session, redis, settings, tenant_id, service_id, caller_phone=None):
    return await search_slots(
        tenant_id=tenant_id, doctor_id=None, service_id=service_id, day=DAY,
        time_window="any", now_utc=NOW, session=session, redis_client=redis,
        settings=settings, caller_phone=caller_phone,
    )


@pytest.mark.asyncio
async def test_recheck_reuses_holds(session, seeded, redis, settings):
    tenant_id = seeded["tenant_id"]
    _, service_id = await base_ids(session, tenant_id)
    first = await slots(session, redis, settings, tenant_id, service_id)
    assert first.offers
    second = await slots(session, redis, settings, tenant_id, service_id)
    assert [o.start_utc for o in second.offers] == [o.start_utc for o in first.offers]
    assert second.offers[0].hold_token == first.offers[0].hold_token
    assert second.offers[0].service_id == service_id


@pytest.mark.asyncio
async def test_caller_with_existing_appointment_gets_next_day(session, seeded, redis, settings):
    tenant_id = seeded["tenant_id"]
    business_id, service_id = await base_ids(session, tenant_id)
    phone = "+919812345678"

    fresh = await slots(session, redis, settings, tenant_id, service_id)
    assert fresh.offers
    offer = fresh.offers[0]
    booked = await book(
        ctx=TenantContext(tenant_id, business_id, phone),
        args=BookAppointmentArgs(service_id, offer.doctor_id, offer.start_utc, offer.hold_token, "Repeat Caller"),
        call_id=uuid.uuid4(), conversation_id=uuid.uuid4(),
        uow_factory=lambda: UnitOfWork(db_engine.async_session_factory), redis=redis, settings=settings,
    )
    assert booked.status.value == "success"

    doctor_count = len((await session.execute(select(Doctor.id).where(Doctor.tenant_id == tenant_id))).scalars().all())
    repeat = await slots(session, redis, settings, tenant_id, service_id, caller_phone=phone)
    assert repeat.caller_existing_appointments
    assert all(o.doctor_id != offer.doctor_id for o in repeat.offers)
    if doctor_count == 1:
        assert repeat.offers == []
        assert repeat.next_available is not None
        assert repeat.next_available["date"] != DAY.isoformat()

    stranger = await slots(session, redis, settings, tenant_id, service_id, caller_phone="+919800000000")
    assert stranger.caller_existing_appointments is None
