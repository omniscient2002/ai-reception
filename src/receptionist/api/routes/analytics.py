from collections import Counter
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.domain.rbac import (
    APPOINTMENT_READ,
    CALL_READ,
    TOOL_READ,
    UserContext,
    require,
)
from receptionist.infrastructure.db.models import (
    Appointment,
    Call,
    Service,
    ToolExecution,
)

router = APIRouter(prefix="/v1/admin", tags=["admin"])

IST = ZoneInfo("Asia/Kolkata")
_PERIOD_DAYS = 30


def _authorize(caller: CallerContext) -> UserContext:
    ctx = UserContext(caller.tenant_id, caller.user_id, caller.role)
    for perm in (CALL_READ, APPOINTMENT_READ, TOOL_READ):
        require(ctx, perm)
    return ctx


def _ist_today(now: datetime) -> datetime:
    return now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)


def _pct_delta(current: int, previous: int) -> float | None:
    if not previous:
        return None
    return round((current - previous) / previous * 100, 1)


@router.get("/analytics/summary")
async def analytics_summary(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    """Read model for the Analytics screen (doc 19). Business + operational
    metrics computed server-side under RLS; AI-quality metrics (accuracy,
    hallucination) are not stored yet and are deliberately absent."""
    _authorize(caller)
    now = datetime.now(UTC)
    today = _ist_today(now)
    period_start = today - timedelta(days=_PERIOD_DAYS - 1)
    prev_start = period_start - timedelta(days=_PERIOD_DAYS)

    async with rls_uow_factory(caller.tenant_id) as tx:
        calls_total = (await tx.session.execute(
            select(func.count()).select_from(Call).where(Call.started_at >= period_start)
        )).scalar_one()
        answered = (await tx.session.execute(
            select(func.count()).select_from(Call).where(
                Call.started_at >= period_start,
                Call.status != "FAILED",
            )
        )).scalar_one()
        prev_calls = (await tx.session.execute(
            select(func.count()).select_from(Call).where(
                Call.started_at >= prev_start, Call.started_at < period_start,
            )
        )).scalar_one()
        appointments_total = (await tx.session.execute(
            select(func.count()).select_from(Appointment).where(
                Appointment.appointment_day >= period_start.date(),
                Appointment.active.is_(True),
            )
        )).scalar_one()
        prev_appointments = (await tx.session.execute(
            select(func.count()).select_from(Appointment).where(
                Appointment.appointment_day >= prev_start.date(),
                Appointment.appointment_day < period_start.date(),
                Appointment.active.is_(True),
            )
        )).scalar_one()
        failed_actions = (await tx.session.execute(
            select(func.count()).select_from(ToolExecution).where(
                ToolExecution.status == "FAILED",
                ToolExecution.created_at >= period_start,
            )
        )).scalar_one()
        avg_latency = (await tx.session.execute(
            select(func.avg(ToolExecution.latency_ms)).where(
                ToolExecution.created_at >= period_start,
            )
        )).scalar_one()
        revenue_paise = (await tx.session.execute(
            select(func.coalesce(func.sum(Service.price_paise), 0))
            .select_from(Appointment)
            .join(Service, Service.id == Appointment.service_id)
            .where(
                Appointment.appointment_day >= period_start.date(),
                Appointment.active.is_(True),
            )
        )).scalar_one()

        call_rows = (await tx.session.execute(
            select(Call.started_at, Call.status).where(Call.started_at >= period_start)
        )).all()

    by_day: Counter[object] = Counter()
    for started_at, _ in call_rows:
        if started_at is not None:
            by_day[started_at.astimezone(IST).date()] += 1

    calls_trend: list[dict[str, object]] = []
    for i in range(_PERIOD_DAYS - 1, -1, -1):
        day = today.date() - timedelta(days=i)
        calls_trend.append({
            "label": f"{day.strftime('%b')} {day.day}",
            "calls": by_day.get(day, 0),
        })

    conversion = round(100 * appointments_total / calls_total, 1) if calls_total else None

    return {
        "period_days": _PERIOD_DAYS,
        "calls_total": calls_total,
        "calls_delta_pct": _pct_delta(calls_total, prev_calls),
        "appointments_total": appointments_total,
        "appointments_delta_pct": _pct_delta(appointments_total, prev_appointments),
        "conversion_pct": conversion,
        "revenue_paise": int(revenue_paise) if revenue_paise is not None else 0,
        "failed_actions": failed_actions,
        "avg_tool_latency_ms": round(float(avg_latency), 1) if avg_latency is not None else None,
        "calls_trend": calls_trend,
        "funnel": [
            {"label": "Calls received", "value": calls_total},
            {"label": "Answered", "value": answered},
            {"label": "Bookings", "value": appointments_total},
        ],
    }
