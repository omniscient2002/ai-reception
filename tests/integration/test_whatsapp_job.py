import pytest
from sqlalchemy import select

from receptionist.infrastructure.db.models import Message, ProcessedEvent
from receptionist.ports.canonical import PermanentError
from receptionist.workers.jobs.notifications import send_notification


@pytest.mark.asyncio
async def test_whatsapp_job_rejects_missing_appointment(session, seeded):
    with pytest.raises(PermanentError):
        await send_notification(
            {"job_try": 1},
            {"tenant_id": seeded["tenant_id"], "payload": {"appointment_id": "missing"}, "dedupe_key": "missing-appointment"},
        )
    assert (await session.execute(select(Message))).scalars().all() == []
    processed = (await session.execute(select(ProcessedEvent).where(
        ProcessedEvent.consumer == "send_notification", ProcessedEvent.dedupe_key == "missing-appointment",
    ))).scalars().all()
    assert processed == []
