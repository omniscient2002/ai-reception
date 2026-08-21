"""Rate card / plan cost resolution (doc §24.1, §24.2).

Two cost columns per usage row: unit_cost_paise (what the provider charges us,
from rate_cards) and billable_cost_paise (what we charge the tenant, from their
plan). Both are snapshotted at write time — price changes never rewrite history.
"""
import math
import uuid
from typing import Any

from sqlalchemy import select

from receptionist.infrastructure.db.models import Plan, RateCard, Subscription

DEFAULT_PLAN = "starter"


async def _latest_rate(session: Any, *, provider: str, kind: str) -> int:
    row = (await session.execute(
        select(RateCard.rate_paise)
        .where(RateCard.provider == provider, RateCard.kind == kind)
        .order_by(RateCard.effective_from.desc())
        .limit(1)
    )).scalar_one_or_none()
    return int(row) if row is not None else 0


async def _plan(session: Any, plan_id: str) -> Plan | None:
    plan: Plan | None = await session.get(Plan, plan_id)
    return plan


async def active_plan_id(session: Any, tenant_id: uuid.UUID) -> str:
    sub = (await session.execute(
        select(Subscription.plan_id)
        .where(Subscription.tenant_id == tenant_id)
        .order_by(Subscription.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()
    return str(sub) if sub else DEFAULT_PLAN


async def resolve_cost(*, session: Any, provider: str, kind: str, plan_id: str,
                       quantity: float) -> tuple[int, int]:
    unit_rate = await _latest_rate(session, provider=provider, kind=kind)
    plan = await _plan(session, plan_id)
    per_minute = plan.per_minute_paise if plan else 0
    per_message = plan.per_message_paise if plan else 0

    if kind == "call_minute":
        minutes = max(1, math.ceil(quantity / 60.0))
        unit_cost = minutes * unit_rate
        billable = minutes * per_minute
    else:
        count = int(quantity)
        unit_cost = count * unit_rate
        billable = count * per_message
    return unit_cost, billable
