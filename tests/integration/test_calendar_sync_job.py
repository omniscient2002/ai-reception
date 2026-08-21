import pytest
import pytest_asyncio
from sqlalchemy import select, text

from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import (
    CalendarConnection,
    ExternalResourceMapping,
    ProcessedEvent,
)
from receptionist.workers.jobs.calendar_sync import calendar_sync
from tests.conftest import mk_tenant_with_data


@pytest_asyncio.fixture
async def seeded_calendar_tenant(_setup_db):
    async with _setup_db() as s:
        await s.execute(text("TRUNCATE TABLE tenants, users CASCADE;"))
        await s.commit()
    async with _setup_db() as s:
        t = await mk_tenant_with_data(s, "CalClinic")
    return t


def _payload(t: dict, event_type: str, dedupe: str = "cal-dedupe-1") -> dict:
    return {
        "tenant_id": t["tenant_id"],
        "payload": {"appointment_id": str(t["appointment_id"])},
        "dedupe_key": dedupe,
        "type": event_type,
    }


@pytest.mark.asyncio
async def test_calendar_sync_no_connection_marks_processed(seeded_calendar_tenant):
    await calendar_sync({"job_try": 1}, _payload(seeded_calendar_tenant, "AppointmentBooked@v1", dedupe="cal-noconn-1"))
    async with db_engine.async_session_factory() as session:
        processed = (await session.execute(select(ProcessedEvent).where(
            ProcessedEvent.consumer == "calendar_sync", ProcessedEvent.dedupe_key == "cal-noconn-1",
        ))).scalars().first()
        assert processed is not None
        mapping = (await session.execute(select(ExternalResourceMapping).where(
            ExternalResourceMapping.resource_id == seeded_calendar_tenant["appointment_id"],
        ))).scalars().first()
        assert mapping is None


@pytest.mark.asyncio
async def test_calendar_sync_internal_connection_creates_mapping(seeded_calendar_tenant):
    t = seeded_calendar_tenant
    async with db_engine.async_session_factory() as session:
        session.add(CalendarConnection(
            tenant_id=t["tenant_id"], doctor_id=t["doctor_id"],
            provider="internal", calendar_id="internal-cal",
        ))
        await session.commit()

    await calendar_sync({"job_try": 1}, _payload(t, "AppointmentBooked@v1", dedupe="cal-create-1"))

    async with db_engine.async_session_factory() as session:
        mapping = (await session.execute(select(ExternalResourceMapping).where(
            ExternalResourceMapping.resource_id == t["appointment_id"],
        ))).scalars().first()
        assert mapping is not None
        assert mapping.external_system == "internal"


@pytest.mark.asyncio
async def test_calendar_sync_is_idempotent(seeded_calendar_tenant):
    t = seeded_calendar_tenant
    async with db_engine.async_session_factory() as session:
        session.add(CalendarConnection(
            tenant_id=t["tenant_id"], doctor_id=t["doctor_id"],
            provider="internal", calendar_id="internal-cal",
        ))
        await session.commit()

    payload = _payload(t, "AppointmentBooked@v1", dedupe="cal-idem-1")
    await calendar_sync({"job_try": 1}, payload)
    await calendar_sync({"job_try": 1}, payload)

    async with db_engine.async_session_factory() as session:
        mappings = (await session.execute(select(ExternalResourceMapping).where(
            ExternalResourceMapping.resource_id == t["appointment_id"],
        ))).scalars().all()
        assert len(mappings) == 1


@pytest.mark.asyncio
async def test_calendar_sync_cancelled_deletes_mapping(seeded_calendar_tenant):
    t = seeded_calendar_tenant
    async with db_engine.async_session_factory() as session:
        session.add(CalendarConnection(
            tenant_id=t["tenant_id"], doctor_id=t["doctor_id"],
            provider="internal", calendar_id="internal-cal",
        ))
        await session.commit()

    await calendar_sync({"job_try": 1}, _payload(t, "AppointmentBooked@v1", dedupe="cal-cancel-create"))

    async with db_engine.async_session_factory() as session:
        mapping = (await session.execute(select(ExternalResourceMapping).where(
            ExternalResourceMapping.resource_id == t["appointment_id"],
        ))).scalars().first()
        assert mapping is not None

    await calendar_sync({"job_try": 1}, _payload(t, "AppointmentCancelled@v1", dedupe="cal-cancel-delete"))

    async with db_engine.async_session_factory() as session:
        mapping = (await session.execute(select(ExternalResourceMapping).where(
            ExternalResourceMapping.resource_id == t["appointment_id"],
        ))).scalars().first()
        assert mapping is None
