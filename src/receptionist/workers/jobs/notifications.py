
import uuid
from typing import Any

from arq import Retry
from sqlalchemy import select

from receptionist.composition import build_messaging_provider
from receptionist.config import get_settings
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import (
    Appointment,
    Customer,
    Doctor,
    Message,
    OutboxEvent,
    ProcessedEvent,
    Service,
)
from receptionist.ports.canonical import PermanentError, RetryableError


async def send_notification(ctx: dict[str, Any], payload: dict[str, Any]) -> None:
    tenant_id = payload["tenant_id"]
    data = payload["payload"]
    dedupe_key = payload["dedupe_key"]
    settings = get_settings()
    provider = build_messaging_provider(settings)
    async with db_engine.async_session_factory() as session:
        if (await session.execute(select(ProcessedEvent).where(ProcessedEvent.consumer == "send_notification", ProcessedEvent.dedupe_key == dedupe_key))).scalars().first():
            return
        try:
            appointment_id = uuid.UUID(str(data.get("appointment_id")))
        except (TypeError, ValueError) as exc:
            raise PermanentError("invalid appointment id") from exc
        row = (await session.execute(select(Appointment, Customer, Service, Doctor).join(Customer, Customer.id == Appointment.customer_id).join(Service, Service.id == Appointment.service_id).join(Doctor, Doctor.id == Appointment.doctor_id).where(Appointment.tenant_id == tenant_id, Appointment.id == appointment_id))).first()
        if not row:
            raise PermanentError("appointment not found")
        appointment, customer, service, doctor = row
        message = Message(tenant_id=tenant_id, customer_id=customer.id, channel="whatsapp", template=settings.whatsapp_template_name, related_appointment_id=appointment.id, idempotency_key=dedupe_key)
        session.add(message)
        try:
            result = await provider.send_template(
                to_e164=customer.phone_e164, template=settings.whatsapp_template_name,
                params=[customer.full_name, service.name, appointment.start_at.isoformat(), doctor.full_name, appointment.confirmation_code],
                idempotency_key=dedupe_key, language=settings.whatsapp_template_lang,
            )
            message.status = "SENT"
            message.provider_message_id = result.message_id
            await session.flush()
            session.add(OutboxEvent(
                tenant_id=tenant_id, type="MessageSent@v1",
                dedupe_key=f"message:{message.id}:sent",
                payload={"message_id": str(message.id), "channel": "whatsapp"},
            ))
            session.add(ProcessedEvent(consumer="send_notification", dedupe_key=dedupe_key))
            await session.commit()
        except RetryableError:
            await session.rollback()
            raise Retry(defer=ctx.get("job_try", 1) * 10)
        except PermanentError:
            message.status = "FAILED"
            await session.commit()
            raise
