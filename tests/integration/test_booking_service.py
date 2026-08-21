import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from receptionist.application.booking_service import BookAppointmentArgs, TenantContext, book
from receptionist.application.uow import UnitOfWork
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import Agent, Appointment, Business, Doctor, OutboxEvent, Service


async def ids(session, tenant_id):
    business_id = (await session.execute(select(Business.id).where(Business.tenant_id == tenant_id))).scalar_one()
    doctor_id = (await session.execute(select(Doctor.id).where(Doctor.tenant_id == tenant_id))).scalars().first()
    service_id = (await session.execute(select(Service.id).where(Service.tenant_id == tenant_id))).scalars().first()
    agent_id = (await session.execute(select(Agent.id).where(Agent.tenant_id == tenant_id))).scalar_one()
    return business_id, doctor_id, service_id, agent_id


def slot_key(tenant_id, doctor_id, start):
    return f"hold:{tenant_id}:{doctor_id}:{start.isoformat()}"


@pytest.mark.asyncio
async def test_booking_happy_path(session, seeded, redis, settings):
    tenant_id = seeded["tenant_id"]
    business_id, doctor_id, service_id, _ = await ids(session, tenant_id)
    start = datetime(2026, 8, 20, 4, 30, tzinfo=UTC)
    token = "hold-happy"
    await redis.set_hold(slot_key(tenant_id, doctor_id, start), token, 120)
    result = await book(
        ctx=TenantContext(tenant_id, business_id, "+919999999999"),
        args=BookAppointmentArgs(service_id, doctor_id, start, token, "Test Patient"),
        call_id=uuid.uuid4(), conversation_id=uuid.uuid4(),
        uow_factory=lambda: UnitOfWork(db_engine.async_session_factory), redis=redis, settings=settings,
    )
    assert result.status.value == "success"
    assert result.confirmation_code
    count = (await session.execute(select(OutboxEvent).where(OutboxEvent.tenant_id == tenant_id))).scalars().all()
    assert len(count) == 1


@pytest.mark.asyncio
async def test_book_without_valid_hold_rejected(session, seeded, redis, settings):
    tenant_id = seeded["tenant_id"]
    business_id, doctor_id, service_id, _ = await ids(session, tenant_id)
    result = await book(
        ctx=TenantContext(tenant_id, business_id, "+919999999998"),
        args=BookAppointmentArgs(service_id, doctor_id, datetime(2026, 8, 20, 4, 30, tzinfo=UTC), "wrong", "Test Patient"),
        call_id=uuid.uuid4(), conversation_id=uuid.uuid4(),
        uow_factory=lambda: UnitOfWork(db_engine.async_session_factory), redis=redis, settings=settings,
    )
    assert result.status.value == "rejected"


@pytest.mark.asyncio
async def test_book_conflict_returns_alternatives(session, seeded, redis, settings):
    tenant_id = seeded["tenant_id"]
    business_id, doctor_id, service_id, _ = await ids(session, tenant_id)
    start = datetime(2026, 8, 20, 5, 0, tzinfo=UTC)
    first_token = "hold-first"
    await redis.set_hold(slot_key(tenant_id, doctor_id, start), first_token, 120)
    kwargs = dict(uow_factory=lambda: UnitOfWork(db_engine.async_session_factory), redis=redis, settings=settings)
    first = await book(ctx=TenantContext(tenant_id, business_id, "+919999999997"), args=BookAppointmentArgs(service_id, doctor_id, start, first_token, "First Patient"), call_id=uuid.uuid4(), conversation_id=uuid.uuid4(), **kwargs)
    assert first.status.value == "success"
    second_token = "hold-second"
    await redis.set_hold(slot_key(tenant_id, doctor_id, start), second_token, 120)
    second = await book(ctx=TenantContext(tenant_id, business_id, "+919999999996"), args=BookAppointmentArgs(service_id, doctor_id, start, second_token, "Second Patient"), call_id=uuid.uuid4(), conversation_id=uuid.uuid4(), **kwargs)
    assert second.status.value == "conflict"
    assert (await session.execute(select(Appointment).where(Appointment.tenant_id == tenant_id))).scalars().all().__len__() == 1


@pytest.mark.asyncio
async def test_book_duplicate_same_day(session, seeded, redis, settings):
    tenant_id = seeded["tenant_id"]
    business_id, doctor_id, service_id, _ = await ids(session, tenant_id)
    kwargs = dict(uow_factory=lambda: UnitOfWork(db_engine.async_session_factory), redis=redis, settings=settings)
    for start, token in [(datetime(2026, 8, 20, 6, 0, tzinfo=UTC), "day-one"), (datetime(2026, 8, 20, 7, 0, tzinfo=UTC), "day-two")]:
        await redis.set_hold(slot_key(tenant_id, doctor_id, start), token, 120)
        result = await book(ctx=TenantContext(tenant_id, business_id, "+919999999995"), args=BookAppointmentArgs(service_id, doctor_id, start, token, "Daily Patient"), call_id=uuid.uuid4(), conversation_id=uuid.uuid4(), **kwargs)
        if token == "day-one":
            assert result.status.value == "success"
        else:
            assert result.status.value == "rejected"
            assert result.error_code == "ONE_APPOINTMENT_PER_DAY"
