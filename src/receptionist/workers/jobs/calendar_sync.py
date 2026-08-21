"""Calendar sync worker job (doc 07 §22): mirror appointments out to external
calendars. Internal scheduler remains the source of truth; this only syncs."""
import uuid
from typing import Any

from arq import Retry
from sqlalchemy import select

from receptionist.application import calendar_service
from receptionist.composition import build_calendar_provider, credential_resolver
from receptionist.config import get_settings
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import (
    Appointment,
    CalendarConnection,
    Customer,
    Doctor,
    ProcessedEvent,
    Service,
    Tenant,
)
from receptionist.ports.calendar import CanonicalCalendarEvent
from receptionist.ports.canonical import PermanentError, RetryableError

_EVENT_TO_OP = {
    "AppointmentBooked@v1": "created",
    "AppointmentRescheduled@v1": "updated",
    "AppointmentCancelled@v1": "deleted",
}


async def calendar_sync(ctx: dict[str, Any], payload: dict[str, Any]) -> None:
    tenant_id = payload["tenant_id"]
    data = payload["payload"]
    dedupe_key = payload["dedupe_key"]
    op = _EVENT_TO_OP.get(payload.get("type", ""))
    if op is None:
        raise PermanentError(f"unknown calendar event type: {payload.get('type')}")

    settings = get_settings()
    async with db_engine.async_session_factory() as session:
        if (await session.execute(select(ProcessedEvent).where(
            ProcessedEvent.consumer == "calendar_sync", ProcessedEvent.dedupe_key == dedupe_key,
        ))).scalars().first():
            return
        try:
            appointment_id = uuid.UUID(str(data.get("appointment_id")))
        except (TypeError, ValueError) as exc:
            raise PermanentError("invalid appointment id") from exc

        row = (await session.execute(
            select(Appointment, Customer, Service, Doctor, Tenant)
            .join(Customer, Customer.id == Appointment.customer_id)
            .join(Service, Service.id == Appointment.service_id)
            .join(Doctor, Doctor.id == Appointment.doctor_id)
            .join(Tenant, Tenant.id == Appointment.tenant_id)
            .where(Appointment.tenant_id == tenant_id, Appointment.id == appointment_id)
        )).first()
        if not row:
            raise PermanentError("appointment not found")
        appointment, customer, service, doctor, tenant = row

        connection = (await session.execute(select(CalendarConnection).where(
            CalendarConnection.tenant_id == tenant_id,
            CalendarConnection.status == "active",
            (CalendarConnection.doctor_id == appointment.doctor_id)
            | (CalendarConnection.doctor_id.is_(None)),
        ))).scalars().first()

        if connection is None:
            # No external calendar configured — terminal success, nothing to sync.
            session.add(ProcessedEvent(consumer="calendar_sync", dedupe_key=dedupe_key))
            await session.commit()
            return

        access_token: str | None = None
        if connection.provider in ("google", "microsoft"):
            access_token = await credential_resolver.resolve(connection)
        provider = build_calendar_provider(connection, access_token=access_token)
        event = CanonicalCalendarEvent(
            summary=f"{service.name} — {doctor.full_name}",
            start=appointment.start_at, end=appointment.end_at,
            timezone=tenant.timezone or settings.ist_tz,
            description=f"Patient: {customer.full_name}",
        )

        try:
            if op == "created":
                await calendar_service.sync_appointment_created(
                    session=session, tenant_id=tenant_id, appointment_id=appointment.id,
                    provider=provider, connection=connection, event=event,
                )
            elif op == "updated":
                await calendar_service.sync_appointment_updated(
                    session=session, tenant_id=tenant_id, appointment_id=appointment.id,
                    provider=provider, connection=connection, event=event,
                )
            elif op == "deleted":
                await calendar_service.sync_appointment_deleted(
                    session=session, appointment_id=appointment.id,
                    provider=provider, connection=connection,
                )
            session.add(ProcessedEvent(consumer="calendar_sync", dedupe_key=dedupe_key))
            await session.commit()
        except RetryableError:
            await session.rollback()
            raise Retry(defer=ctx.get("job_try", 1) * 10)
        except PermanentError:
            await session.rollback()
            raise
