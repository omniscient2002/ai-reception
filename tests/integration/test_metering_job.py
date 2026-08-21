import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select, text

from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import ProcessedEvent, UsageRecord
from receptionist.workers.jobs.metering import meter_usage
from tests.conftest import mk_tenant_with_data


@pytest_asyncio.fixture
async def metering_tenant(_setup_db):
    async with _setup_db() as s:
        await s.execute(text("TRUNCATE TABLE tenants, users CASCADE;"))
        await s.commit()
    async with _setup_db() as s:
        t = await mk_tenant_with_data(s, "MeterClinic")
    return t


def _payload(t: dict, event_type: str, dedupe: str, **data) -> dict:
    return {"tenant_id": t["tenant_id"], "payload": data, "dedupe_key": dedupe, "type": event_type}


@pytest.mark.asyncio
async def test_meter_usage_call_ended(metering_tenant):
    call_id = uuid.uuid4()
    await meter_usage({"job_try": 1}, _payload(
        metering_tenant, "CallEnded@v1", "meter-call-1",
        call_id=str(call_id), duration_seconds=120, provider="vapi",
    ))
    async with db_engine.async_session_factory() as session:
        row = (await session.execute(select(UsageRecord).where(
            UsageRecord.tenant_id == metering_tenant["tenant_id"],
        ))).scalars().first()
        assert row is not None
        assert row.kind == "call_minute"
        assert row.quantity == 120.0
        # 120s -> 2 minutes -> vapi 200/min = 400 unit, starter 300/min = 600 billable
        assert row.unit_cost_paise == 400
        assert row.billable_cost_paise == 600


@pytest.mark.asyncio
async def test_meter_usage_message_sent(metering_tenant):
    message_id = uuid.uuid4()
    await meter_usage({"job_try": 1}, _payload(
        metering_tenant, "MessageSent@v1", "meter-msg-1",
        message_id=str(message_id), channel="whatsapp",
    ))
    async with db_engine.async_session_factory() as session:
        row = (await session.execute(select(UsageRecord).where(
            UsageRecord.tenant_id == metering_tenant["tenant_id"],
        ))).scalars().first()
        assert row is not None
        assert row.kind == "whatsapp_msg"


@pytest.mark.asyncio
async def test_meter_usage_is_idempotent(metering_tenant):
    call_id = uuid.uuid4()
    payload = _payload(
        metering_tenant, "CallEnded@v1", "meter-idem-1",
        call_id=str(call_id), duration_seconds=60, provider="vapi",
    )
    await meter_usage({"job_try": 1}, payload)
    await meter_usage({"job_try": 1}, payload)
    async with db_engine.async_session_factory() as session:
        rows = (await session.execute(select(UsageRecord).where(
            UsageRecord.tenant_id == metering_tenant["tenant_id"],
        ))).scalars().all()
        assert len(rows) == 1
        processed = (await session.execute(select(ProcessedEvent).where(
            ProcessedEvent.consumer == "meter_usage", ProcessedEvent.dedupe_key == "meter-idem-1",
        ))).scalars().all()
        assert len(processed) == 1
