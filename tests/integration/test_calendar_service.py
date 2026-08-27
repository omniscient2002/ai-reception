import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from receptionist.application import calendar_service
from receptionist.infrastructure.db.models import ExternalResourceMapping, Tenant
from receptionist.ports.calendar import CanonicalCalendarEvent, ExternalId


async def _new_tenant(session) -> uuid.UUID:
    t = Tenant(name="cal-test", timezone="Asia/Kolkata")
    session.add(t)
    await session.flush()
    return t.id


class FakeCalendarProvider:
    def __init__(self) -> None:
        self.created: list[str] = []
        self.updated: list[str] = []
        self.deleted: list[str] = []

    async def create_event(self, *, calendar_id: str, event: CanonicalCalendarEvent,
                           idempotency_key: str) -> ExternalId:
        self.created.append(idempotency_key)
        return ExternalId(value=f"ext-{uuid.uuid4()}")

    async def update_event(self, *, calendar_id: str, external_id: str,
                           event: CanonicalCalendarEvent) -> None:
        self.updated.append(external_id)

    async def delete_event(self, *, calendar_id: str, external_id: str) -> None:
        self.deleted.append(external_id)


def _connection(provider: str = "google") -> SimpleNamespace:
    return SimpleNamespace(provider=provider, calendar_id="cal-1")


def _event() -> CanonicalCalendarEvent:
    start = datetime(2026, 8, 21, 10, 0, tzinfo=UTC)
    return CanonicalCalendarEvent(
        summary="Dental Cleaning", start=start, end=start + timedelta(minutes=30),
        timezone="Asia/Kolkata",
    )


@pytest.mark.asyncio
async def test_sync_created_writes_mapping_and_calls_provider(session):
    provider = FakeCalendarProvider()
    appointment_id = uuid.uuid4()
    await calendar_service.sync_appointment_created(
        session=session, tenant_id=await _new_tenant(session), appointment_id=appointment_id,
        provider=provider, connection=_connection(), event=_event(),
    )
    await session.commit()
    assert len(provider.created) == 1
    mapping = (await session.execute(select(ExternalResourceMapping).where(
        ExternalResourceMapping.resource_id == appointment_id,
    ))).scalars().first()
    assert mapping is not None
    assert mapping.external_id.startswith("ext-")


@pytest.mark.asyncio
async def test_sync_created_is_idempotent(session):
    provider = FakeCalendarProvider()
    tenant_id = await _new_tenant(session)
    appointment_id = uuid.uuid4()
    await calendar_service.sync_appointment_created(
        session=session, tenant_id=tenant_id, appointment_id=appointment_id,
        provider=provider, connection=_connection(), event=_event(),
    )
    await session.commit()
    await calendar_service.sync_appointment_created(
        session=session, tenant_id=tenant_id, appointment_id=appointment_id,
        provider=provider, connection=_connection(), event=_event(),
    )
    await session.commit()
    assert len(provider.created) == 1


@pytest.mark.asyncio
async def test_sync_updated_falls_back_to_create(session):
    provider = FakeCalendarProvider()
    appointment_id = uuid.uuid4()
    await calendar_service.sync_appointment_updated(
        session=session, tenant_id=await _new_tenant(session), appointment_id=appointment_id,
        provider=provider, connection=_connection(), event=_event(),
    )
    await session.commit()
    assert len(provider.created) == 1
    assert len(provider.updated) == 0


@pytest.mark.asyncio
async def test_sync_updated_updates_existing_mapping(session):
    provider = FakeCalendarProvider()
    tenant_id = await _new_tenant(session)
    appointment_id = uuid.uuid4()
    await calendar_service.sync_appointment_created(
        session=session, tenant_id=tenant_id, appointment_id=appointment_id,
        provider=provider, connection=_connection(), event=_event(),
    )
    await session.commit()
    await calendar_service.sync_appointment_updated(
        session=session, tenant_id=tenant_id, appointment_id=appointment_id,
        provider=provider, connection=_connection(), event=_event(),
    )
    await session.commit()
    assert len(provider.updated) == 1
    mapping = (await session.execute(select(ExternalResourceMapping).where(
        ExternalResourceMapping.resource_id == appointment_id,
    ))).scalars().first()
    assert provider.updated[0] == mapping.external_id


@pytest.mark.asyncio
async def test_sync_deleted_removes_mapping(session):
    provider = FakeCalendarProvider()
    tenant_id = await _new_tenant(session)
    appointment_id = uuid.uuid4()
    await calendar_service.sync_appointment_created(
        session=session, tenant_id=tenant_id, appointment_id=appointment_id,
        provider=provider, connection=_connection(), event=_event(),
    )
    await session.commit()
    await calendar_service.sync_appointment_deleted(
        session=session, appointment_id=appointment_id,
        provider=provider, connection=_connection(),
    )
    await session.commit()
    assert len(provider.deleted) == 1
    mapping = (await session.execute(select(ExternalResourceMapping).where(
        ExternalResourceMapping.resource_id == appointment_id,
    ))).scalars().first()
    assert mapping is None


@pytest.mark.asyncio
async def test_sync_deleted_noop_when_no_mapping(session):
    provider = FakeCalendarProvider()
    await calendar_service.sync_appointment_deleted(
        session=session, appointment_id=uuid.uuid4(),
        provider=provider, connection=_connection(),
    )
    await session.commit()
    assert provider.deleted == []
