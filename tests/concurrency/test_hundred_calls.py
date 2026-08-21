import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from receptionist.application.booking_service import BookAppointmentArgs, TenantContext, book
from receptionist.application.uow import UnitOfWork
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import Appointment, Business, Doctor, OutboxEvent, Service


class StableHoldRedis:
    def __init__(self, token: str):
        self.token = token

    async def get(self, key: str):
        return self.token

    async def set_hold(self, key: str, token: str, ttl_seconds: int):
        return True

    async def delete(self, key: str):
        return 0


@pytest.mark.asyncio
async def test_hundred_concurrent_calls_exactly_one_winner(session, seeded, settings):
    tenant_id = seeded["tenant_id"]
    business_id = (await session.execute(select(Business.id).where(Business.tenant_id == tenant_id))).scalar_one()
    doctor_id = (await session.execute(select(Doctor.id).where(Doctor.tenant_id == tenant_id))).scalars().first()
    service_id = (await session.execute(select(Service.id).where(Service.tenant_id == tenant_id))).scalars().first()
    start = datetime(2026, 8, 20, 8, 0, tzinfo=UTC)
    redis = StableHoldRedis("stable-concurrency-hold")

    async def attempt(index: int):
        return await book(
            ctx=TenantContext(tenant_id, business_id, f"+91990000{index:04d}"),
            args=BookAppointmentArgs(service_id, doctor_id, start, redis.token, f"Patient {index}"),
            call_id=uuid.uuid4(), conversation_id=uuid.uuid4(),
            uow_factory=lambda: UnitOfWork(db_engine.async_session_factory), redis=redis, settings=settings,
        )

    results = await asyncio.gather(*(attempt(index) for index in range(100)))
    statuses = [result.status.value for result in results]
    assert statuses.count("success") == 1
    assert statuses.count("conflict") == 99
    assert len((await session.execute(select(Appointment).where(Appointment.tenant_id == tenant_id))).scalars().all()) == 1
    assert len((await session.execute(select(OutboxEvent).where(OutboxEvent.tenant_id == tenant_id))).scalars().all()) == 1
