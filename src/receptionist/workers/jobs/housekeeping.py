from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete

from receptionist.infrastructure.db.engine import async_session_factory
from receptionist.infrastructure.db.models import OutboxEvent, ProcessedEvent


async def housekeeping(ctx: Any) -> None:
    cutoff = datetime.now(UTC) - timedelta(hours=24)
    async with async_session_factory() as session:
        await session.execute(delete(OutboxEvent).where(OutboxEvent.status == "DONE", OutboxEvent.created_at < cutoff))
        await session.execute(delete(ProcessedEvent).where(ProcessedEvent.processed_at < cutoff))
        await session.commit()
