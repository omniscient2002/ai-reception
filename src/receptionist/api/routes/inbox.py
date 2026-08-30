import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.domain.rbac import CALL_READ, CUSTOMER_READ, UserContext, require
from receptionist.infrastructure.db.models import (
    Call,
    Conversation,
    Customer,
    Message,
)

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def _authorize(caller: CallerContext) -> UserContext:
    ctx = UserContext(caller.tenant_id, caller.user_id, caller.role)
    for perm in (CALL_READ, CUSTOMER_READ):
        require(ctx, perm)
    return ctx


@router.get("/conversations")
async def list_conversations(
    caller: CallerContext = Depends(authenticate_request),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, object]:
    _authorize(caller)
    name_sq = (
        select(Customer.full_name)
        .where(Customer.id == Conversation.customer_id)
        .scalar_subquery()
    )
    phone_sq = (
        select(Customer.phone_e164)
        .where(Customer.id == Conversation.customer_id)
        .scalar_subquery()
    )
    async with rls_uow_factory(caller.tenant_id) as tx:
        rows = (await tx.session.execute(
            select(Conversation, name_sq, phone_sq)
            .order_by(Conversation.started_at.desc().nulls_last())
            .limit(limit)
        )).all()
        return {"items": [
            {
                "id": str(c.id),
                "customer_name": name,
                "customer_phone": phone,
                "channel": c.channel,
                "state": c.state,
                "started_at": c.started_at.isoformat() if c.started_at else None,
                "ended_at": c.ended_at.isoformat() if c.ended_at else None,
                "status": "resolved" if c.ended_at else "open",
            }
            for c, name, phone in rows
        ]}


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID,
    caller: CallerContext = Depends(authenticate_request),
) -> dict[str, object]:
    _authorize(caller)
    name_sq = (
        select(Customer.full_name)
        .where(Customer.id == Conversation.customer_id)
        .scalar_subquery()
    )
    phone_sq = (
        select(Customer.phone_e164)
        .where(Customer.id == Conversation.customer_id)
        .scalar_subquery()
    )
    async with rls_uow_factory(caller.tenant_id) as tx:
        row = (await tx.session.execute(
            select(Conversation, name_sq, phone_sq).where(Conversation.id == conversation_id)
        )).first()
        if not row:
            raise HTTPException(status_code=404, detail="conversation not found")
        conv, name, phone = row

        messages = (await tx.session.execute(
            select(Message).where(Message.customer_id == conv.customer_id).order_by(Message.created_at)
        )).scalars().all() if conv.customer_id else []
        call = (await tx.session.execute(
            select(Call).where(Call.conversation_id == conv.id).order_by(Call.started_at.desc()).limit(1)
        )).scalars().first()

    return {
        "id": str(conv.id),
        "customer_name": name,
        "customer_phone": phone,
        "channel": conv.channel,
        "state": conv.state,
        "started_at": conv.started_at.isoformat() if conv.started_at else None,
        "ended_at": conv.ended_at.isoformat() if conv.ended_at else None,
        "status": "resolved" if conv.ended_at else "open",
        "transcript": call.transcript_text if call else None,
        "messages": [
            {
                "id": str(m.id),
                "direction": m.direction,
                "body": m.body,
                "channel": m.channel,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in messages
        ],
    }
