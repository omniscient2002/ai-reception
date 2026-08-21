"""Calendar sync application service (doc 07 §22).

External calendars are sync targets only. Idempotency is guaranteed by the
`external_resource_mappings` table: create is guarded by (resource_type,
resource_id) uniqueness, so a replayed event never double-creates.
"""
import uuid
from typing import Any

from sqlalchemy import select

from receptionist.infrastructure.db.models import ExternalResourceMapping
from receptionist.ports.calendar import CalendarProvider, CanonicalCalendarEvent

RESOURCE_TYPE_APPOINTMENT = "appointment"


async def _find_mapping(session: Any, *, provider: str, appointment_id: uuid.UUID) -> ExternalResourceMapping | None:
    result: ExternalResourceMapping | None = (await session.execute(select(ExternalResourceMapping).where(
        ExternalResourceMapping.external_system == provider,
        ExternalResourceMapping.resource_type == RESOURCE_TYPE_APPOINTMENT,
        ExternalResourceMapping.resource_id == appointment_id,
    ))).scalars().first()
    return result


async def sync_appointment_created(*, session: Any, tenant_id: uuid.UUID, appointment_id: uuid.UUID,
                                   provider: CalendarProvider, connection: Any,
                                   event: CanonicalCalendarEvent) -> None:
    existing = await _find_mapping(session, provider=connection.provider, appointment_id=appointment_id)
    if existing is not None:
        return
    external = await provider.create_event(
        calendar_id=connection.calendar_id, event=event,
        idempotency_key=f"appointment:{appointment_id}:create",
    )
    session.add(ExternalResourceMapping(
        tenant_id=tenant_id, external_system=connection.provider,
        external_id=external.value, resource_type=RESOURCE_TYPE_APPOINTMENT,
        resource_id=appointment_id,
    ))


async def sync_appointment_updated(*, session: Any, tenant_id: uuid.UUID, appointment_id: uuid.UUID,
                                   provider: CalendarProvider, connection: Any,
                                   event: CanonicalCalendarEvent) -> None:
    mapping = await _find_mapping(session, provider=connection.provider, appointment_id=appointment_id)
    if mapping is None:
        await sync_appointment_created(
            session=session, tenant_id=tenant_id, appointment_id=appointment_id,
            provider=provider, connection=connection, event=event,
        )
        return
    await provider.update_event(
        calendar_id=connection.calendar_id, external_id=mapping.external_id, event=event,
    )


async def sync_appointment_deleted(*, session: Any, appointment_id: uuid.UUID,
                                   provider: CalendarProvider, connection: Any) -> None:
    mapping = await _find_mapping(session, provider=connection.provider, appointment_id=appointment_id)
    if mapping is None:
        return
    await provider.delete_event(calendar_id=connection.calendar_id, external_id=mapping.external_id)
    await session.delete(mapping)
