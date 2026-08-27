from datetime import UTC, datetime, timedelta

import pytest

from receptionist.infrastructure.db.models import OutboxEvent
from receptionist.infrastructure.db.repositories import SqlOutboxRepository


@pytest.mark.asyncio
async def test_outbox_dispatcher_selects_pending_events(session, seeded):
    event = OutboxEvent(
        tenant_id=seeded["tenant_id"], type="AppointmentBooked@v1",
        dedupe_key="integration-outbox-1", payload={"appointment_id": "test"},
    )
    session.add(event)
    await session.commit()
    pending = await SqlOutboxRepository(session).fetch_pending()
    assert "integration-outbox-1" in {item.dedupe_key for item in pending}


@pytest.mark.asyncio
async def test_fetch_pending_redelivery_window(session, seeded):
    now = datetime.now(UTC)
    retryable = OutboxEvent(
        tenant_id=seeded["tenant_id"], type="AppointmentBooked@v1",
        dedupe_key="outbox-retryable", payload={}, status="DISPATCHED", attempts=1,
        next_retry_at=now - timedelta(minutes=1), dispatched_at=now - timedelta(minutes=1),
    )
    future = OutboxEvent(
        tenant_id=seeded["tenant_id"], type="AppointmentBooked@v1",
        dedupe_key="outbox-future", payload={}, status="DISPATCHED", attempts=1,
        next_retry_at=now + timedelta(minutes=10), dispatched_at=now,
    )
    failed = OutboxEvent(
        tenant_id=seeded["tenant_id"], type="AppointmentBooked@v1",
        dedupe_key="outbox-failed", payload={}, status="FAILED", attempts=5, dispatched_at=now,
    )
    session.add_all([retryable, future, failed])
    await session.commit()

    keys = {item.dedupe_key for item in await SqlOutboxRepository(session).fetch_pending()}
    assert "outbox-retryable" in keys
    assert "outbox-future" not in keys
    assert "outbox-failed" not in keys
