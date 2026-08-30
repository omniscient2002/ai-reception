import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from receptionist import telemetry
from receptionist.api.auth import CallerContext, authenticate_request
from receptionist.api.deps import rls_uow_factory
from receptionist.application import dsr_service
from receptionist.domain.rbac import (
    APPOINTMENT_READ,
    APPOINTMENT_WRITE,
    CALL_READ,
    CUSTOMER_READ,
    DSR_WRITE,
    TOOL_READ,
    USAGE_READ,
    UserContext,
    require,
)
from receptionist.infrastructure.db.models import (
    Appointment,
    AppointmentEvent,
    Call,
    Customer,
    Doctor,
    DsrRequest,
    Message,
    OutboxEvent,
    Service,
    ToolExecution,
    UsageRecord,
)

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def _authorize(caller: CallerContext, permission: str) -> UserContext:
    ctx = UserContext(caller.tenant_id, caller.user_id, caller.role)
    require(ctx, permission)
    return ctx


def _call_dict(call: Call, caller_name: str | None) -> dict[str, object]:
    return {
        "id": str(call.id),
        "provider_call_id": call.provider_call_id,
        "status": call.status,
        "direction": call.direction,
        "caller_phone_e164": call.caller_phone_e164,
        "caller_name": caller_name,
        "started_at": call.started_at.isoformat() if call.started_at else None,
        "ended_at": call.ended_at.isoformat() if call.ended_at else None,
        "duration_seconds": call.duration_seconds,
        "outcome": call.outcome,
        "summary": call.summary,
    }


@router.get("/appointments")
async def list_appointments(
    caller: CallerContext = Depends(authenticate_request),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, object]:
    ctx = _authorize(caller, APPOINTMENT_READ)
    async with rls_uow_factory(ctx.tenant_id) as tx:
        rows = (await tx.session.execute(
            select(
                Appointment,
                Customer.full_name.label("customer_name"),
                Service.name.label("service_name"),
                Doctor.full_name.label("doctor_name"),
            )
            .join(Customer, Customer.id == Appointment.customer_id)
            .join(Service, Service.id == Appointment.service_id)
            .join(Doctor, Doctor.id == Appointment.doctor_id)
            .order_by(Appointment.start_at.desc())
            .limit(limit)
        )).all()
        return {"items": [
            {
                "id": str(a.id),
                "status": a.status,
                "start_at": a.start_at.isoformat() if a.start_at else None,
                "end_at": a.end_at.isoformat() if a.end_at else None,
                "confirmation_code": a.confirmation_code,
                "customer_name": customer_name,
                "service_name": service_name,
                "doctor_name": doctor_name,
                "booked_by": "ai" if a.source == "ai_call" else "manual",
                "confirmation_status": "sent" if a.confirmation_code else "pending",
            }
            for a, customer_name, service_name, doctor_name in rows
        ]}


