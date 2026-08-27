from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete

from receptionist.infrastructure.db.engine import async_session_factory
from receptionist.infrastructure.db.models import OutboxEvent, ProcessedEvent


async def housekeeping(ctx: Any) -> None:
    cutoff = datetime.now(UTC) - timedelta(hours=24)
    stale_dispatch = datetime.now(UTC) - timedelta(days=7)
    async with async_session_factory() as session:
        # Terminal outbox events are safe to remove: DONE (acknowledged) and FAILED
        # (delivery attempts exhausted and logged by the dispatcher).
        await session.execute(delete(OutboxEvent).where(OutboxEvent.status.in_(["DONE", "FAILED"])))
        # Safety net for DISPATCHED rows that somehow escaped dead-lettering.
        await session.execute(delete(OutboxEvent).where(
            OutboxEvent.status == "DISPATCHED", OutboxEvent.dispatched_at < stale_dispatch))
        await session.execute(delete(ProcessedEvent).where(ProcessedEvent.processed_at < cutoff))
        await session.commit()
