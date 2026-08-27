import asyncio
from datetime import UTC, datetime, timedelta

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

MAX_DELIVERY_ATTEMPTS = 5


def _retry_delay(attempts: int) -> timedelta:
    """Exponential backoff capped at one hour."""
    return timedelta(seconds=min(2 ** attempts * 30, 3600))


async def dispatcher_loop() -> None:
    from receptionist.workers.main import WorkerSettings
    redis_pool = await create_pool(WorkerSettings.redis_settings)

    while True:
        try:
            async with async_session_factory() as session:
                repo = SqlOutboxRepository(session)
                events = await repo.fetch_pending(200, max_attempts=MAX_DELIVERY_ATTEMPTS)
                for event in events:
                    now = datetime.now(UTC)
                    event.attempts += 1
                    event.dispatched_at = now
                    job_envelope = {
                        "tenant_id": event.tenant_id,
                        "payload": event.payload,
                        "dedupe_key": event.dedupe_key,
                        "type": event.type,
                    }
                    for job_name in OUTBOX_ROUTES.get(event.type, DEFAULT_ROUTES):
                        await redis_pool.enqueue_job(job_name, dict(job_envelope))
                    if event.attempts < MAX_DELIVERY_ATTEMPTS:
                        event.status = "DISPATCHED"
                        event.next_retry_at = now + _retry_delay(event.attempts)
                    else:
                        event.status = "FAILED"
                        event.next_retry_at = None
                        logger.error(
                            "outbox_failed", type=event.type,
                            dedupe_key=event.dedupe_key, attempts=event.attempts,
                        )
                await session.commit()
        except Exception as e:
            logger.error("outbox_dispatcher_error", error=str(e))

        await asyncio.sleep(2)