@router.get("/appointments/{appointment_id}")
async def get_appointment(appointment_id: uuid.UUID, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    ctx = _authorize(caller, APPOINTMENT_READ)
    async with rls_uow_factory(ctx.tenant_id) as tx:
        appointment = (await tx.session.execute(select(Appointment).where(Appointment.id == appointment_id))).scalars().first()
        if not appointment:
            raise HTTPException(status_code=404, detail="appointment not found")
        return {"id": str(appointment.id), "status": appointment.status, "start_at": appointment.start_at, "end_at": appointment.end_at, "confirmation_code": appointment.confirmation_code}


@router.post("/appointments/{appointment_id}/cancel")
async def cancel_appointment(appointment_id: uuid.UUID, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    ctx = _authorize(caller, APPOINTMENT_WRITE)
    async with rls_uow_factory(ctx.tenant_id) as tx:
        appointment = (await tx.session.execute(select(Appointment).where(Appointment.id == appointment_id, Appointment.active.is_(True)))).scalars().first()
        if not appointment:
            raise HTTPException(status_code=404, detail="appointment not found")
        appointment.status = "CANCELLED"
        tx.session.add(AppointmentEvent(
            tenant_id=ctx.tenant_id, appointment_id=appointment.id, type="cancelled",
            actor=caller.actor, payload={},
        ))
        cancel_payload: dict[str, object] = {"appointment_id": str(appointment.id)}
        trace_id = telemetry.current_trace_id()
        if trace_id:
            cancel_payload["trace_id"] = trace_id
        tx.session.add(OutboxEvent(
            tenant_id=ctx.tenant_id, type="AppointmentCancelled@v1",
            dedupe_key=f"appointment:{appointment.id}:cancelled", payload=cancel_payload,
        ))
        await tx.session.commit()
        return {"id": str(appointment.id), "status": appointment.status}


@router.get("/calls")
async def list_calls(caller: CallerContext = Depends(authenticate_request), limit: int = Query(default=100, ge=1, le=500)) -> dict[str, object]:
    ctx = _authorize(caller, CALL_READ)
    caller_name = (
        select(Customer.full_name)
        .where(Customer.phone_e164 == Call.caller_phone_e164)
        .limit(1)
        .scalar_subquery()
    )
    async with rls_uow_factory(ctx.tenant_id) as tx:
        rows = (await tx.session.execute(
            select(Call, caller_name).order_by(Call.started_at.desc().nulls_last()).limit(limit)
        )).all()
        return {"items": [_call_dict(c, name) for c, name in rows]}


@router.get("/calls/{call_id}")
async def get_call(call_id: uuid.UUID, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    ctx = _authorize(caller, CALL_READ)
    caller_name = (
        select(Customer.full_name)
        .where(Customer.phone_e164 == Call.caller_phone_e164)
        .limit(1)
        .scalar_subquery()
    )
    async with rls_uow_factory(ctx.tenant_id) as tx:
        row = (await tx.session.execute(
            select(Call, caller_name).where(Call.id == call_id)
        )).first()
        if not row:
            raise HTTPException(status_code=404, detail="call not found")
        call, name = row
        return {**_call_dict(call, name), "transcript": call.transcript_text}


@router.get("/customers")
async def search_customers(caller: CallerContext = Depends(authenticate_request), phone: str = "") -> dict[str, object]:
    ctx = _authorize(caller, CUSTOMER_READ)
    calls_count = (
        select(func.count())
        .select_from(Call)
        .where(Call.caller_phone_e164 == Customer.phone_e164)
        .scalar_subquery()
    )
    appts_count = (
        select(func.count())
        .select_from(Appointment)
        .where(Appointment.customer_id == Customer.id)
        .scalar_subquery()
    )
    async with rls_uow_factory(ctx.tenant_id) as tx:
        stmt = select(Customer, calls_count.label("calls_count"), appts_count.label("appointments_count"))
        if phone:
            stmt = stmt.where(Customer.phone_e164 == phone)
        rows = (await tx.session.execute(stmt.limit(100))).all()
        return {"items": [
            {
                "id": str(c.id),
                "name": c.full_name,
                "phone_e164": c.phone_e164,
                "created_at": c.created_at.isoformat() if c.created_at else None,
                "notes": c.notes,
                "calls_count": calls,
                "appointments_count": appts,
            }
            for c, calls, appts in rows
        ]}


@router.get("/usage/summary")
async def usage_summary(caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    ctx = _authorize(caller, USAGE_READ)
    async with rls_uow_factory(ctx.tenant_id) as tx:
        total = (await tx.session.execute(select(func.coalesce(func.sum(UsageRecord.quantity), 0)))).scalar_one()
        messages = (await tx.session.execute(select(func.count()).select_from(Message))).scalar_one()
        return {"minutes": total, "messages": messages}


@router.get("/tool-executions")
async def audit_tools(caller: CallerContext = Depends(authenticate_request), limit: int = Query(default=100, ge=1, le=500)) -> dict[str, object]:
    ctx = _authorize(caller, TOOL_READ)
    async with rls_uow_factory(ctx.tenant_id) as tx:
        rows = (await tx.session.execute(select(ToolExecution).order_by(ToolExecution.created_at.desc()).limit(limit))).scalars().all()
        return {"items": [{"id": str(t.id), "tool_name": t.tool_name, "status": t.status, "result": t.result} for t in rows]}


class DsrSubmit(BaseModel):
    kind: Literal["erasure", "export"]
    subject_type: Literal["customer", "tenant"]
    subject_id: uuid.UUID


@router.post("/dsr")
async def submit_dsr(body: DsrSubmit, caller: CallerContext = Depends(authenticate_request)) -> dict[str, object]:
    ctx = _authorize(caller, DSR_WRITE)
    async with rls_uow_factory(ctx.tenant_id) as tx:
        request = await dsr_service.create_dsr_request(
            tx.session, tenant_id=ctx.tenant_id, kind=body.kind,
            subject_type=body.subject_type, subject_id=body.subject_id,
            requested_by=caller.actor,
        )
        tx.session.add(OutboxEvent(
            tenant_id=ctx.tenant_id, type="DsrRequested@v1",
            dedupe_key=f"dsr:{request.id}",
            payload={"dsr_request_id": str(request.id)},
        ))
        await tx.session.commit()
        return {"id": str(request.id), "status": request.status}


@router.get("/dsr")
async def list_dsr(caller: CallerContext = Depends(authenticate_request), limit: int = Query(default=100, ge=1, le=500)) -> dict[str, object]:
    ctx = _authorize(caller, DSR_WRITE)
    async with rls_uow_factory(ctx.tenant_id) as tx:
        rows = (await tx.session.execute(select(DsrRequest).where(
            DsrRequest.tenant_id == ctx.tenant_id,
        ).order_by(DsrRequest.created_at.desc()).limit(limit))).scalars().all()
        return {"items": [{"id": str(r.id), "kind": r.kind, "subject_type": r.subject_type,
                           "status": r.status, "receipt": r.receipt, "error": r.error} for r in rows]}
