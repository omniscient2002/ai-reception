import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.domain.rbac import CALL_READ, UserContext, require
from receptionist.infrastructure.db.models import Call, Customer

router = APIRouter(prefix="/v1/admin", tags=["admin"])

_LIVE = frozenset({"RINGING", "ACTIVE", "TRANSFERRING", "ENDING"})
_PUSH_INTERVAL_SECONDS = 2.0


def _authorize(caller: CallerContext) -> UserContext:
    ctx = UserContext(caller.tenant_id, caller.user_id, caller.role)
    require(ctx, CALL_READ)
    return ctx


async def _live_items(tx: Any) -> list[dict[str, object]]:
    caller_name = (
        select(Customer.full_name)
        .where(Customer.phone_e164 == Call.caller_phone_e164)
        .limit(1)
        .scalar_subquery()
    )
    now = datetime.now(UTC)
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
    return items


@router.get("/live")
async def get_live_calls(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    """Read model for the Live monitoring screen: calls that have not ended."""
    _authorize(caller)
    async with rls_uow_factory(caller.tenant_id) as tx:
        items = await _live_items(tx)
    return {"items": items}


async def _stream_events(tenant_id: uuid.UUID) -> AsyncGenerator[str, None]:
    while True:
        try:
            async with rls_uow_factory(tenant_id) as tx:
                items = await _live_items(tx)
            payload = {"type": "snapshot", "items": items}
            yield f"data: {json.dumps(payload)}\n\n"
        except asyncio.CancelledError:
            raise
        except GeneratorExit:
            raise
        except Exception:
            yield 'event: error\ndata: {"type":"error"}\n\n'
        await asyncio.sleep(_PUSH_INTERVAL_SECONDS)


@router.get("/live/stream")
async def live_stream(caller: CallerContext = Depends(authenticate_request)) -> StreamingResponse:
    """Server-sent stream of live-call snapshots, tenant-scoped and authenticated.

    Emits a `snapshot` event every interval with the current live-call list. The
    browser subscribes via the BFF proxy (which attaches the auth header). The
    client may also call GET /live to reconcile after a reconnect."""
    _authorize(caller)
    return StreamingResponse(
        _stream_events(caller.tenant_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
