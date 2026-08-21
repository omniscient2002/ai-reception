"""Usage metering service (doc §24.2): write provider-neutral usage records.

Idempotent on (tenant_id, dedupe_key) — a replay never double-counts. Cost
columns are snapshotted from the rate card + plan at write time so provider
price changes never rewrite history.
"""
import math
import uuid
from typing import Any

from sqlalchemy.dialects.postgresql import insert

from receptionist.application import rate_card_service
from receptionist.infrastructure.db.models import UsageRecord

_CALL_TICK_SECONDS = 6


async def record_call_usage(*, session: Any, tenant_id: uuid.UUID, call_id: uuid.UUID,
                            duration_seconds: int, provider: str, plan_id: str) -> None:
    ticks = max(1, math.ceil(duration_seconds / _CALL_TICK_SECONDS))
    seconds = int(ticks * _CALL_TICK_SECONDS)
    unit_cost, billable = await rate_card_service.resolve_cost(
        session=session, provider=provider, kind="call_minute",
        plan_id=plan_id, quantity=float(seconds),
    )
    dedupe = f"call:{call_id}:minute"
    stmt = insert(UsageRecord).values(
        tenant_id=tenant_id, kind="call_minute", quantity=float(seconds),
        call_id=call_id, provider=provider, dedupe_key=dedupe,
        unit_cost_paise=unit_cost, billable_cost_paise=billable,
    ).on_conflict_do_nothing(index_elements=["tenant_id", "dedupe_key"])
    await session.execute(stmt)


async def record_message_usage(*, session: Any, tenant_id: uuid.UUID,
                               message_id: uuid.UUID, channel: str, plan_id: str) -> None:
    provider = "whatsapp" if channel == "whatsapp" else channel
    unit_cost, billable = await rate_card_service.resolve_cost(
        session=session, provider=provider, kind=f"{channel}_msg",
        plan_id=plan_id, quantity=1.0,
    )
    dedupe = f"message:{message_id}:{channel}"
    stmt = insert(UsageRecord).values(
        tenant_id=tenant_id, kind=f"{channel}_msg", quantity=1.0,
        provider=provider, dedupe_key=dedupe,
        unit_cost_paise=unit_cost, billable_cost_paise=billable,
    ).on_conflict_do_nothing(index_elements=["tenant_id", "dedupe_key"])
    await session.execute(stmt)
