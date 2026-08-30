from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.domain.rbac import CALL_READ, UserContext, require
from receptionist.infrastructure.db.models import Call, Customer

router = APIRouter(prefix="/v1/admin", tags=["admin"])

_LIVE = frozenset({"RINGING", "ACTIVE", "TRANSFERRING", "ENDING"})


def _authorize(caller: CallerContext) -> UserContext:
    ctx = UserContext(caller.tenant_id, caller.user_id, caller.role)
    require(ctx, CALL_READ)
    return ctx


@router.get("/live")
async def get_live_calls(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    """Read model for the Live monitoring screen: calls that have not ended."""
    _authorize(caller)
    caller_name = (
        select(Customer.full_name)
        .where(Customer.phone_e164 == Call.caller_phone_e164)
        .limit(1)
        .scalar_subquery()
    )
    now = datetime.now(UTC)
    async with rls_uow_factory(caller.tenant_id) as tx:
        rows = (await tx.session.execute(
            select(Call, caller_name)
            .where(Call.status.in_(_LIVE))
            .order_by(Call.started_at.desc().nulls_last())
        )).all()

    items: list[dict[str, object]] = []
    for call, name in rows:
        elapsed = (
            int((now - call.started_at).total_seconds())
            if call.started_at is not None
            else 0
        )
        items.append({
            "id": str(call.id),
            "caller_name": name,
            "caller_phone_e164": call.caller_phone_e164,
            "status": call.status,
            "started_at": call.started_at.isoformat() if call.started_at else None,
            "elapsed_seconds": max(0, elapsed),
        })
    return {"items": items}
