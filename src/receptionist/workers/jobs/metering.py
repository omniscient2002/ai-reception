"""Usage metering worker (doc §24.2): consume CallEnded / MessageSent outbox
events and write idempotent usage_records with snapshotted costs."""
import uuid
from typing import Any

from sqlalchemy import select

from receptionist.application import rate_card_service, usage_service
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import ProcessedEvent
from receptionist.ports.canonical import PermanentError


async def meter_usage(ctx: dict[str, Any], payload: dict[str, Any]) -> None:
    tenant_id = payload["tenant_id"]
    data = payload["payload"]
    dedupe_key = payload["dedupe_key"]
    event_type = payload.get("type", "")

    async with db_engine.async_session_factory() as session:
        if (await session.execute(select(ProcessedEvent).where(
            ProcessedEvent.consumer == "meter_usage", ProcessedEvent.dedupe_key == dedupe_key,
        ))).scalars().first():
            return

        plan_id = await rate_card_service.active_plan_id(session, tenant_id)

        if event_type == "CallEnded@v1":
            try:
                call_id = uuid.UUID(str(data.get("call_id")))
            except (TypeError, ValueError) as exc:
                raise PermanentError("invalid call id") from exc
            duration = int(data.get("duration_seconds") or 0)
            await usage_service.record_call_usage(
                session=session, tenant_id=tenant_id, call_id=call_id,
                duration_seconds=duration, provider=str(data.get("provider") or "unknown"),
                plan_id=plan_id,
            )
        elif event_type == "MessageSent@v1":
            try:
                message_id = uuid.UUID(str(data.get("message_id")))
            except (TypeError, ValueError) as exc:
                raise PermanentError("invalid message id") from exc
            await usage_service.record_message_usage(
                session=session, tenant_id=tenant_id, message_id=message_id,
                channel=str(data.get("channel") or "whatsapp"), plan_id=plan_id,
            )
        else:
            raise PermanentError(f"unknown metering event type: {event_type}")

        session.add(ProcessedEvent(consumer="meter_usage", dedupe_key=dedupe_key))
        await session.commit()

