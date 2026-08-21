import asyncio
from datetime import UTC, datetime

import structlog
from arq import create_pool

from receptionist.infrastructure.db.engine import async_session_factory
from receptionist.infrastructure.db.repositories import SqlOutboxRepository

logger = structlog.get_logger(__name__)

# Event type -> worker job(s). A booking fans out to both the WhatsApp
# confirmation and the calendar sync; cancellation only needs calendar sync.
# Call end and message send are metered into the usage ledger.
OUTBOX_ROUTES: dict[str, list[str]] = {
    "AppointmentBooked@v1": ["send_notification", "calendar_sync"],
    "AppointmentRescheduled@v1": ["send_notification", "calendar_sync"],
    "AppointmentCancelled@v1": ["calendar_sync"],
    "AppointmentConfirmationRequested@v1": ["send_notification"],
    "CallEnded@v1": ["meter_usage"],
    "MessageSent@v1": ["meter_usage"],
    "DsrRequested@v1": ["process_dsr"],
}

DEFAULT_ROUTES = ["send_notification"]


async def dispatcher_loop() -> None:
    from receptionist.workers.main import WorkerSettings
    redis_pool = await create_pool(WorkerSettings.redis_settings)

    while True:
        try:
            async with async_session_factory() as session:
                repo = SqlOutboxRepository(session)
                pending = await repo.fetch_pending(200)
                for event in pending:
                    job_envelope = {
                        "tenant_id": event.tenant_id,
                        "payload": event.payload,
                        "dedupe_key": event.dedupe_key,
                        "type": event.type,
                    }
                    for job_name in OUTBOX_ROUTES.get(event.type, DEFAULT_ROUTES):
                        await redis_pool.enqueue_job(job_name, dict(job_envelope))
                    event.status = "DISPATCHED"
                    event.dispatched_at = datetime.now(UTC)
                await session.commit()
        except Exception as e:
            logger.error("outbox_dispatcher_error", error=str(e))

        await asyncio.sleep(2)
