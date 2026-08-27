"""Owned-conversation endpoint (doc §7): server-side agent turn with the
confirmation guard enforced on the reply text. This is the de-Vapi integration
point — Vapi (or a future LiveKit/Pipecat loop) calls this to get the next
turn's text + tool calls."""
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.composition import build_agent
from receptionist.config import get_settings
from receptionist.conversation.agent import handle_turn
from receptionist.conversation.policy import build_system_policy
from receptionist.infrastructure.db.models import (
    Agent,
    Business,
    BusinessHour,
    Doctor,
    Holiday,
    Service,
    Tenant,
)

router = APIRouter(prefix="/v1/agent", tags=["agent"])


class TurnRequest(BaseModel):
    caller_turn: str
    history: list[dict[str, str]] = Field(default_factory=list)


async def _compile_policy(session: Any, tenant_id: uuid.UUID) -> str:
    now_utc = datetime.now(UTC)
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant not found")
    business = (await session.execute(select(Business).where(Business.tenant_id == tenant_id))).scalars().first()
    agent = (await session.execute(select(Agent).where(Agent.tenant_id == tenant_id))).scalars().first()
    services = (await session.execute(select(Service).where(Service.tenant_id == tenant_id))).scalars().all()
    doctors = (await session.execute(select(Doctor).where(Doctor.tenant_id == tenant_id))).scalars().all()
    hours = (await session.execute(select(BusinessHour).where(BusinessHour.tenant_id == tenant_id))).scalars().all()
    holidays = (await session.execute(select(Holiday).where(Holiday.tenant_id == tenant_id))).scalars().all()
    if business is None or agent is None:
        raise HTTPException(status_code=422, detail="business or agent not configured")
    return build_system_policy(
        tenant=tenant, business=business, agent=agent, services=services,
        doctors=doctors, hours=hours, holidays=holidays, now_utc=now_utc,
    )


@router.post("/turn")
async def agent_turn(body: TurnRequest, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    agent = build_agent(get_settings())
    if agent is None:
        raise HTTPException(status_code=503, detail="LLM not configured")

    async with rls_uow_factory(caller.tenant_id) as tx:
        policy = await _compile_policy(tx.session, caller.tenant_id)

    # Confirmation authority (invariant #2): tool status on this stateless path
    # is NOT server-derived, so we pass no tool results to the guard — any
    # confirmation claim fails closed (SAFE_FALLBACK). The authoritative path is
    # the active AgentStream turn, which executes tools server-side.
    turn = await handle_turn(
        agent, system_policy=policy, caller_turn=body.caller_turn,
        history=body.history,
    )
    return {
        "reply_text": turn.reply_text,
        "tool_calls": [{"name": t.name, "arguments": t.arguments} for t in turn.tool_calls],
        "guarded": turn.guarded,
    }
