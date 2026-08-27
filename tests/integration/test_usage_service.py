import uuid

import pytest
from sqlalchemy import select

from receptionist.application import usage_service
from receptionist.infrastructure.db.models import Tenant, UsageRecord


async def _new_tenant(session) -> uuid.UUID:
    t = Tenant(name="usage-test", timezone="Asia/Kolkata")
    session.add(t)
    await session.flush()
    return t.id


@pytest.mark.asyncio
async def test_record_call_usage_is_idempotent_and_snapshots_cost(session):
    tenant_id = await _new_tenant(session)
    call_id = uuid.uuid4()
    await usage_service.record_call_usage(
        session=session, tenant_id=tenant_id, call_id=call_id,
        duration_seconds=65, provider="vapi", plan_id="starter",
    )
    await session.commit()
    await usage_service.record_call_usage(
        session=session, tenant_id=tenant_id, call_id=call_id,
        duration_seconds=65, provider="vapi", plan_id="starter",
    )
    await session.commit()
    rows = (await session.execute(select(UsageRecord).where(
        UsageRecord.tenant_id == tenant_id,
    ))).scalars().all()
    assert len(rows) == 1
    # 65s -> ceil to 6s ticks = 11 ticks -> 66s -> 2 started minutes
    assert rows[0].quantity == 66.0
    assert rows[0].kind == "call_minute"
    # unit: vapi call_minute = 200 paise/min -> 400; billable: starter 300/min -> 600
    assert rows[0].unit_cost_paise == 400
    assert rows[0].billable_cost_paise == 600


@pytest.mark.asyncio
async def test_record_message_usage_snapshots_cost(session):
    tenant_id = await _new_tenant(session)
    message_id = uuid.uuid4()
    await usage_service.record_message_usage(
        session=session, tenant_id=tenant_id, message_id=message_id,
        channel="whatsapp", plan_id="starter",
    )
    await session.commit()
    await usage_service.record_message_usage(
        session=session, tenant_id=tenant_id, message_id=message_id,
        channel="whatsapp", plan_id="starter",
    )
    await session.commit()
    rows = (await session.execute(select(UsageRecord).where(
        UsageRecord.tenant_id == tenant_id,
    ))).scalars().all()
    assert len(rows) == 1
    assert rows[0].kind == "whatsapp_msg"
    assert rows[0].quantity == 1.0
    # unit: whatsapp whatsapp_msg = 25 paise; billable: starter 50 paise/msg
    assert rows[0].unit_cost_paise == 25
    assert rows[0].billable_cost_paise == 50
