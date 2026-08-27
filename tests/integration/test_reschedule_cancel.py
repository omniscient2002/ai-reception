import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql.ranges import Range

from receptionist.application.availability_service import search_slots
from receptionist.application.booking_service import BookAppointmentArgs, TenantContext, book
from receptionist.application.dto import ToolStatus
from receptionist.application.uow import UnitOfWork
from receptionist.conversation.tools.router import (
    handle_cancel_appointment,
    handle_reschedule_appointment,
)
from receptionist.conversation.tools.schemas import (
    CancelAppointmentArgs,
    RescheduleAppointmentArgs,
    ToolContext,
)
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import (
    Agent,
    Appointment,
    Business,
    Customer,
    Doctor,
    Service,
)

NOW = datetime(2026, 8, 19, 6, 0, tzinfo=UTC)
DAY = date(2026, 8, 20)
PHONE = "+919812345678"


def _uow():
    return UnitOfWork(db_engine.async_session_factory)


async def _ids(session, tenant_id):
    business_id = (await session.execute(select(Business.id).where(Business.tenant_id == tenant_id))).scalar_one()
    service_id = (await session.execute(select(Service.id).where(Service.tenant_id == tenant_id))).scalars().first()
    agent_id = (await session.execute(select(Agent.id).where(Agent.tenant_id == tenant_id))).scalars().first()
    return business_id, service_id, agent_id


async def _ctx(session, tenant_id, business_id, agent_id):
    return ToolContext(
        tenant_id=tenant_id, agent_id=agent_id, business_id=business_id,
        call_id=uuid.uuid4(), conversation_id=uuid.uuid4(),
        caller_phone_e164=PHONE, now_utc=NOW,
    )


async def _book_first(session, seeded, redis, settings):
    tenant_id = seeded["tenant_id"]
    business_id, service_id, agent_id = await _ids(session, tenant_id)
    offers = await search_slots(
        tenant_id=tenant_id, doctor_id=None, service_id=service_id, day=DAY,
        time_window="any", now_utc=NOW, session=session, redis_client=redis, settings=settings,
    )
    assert offers.offers, "seed should produce bookable slots"
    offer = offers.offers[0]
    result = await book(
        ctx=TenantContext(tenant_id, business_id, PHONE),
        args=BookAppointmentArgs(service_id, offer.doctor_id, offer.start_utc, offer.hold_token, "Repeat Caller"),
        call_id=uuid.uuid4(), conversation_id=uuid.uuid4(),
        uow_factory=_uow, redis=redis, settings=settings,
    )
    assert result.status is ToolStatus.SUCCESS, result
    appt_id = (await session.execute(select(Appointment.id).where(
        Appointment.tenant_id == tenant_id, Appointment.confirmation_code == result.confirmation_code,
    ))).scalar_one()
    return tenant_id, business_id, service_id, agent_id, appt_id, offer


@pytest.mark.asyncio
async def test_reschedule_rejects_outside_working_hours(session, seeded, redis, settings):
    tenant_id, business_id, _service_id, agent_id, appt_id, offer = await _book_first(session, seeded, redis, settings)
    # Sunday 2026-08-23: the seed has Mon-Sat working hours only.
    sunday = datetime(2026, 8, 23, 6, 0, tzinfo=UTC)
    token = "tok-outside"
    new_key = f"hold:{tenant_id}:{offer.doctor_id}:{sunday.isoformat()}"
    await redis.set_hold(new_key, token, 600)
    ctx = await _ctx(session, tenant_id, business_id, agent_id)
    result = await handle_reschedule_appointment(
        ctx,
        RescheduleAppointmentArgs(appointment_id=appt_id, new_start_at=sunday, slot_hold_token=token),
        _uow, redis, settings,
    )
    assert result.status is ToolStatus.REJECTED
    assert result.error_code == "OUTSIDE_WORKING_HOURS"


@pytest.mark.asyncio
async def test_reschedule_releases_consumed_hold(session, seeded, redis, settings):
    tenant_id, business_id, service_id, agent_id, appt_id, offer = await _book_first(session, seeded, redis, settings)
    offers = await search_slots(
        tenant_id=tenant_id, doctor_id=offer.doctor_id, service_id=service_id, day=DAY,
        time_window="any", now_utc=NOW, session=session, redis_client=redis, settings=settings,
    )
    assert offers.offers, "same doctor should still have other free slots"
    target = offers.offers[0]
    new_key = f"hold:{tenant_id}:{offer.doctor_id}:{target.start_utc.astimezone(UTC).isoformat()}"
    assert await redis.get(new_key) == target.hold_token
    ctx = await _ctx(session, tenant_id, business_id, agent_id)
    result = await handle_reschedule_appointment(
        ctx,
        RescheduleAppointmentArgs(appointment_id=appt_id, new_start_at=target.start_utc, slot_hold_token=target.hold_token),
        _uow, redis, settings,
    )
    assert result.status is ToolStatus.SUCCESS, result
    assert await redis.get(new_key) is None


@pytest.mark.asyncio
async def test_cancel_by_date_chooses_earliest(session, seeded, redis, settings):
    tenant_id = seeded["tenant_id"]
    business_id, service_id, agent_id = await _ids(session, tenant_id)
    doctor_ids = (await session.execute(select(Doctor.id).where(Doctor.tenant_id == tenant_id).order_by(Doctor.full_name))).scalars().all()
    mehta_id, rao_id = doctor_ids[0], doctor_ids[1]

    customer = Customer(tenant_id=tenant_id, full_name="Repeat Caller", phone_e164=PHONE)
    session.add(customer)
    await session.flush()

    def mk(start_utc, doctor_id, code):
        end = start_utc + timedelta(minutes=30)
        return Appointment(
            tenant_id=tenant_id, business_id=business_id, customer_id=customer.id,
            doctor_id=doctor_id, service_id=service_id,
            slot=Range(start_utc, end + timedelta(minutes=10), bounds="[)"),
            start_at=start_utc, end_at=end, appointment_day=date(2026, 8, 20),
            confirmation_code=code, status="CONFIRMED",
        )

    early = mk(datetime(2026, 8, 20, 5, 0, tzinfo=UTC), mehta_id, "CODE-EARLY")
    late = mk(datetime(2026, 8, 20, 6, 0, tzinfo=UTC), rao_id, "CODE-LATE")
    session.add_all([early, late])
    await session.commit()

    ctx = await _ctx(session, tenant_id, business_id, agent_id)
    result = await handle_cancel_appointment(
        ctx, CancelAppointmentArgs(appointment_date=DAY, reason="test"), _uow, redis, settings,
    )
    assert result.status is ToolStatus.SUCCESS, result
    await session.refresh(early)
    await session.refresh(late)
    assert early.status == "CANCELLED"
    assert late.status == "CONFIRMED"
