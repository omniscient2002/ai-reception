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
