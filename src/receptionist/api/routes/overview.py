from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.domain.rbac import (
    APPOINTMENT_READ,
    CALL_READ,
    CUSTOMER_READ,
    UserContext,
    require,
)
from receptionist.infrastructure.db.models import Appointment, Call, Customer

router = APIRouter(prefix="/v1/admin", tags=["admin"])

IST = ZoneInfo("Asia/Kolkata")

_ANSWERED = frozenset({"ENDED", "ACTIVE", "TRANSFERRING", "ENDING"})
_LIVE = frozenset({"RINGING", "ACTIVE", "TRANSFERRING", "ENDING"})


def _authorize(caller: CallerContext) -> UserContext:
    ctx = UserContext(caller.tenant_id, caller.user_id, caller.role)
    for perm in (CALL_READ, APPOINTMENT_READ, CUSTOMER_READ):
        require(ctx, perm)
    return ctx


def _day_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def _ist_hour(dt: datetime) -> int:
    return dt.astimezone(IST).hour


async def _day_metrics(session: Any, start: datetime, end: datetime) -> tuple[int, int, int, int]:
    total = (await session.execute(
        select(func.count()).select_from(Call).where(
            Call.started_at >= start, Call.started_at < end,
        )
    )).scalar_one()
    answered = (await session.execute(
        select(func.count()).select_from(Call).where(
            Call.started_at >= start, Call.started_at < end,
            Call.status.in_(_ANSWERED),
        )
    )).scalar_one()
    appointments = (await session.execute(
        select(func.count()).select_from(Appointment).where(
            Appointment.appointment_day == start.astimezone(IST).date(),
            Appointment.active.is_(True),
        )
    )).scalar_one()
    leads = (await session.execute(
        select(func.count()).select_from(Customer).where(
            Customer.created_at >= start, Customer.created_at < end,
        )
    )).scalar_one()
    return total, answered, appointments, leads


def _pct_delta(current: int, previous: int) -> float | None:
    if not previous:
        return None
    return round((current - previous) / previous * 100, 1)


@router.get("/overview")
async def get_overview(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    """Purpose-built read model for the Overview screen (doc 19). Aggregates are
    computed server-side from the authoritative database under RLS."""
    _authorize(caller)
    now = datetime.now(UTC)
    today_start, today_end = _day_bounds(now)
    yesterday_start, yesterday_end = _day_bounds(now - timedelta(days=1))

    async with rls_uow_factory(caller.tenant_id) as tx:
        total, answered, appointments, leads = await _day_metrics(
            tx.session, today_start, today_end,
        )
        y_total, y_answered, y_appointments, y_leads = await _day_metrics(
            tx.session, yesterday_start, yesterday_end,
        )
        live = (await tx.session.execute(
            select(func.count()).select_from(Call).where(Call.status.in_(_LIVE))
        )).scalar_one()

        call_rows = (await tx.session.execute(
            select(Call.started_at, Call.status).where(
                Call.started_at >= today_start, Call.started_at < today_end,
            )
        )).all()
        appt_rows = (await tx.session.execute(
            select(Appointment.start_at).where(
                Appointment.appointment_day == today_start.astimezone(IST).date(),
                Appointment.active.is_(True),
            )
        )).all()

    answer_rate = round(100 * answered / total, 1) if total else None
    y_rate = round(100 * y_answered / y_total, 1) if y_total else None

    activity: list[dict[str, int]] = []
    for hour in range(24):
        calls_h = 0
        answered_h = 0
        for started_at, status in call_rows:
            if started_at is None or _ist_hour(started_at) != hour:
                continue
            calls_h += 1
            if status in _ANSWERED:
                answered_h += 1
        appt_h = 0
        for (started_at,) in appt_rows:
            if started_at is not None and _ist_hour(started_at) == hour:
                appt_h += 1
        if calls_h or appt_h:
            activity.append(
                {"hour": hour, "calls": calls_h, "answered": answered_h, "appointments": appt_h}
            )

    return {
        "calls_today": total,
        "answer_rate_pct": answer_rate,
        "appointments_today": appointments,
        "leads_today": leads,
        "live_calls": live,
        "deltas": {
            "calls": _pct_delta(total, y_total),
            "answer_rate": round(answer_rate - y_rate, 1) if answer_rate is not None and y_rate is not None else None,
            "appointments": _pct_delta(appointments, y_appointments),
            "leads": _pct_delta(leads, y_leads),
        },
        "activity": activity,
    }
