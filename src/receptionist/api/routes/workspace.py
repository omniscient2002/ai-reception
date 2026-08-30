from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.domain.rbac import (
    CALENDAR_READ,
    CALL_READ,
    INTEGRATION_WRITE,
    MEMBER_MANAGE,
    USAGE_READ,
    UserContext,
    permissions_for,
    require,
)
from receptionist.infrastructure.db.models import (
    Agent,
    Business,
    BusinessHour,
    CalendarConnection,
    Invoice,
    Membership,
    PhoneNumber,
    Service,
    Subscription,
    Tenant,
    UsageRecord,
    User,
)

router = APIRouter(prefix="/v1/admin", tags=["admin"])

_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _authorize(caller: CallerContext, permission: str) -> UserContext:
    ctx = UserContext(caller.tenant_id, caller.user_id, caller.role)
    require(ctx, permission)
    return ctx


@router.get("/me")
async def get_me(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    return {
        "role": caller.role,
        "permissions": sorted(permissions_for(caller.role)),
        "user_id": str(caller.user_id) if caller.user_id else None,
    }


@router.get("/team")
async def list_team(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, MEMBER_MANAGE)
    async with rls_uow_factory(caller.tenant_id) as tx:
        rows = (await tx.session.execute(
            select(Membership, User.full_name, User.email)
            .join(User, User.id == Membership.user_id)
            .order_by(Membership.created_at)
        )).all()
        return {"items": [
            {
                "id": str(m.id),
                "user_id": str(m.user_id),
                "name": name or "—",
                "email": email,
                "role": m.role,
                "status": m.status,
            }
            for m, name, email in rows
        ]}


@router.get("/phone-numbers")
async def list_phone_numbers(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, INTEGRATION_WRITE)
    async with rls_uow_factory(caller.tenant_id) as tx:
        rows = (await tx.session.execute(
            select(PhoneNumber, Business.name).outerjoin(Business, Business.id == PhoneNumber.business_id)
        )).all()
        return {"items": [
            {
                "id": str(p.id),
                "number": p.number_e164,
                "provider": p.provider,
                "status": p.status,
                "business": business_name,
            }
            for p, business_name in rows
        ]}


@router.get("/billing")
async def get_billing(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, USAGE_READ)
    async with rls_uow_factory(caller.tenant_id) as tx:
        subscription = (await tx.session.execute(
            select(Subscription).order_by(Subscription.created_at.desc()).limit(1)
        )).scalars().first()
        invoices = (await tx.session.execute(
            select(Invoice).order_by(Invoice.issued_at.desc().nulls_last()).limit(12)
        )).scalars().all()
        minutes = (await tx.session.execute(
            select(func.coalesce(func.sum(UsageRecord.quantity), 0.0))
            .where(UsageRecord.kind == "call_minute")
        )).scalar_one()
    return {
        "plan": subscription.plan_id if subscription else "starter",
        "status": subscription.status if subscription else "trial",
        "minutes_used": round(float(minutes), 1),
        "invoices": [
            {
                "id": str(inv.id),
                "amount_paise": inv.amount_paise,
                "status": inv.status,
                "issued_at": inv.issued_at.isoformat() if inv.issued_at else None,
            }
            for inv in invoices
        ],
    }


@router.get("/settings")
async def get_settings(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    async with rls_uow_factory(caller.tenant_id) as tx:
        tenant = (await tx.session.execute(select(Tenant).where(Tenant.id == caller.tenant_id))).scalars().first()
        business = (await tx.session.execute(select(Business))).scalars().first()
    return {
        "business_name": business.name if business else None,
        "tenant_name": tenant.name if tenant else None,
        "timezone": (business.timezone if business else None) or (tenant.timezone if tenant else "Asia/Kolkata"),
        "phone": business.phone_e164 if business else None,
        "currency": "INR",
    }


@router.get("/integrations")
async def list_integrations(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, CALENDAR_READ)
    async with rls_uow_factory(caller.tenant_id) as tx:
        rows = (await tx.session.execute(select(CalendarConnection))).scalars().all()
        return {"items": [
            {
                "id": str(c.id),
                "provider": c.provider,
                "status": c.status,
                "calendar_id": c.calendar_id,
                "conflict_mode": c.conflict_mode,
            }
            for c in rows
        ]}


@router.get("/receptionist")
async def get_receptionist(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    _authorize(caller, CALL_READ)
    async with rls_uow_factory(caller.tenant_id) as tx:
        agent = (await tx.session.execute(select(Agent))).scalars().first()
        hours = (await tx.session.execute(select(BusinessHour).order_by(BusinessHour.weekday))).scalars().all()
        services = (await tx.session.execute(
            select(Service).where(Service.active.is_(True)).order_by(Service.name)
        )).scalars().all()

    hours_by_day: dict[int, list[dict[str, str]]] = {}
    for h in hours:
        hours_by_day.setdefault(h.weekday, []).append({
            "start": h.start_time.strftime("%H:%M"),
            "end": h.end_time.strftime("%H:%M"),
        })
    business_hours = [
        {"day": _WEEKDAYS[d], "open": d in hours_by_day, "ranges": hours_by_day.get(d, [])}
        for d in range(7)
    ]

    return {
        "name": agent.name if agent else "Asha",
        "persona": agent.persona if agent else None,
        "languages": agent.languages if agent else [],
        "handoff_number": agent.handoff_number_e164 if agent else None,
        "status": agent.status if agent else "active",
        "business_hours": business_hours,
        "services": [
            {"name": s.name, "duration_min": s.duration_min, "price_paise": s.price_paise}
            for s in services
        ],
    }
