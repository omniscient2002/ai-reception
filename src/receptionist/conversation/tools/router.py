import hashlib
import json
import time
from datetime import UTC, datetime
from datetime import time as dtime
from typing import Any

import structlog
from sqlalchemy import select, text

from receptionist import telemetry
from receptionist.application.availability_service import search_slots
from receptionist.application.booking_service import TenantContext, book
from receptionist.application.dto import ToolResult, ToolStatus
from receptionist.conversation.tools.registry import TOOLS
from receptionist.conversation.tools.schemas import ToolContext
from receptionist.infrastructure.db.models import Business, Customer, Service, ToolExecution

logger = structlog.get_logger(__name__)


async def execute_tool(*, ctx: ToolContext, tool_name: str, raw_args: dict[str, Any],
                       uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    tool = next((item for item in TOOLS if item.name == tool_name), None)
    if tool is None:
        telemetry.tool_executions_total.add(1, {"tool": tool_name or "unknown", "status": "rejected"})
        return ToolResult(status=ToolStatus.REJECTED, error_code="UNKNOWN_TOOL")
    started = time.perf_counter()
    with telemetry.tracer().start_as_current_span(
        f"tool.{tool_name}",
        attributes={"tool.name": tool_name, "tenant_id": str(ctx.tenant_id), "call_id": str(ctx.call_id)},
    ) as span:
        try:
            args = tool.args_model.model_validate(raw_args)
            idempotency_key = hashlib.sha256(
                f"{ctx.call_id}:{tool_name}:{json.dumps(args.model_dump(mode='json'), sort_keys=True)}".encode()
            ).hexdigest()[:32]
            async with uow_factory() as tx:
                existing = (await tx.session.execute(select(ToolExecution).where(
                    ToolExecution.tenant_id == ctx.tenant_id,
                    ToolExecution.idempotency_key == idempotency_key,
                ))).scalars().first()
                if existing:
                    replay = dict(existing.result or {})
                    replay["replayed"] = True
                    result = ToolResult.model_validate(replay)
                    _record_tool_metrics(tool_name, result, started, span)
                    return result
            handler = HANDLERS[tool_name]
            result = await handler(ctx, args, uow_factory, redis, settings)
            normalized = result if isinstance(result, ToolResult) else ToolResult.model_validate(result.model_dump())
            async with uow_factory() as tx:
                tx.session.add(ToolExecution(
                    tenant_id=ctx.tenant_id, call_id=ctx.call_id,
                    conversation_id=ctx.conversation_id, tool_name=tool_name,
                    args=args.model_dump(mode="json"), idempotency_key=idempotency_key,
                    status=normalized.status.value, result=normalized.model_dump(mode="json"),
                ))
            _record_tool_metrics(tool_name, normalized, started, span)
            return normalized
        except ValueError as exc:
            result = ToolResult(status=ToolStatus.VALIDATION_ERROR, error_code="INVALID_ARGUMENT", data={"error": str(exc)})
            _record_tool_metrics(tool_name, result, started, span)
            return result
        except Exception as exc:
            logger.exception("tool_execution_failed", tool_name=tool_name, error_type=type(exc).__name__)
            result = ToolResult(status=ToolStatus.UNAVAILABLE, error_code="TOOL_UNAVAILABLE", caller_message_hint="Please try again or ask for a staff member.")
            _record_tool_metrics(tool_name, result, started, span)
            return result


def _record_tool_metrics(tool_name: str, result: ToolResult, started: float, span: Any) -> None:
    latency = (time.perf_counter() - started) * 1000
    telemetry.tool_executions_total.add(1, {"tool": tool_name, "status": result.status.value})
    telemetry.tool_latency_ms.record(latency, {"tool": tool_name})
    span.set_attribute("tool.status", result.status.value)
    if result.error_code:
        span.set_attribute("tool.error_code", result.error_code)


async def handle_get_business_info(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    async with uow_factory() as tx:
        business = await tx.session.get(Business, ctx.business_id)
        if not business:
            return ToolResult(status=ToolStatus.REJECTED, error_code="BUSINESS_NOT_FOUND")
        return ToolResult(status=ToolStatus.SUCCESS, data={"name": business.name, "address": business.address, "phone_e164": business.phone_e164})


async def handle_get_business_hours(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    from receptionist.infrastructure.db.models import BusinessHour
    async with uow_factory() as tx:
        rows = (await tx.session.execute(select(BusinessHour).where(BusinessHour.tenant_id == ctx.tenant_id, BusinessHour.business_id == ctx.business_id))).scalars().all()
        return ToolResult(status=ToolStatus.SUCCESS, data={"hours": [{"weekday": r.weekday, "start": r.start_time.isoformat(), "end": r.end_time.isoformat()} for r in rows]})


async def handle_check_availability(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    async with uow_factory() as tx:
        service_id = args.service_id
        if service_id is None and args.service_name:
            service_id = (await tx.session.execute(select(Service.id).where(Service.tenant_id == ctx.tenant_id, Service.name.ilike(f"%{args.service_name}%"), Service.active.is_(True)))).scalar_one_or_none()
        if service_id is None:
            return ToolResult(status=ToolStatus.VALIDATION_ERROR, error_code="SERVICE_REQUIRED")

        doctor_id = args.doctor_id
        if doctor_id is None and getattr(args, "doctor_name", None):
            from receptionist.infrastructure.db.models import Doctor

            doctor_id = (await tx.session.execute(select(Doctor.id).where(
                Doctor.tenant_id == ctx.tenant_id,
                Doctor.full_name.ilike(f"%{args.doctor_name}%"),
                Doctor.status == "active",
            ))).scalar_one_or_none()
            if doctor_id is None:
                return ToolResult(status=ToolStatus.REJECTED, error_code="DOCTOR_NOT_FOUND",
                                  caller_message_hint="That doctor was not found. Please check the name and try again.")

        result = await search_slots(tenant_id=ctx.tenant_id, doctor_id=doctor_id, service_id=service_id, day=args.preferred_date, time_window=args.time_window, now_utc=ctx.now_utc, session=tx.session, redis_client=redis, settings=settings, caller_phone=ctx.caller_phone_e164)
        return ToolResult(status=ToolStatus.SUCCESS, data=result.model_dump())


async def handle_get_service_price(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    async with uow_factory() as tx:
        stmt = select(Service).where(Service.tenant_id == ctx.tenant_id, Service.active.is_(True))
        if args.service_id:
            stmt = stmt.where(Service.id == args.service_id)
        elif args.service_name:
            stmt = stmt.where(Service.name.ilike(args.service_name))
        service = (await tx.session.execute(stmt)).scalars().first()
        if not service:
            return ToolResult(status=ToolStatus.REJECTED, error_code="SERVICE_NOT_FOUND")
        return ToolResult(status=ToolStatus.SUCCESS, data={"service_id": str(service.id), "name": service.name, "price_paise": service.price_paise, "duration_min": service.duration_min})


async def handle_book_appointment(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    result = await book(ctx=TenantContext(ctx.tenant_id, ctx.business_id, ctx.caller_phone_e164), args=args, call_id=ctx.call_id, conversation_id=ctx.conversation_id, uow_factory=uow_factory, redis=redis, settings=settings)
    return ToolResult(status=result.status, error_code=result.error_code, data={"confirmation_code": result.confirmation_code} if result.confirmation_code else None, alternatives={"offers": [offer.model_dump() for offer in result.alternatives]} if result.alternatives is not None else None, caller_message_hint=result.error_message)


async def handle_cancel_appointment(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    from receptionist.domain.booking import assert_cancellable
    from receptionist.infrastructure.db.models import Appointment, AppointmentEvent, OutboxEvent
    async with uow_factory() as tx:
        appointment = None
        if args.appointment_id:
            appointment = (await tx.session.execute(select(Appointment).where(Appointment.tenant_id == ctx.tenant_id, Appointment.id == args.appointment_id, Appointment.active.is_(True)))).scalars().first()
        if not appointment and args.appointment_date and ctx.caller_phone_e164:
            day_start = datetime.combine(args.appointment_date, dtime.min, tzinfo=UTC)
            day_end = datetime.combine(args.appointment_date, dtime.max, tzinfo=UTC)
            stmt = (
                select(Appointment)
                .join(Customer, Customer.id == Appointment.customer_id)
                .where(
                    Appointment.tenant_id == ctx.tenant_id, Customer.phone_e164 == ctx.caller_phone_e164,
                    Appointment.active.is_(True), Appointment.start_at >= day_start, Appointment.start_at <= day_end,
                )
                .order_by(Appointment.start_at)
            )
            appointment = (await tx.session.execute(stmt)).scalars().first()
        if not appointment:
            return ToolResult(status=ToolStatus.REJECTED, error_code="APPOINTMENT_NOT_FOUND")
        try:
            from datetime import timedelta
            assert_cancellable(now=ctx.now_utc, start=appointment.start_at, window=timedelta(minutes=settings.cancellation_window_minutes))
        except Exception as exc:
            return ToolResult(status=ToolStatus.REJECTED, error_code="CANCELLATION_WINDOW_EXPIRED", caller_message_hint=str(exc))
        appointment.status = "CANCELLED"
        tx.session.add(AppointmentEvent(tenant_id=ctx.tenant_id, appointment_id=appointment.id, type="cancelled", actor="ai_agent", payload={"reason": args.reason}))
        cancel_payload: dict[str, Any] = {"appointment_id": str(appointment.id)}
        trace_id = telemetry.current_trace_id()
        if trace_id:
            cancel_payload["trace_id"] = trace_id
        tx.session.add(OutboxEvent(tenant_id=ctx.tenant_id, type="AppointmentCancelled@v1", dedupe_key=f"appointment:{appointment.id}:cancelled", payload=cancel_payload))
        return ToolResult(status=ToolStatus.SUCCESS, data={"appointment_id": str(appointment.id)})


async def handle_reschedule_appointment(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    from sqlalchemy.dialects.postgresql.ranges import Range
    from sqlalchemy.exc import IntegrityError

    from receptionist.domain.booking import assert_bookable
    from receptionist.domain.errors import DomainError
    from receptionist.domain.intervals import Interval, to_utc
    from receptionist.domain.scheduling import BookingPolicy
    from receptionist.infrastructure.db.models import Appointment, AppointmentEvent, BusinessHour, Holiday, OutboxEvent, Tenant
    async with uow_factory() as tx:
        appointment = (await tx.session.execute(select(Appointment).where(
            Appointment.tenant_id == ctx.tenant_id, Appointment.id == args.appointment_id,
            Appointment.active.is_(True),
        ))).scalars().first()
        if appointment is None:
            return ToolResult(status=ToolStatus.REJECTED, error_code="APPOINTMENT_NOT_FOUND")
        key = f"hold:{ctx.tenant_id}:{appointment.doctor_id}:{args.new_start_at.astimezone(UTC).isoformat()}"
        held = await redis.get(key)
        if held != args.slot_hold_token:
            return ToolResult(status=ToolStatus.REJECTED, error_code="INVALID_SLOT_HOLD")
        service = await tx.session.get(Service, appointment.service_id)
        if service is None:
            return ToolResult(status=ToolStatus.REJECTED, error_code="SERVICE_NOT_FOUND")
        new_start = args.new_start_at.astimezone(UTC)
        new_end = new_start + timedelta(minutes=service.duration_min)

        # Re-apply domain validity rules to the new time (min-notice, max-advance,
        # holiday, inside-working-hours). Booking pre-generates valid slots, but a
        # reschedule targets a held time that may violate policy; re-check here (§6.7).
        try:
            tenant = await tx.session.get(Tenant, ctx.tenant_id)
            tz = ZoneInfo(tenant.timezone if tenant else settings.ist_tz)
            local_day = new_start.astimezone(tz).date()
            hours = (await tx.session.execute(select(BusinessHour).where(
                BusinessHour.tenant_id == ctx.tenant_id,
                (BusinessHour.doctor_id == appointment.doctor_id) | (BusinessHour.doctor_id.is_(None)),
                BusinessHour.weekday == local_day.weekday(),
                BusinessHour.kind == "work",
            ))).scalars().all()
            holidays = (await tx.session.execute(select(Holiday).where(
                Holiday.tenant_id == ctx.tenant_id, Holiday.date == local_day,
                (Holiday.doctor_id == appointment.doctor_id) | (Holiday.doctor_id.is_(None)),
            ))).scalars().all()
            windows = [Interval(to_utc(local_day, h.start_time, tz), to_utc(local_day, h.end_time, tz)) for h in hours]
            blocks = [Interval(to_utc(local_day, dtime.min, tz), to_utc(local_day + timedelta(days=1), dtime.min, tz)) for _ in holidays]
            assert_bookable(
                policy=BookingPolicy(
                    min_notice=timedelta(minutes=settings.booking_min_notice_minutes),
                    max_advance=timedelta(days=settings.booking_max_advance_days),
                    granularity=timedelta(minutes=settings.slot_granularity_minutes),
                ),
                now=ctx.now_utc, start=new_start, duration=timedelta(minutes=service.duration_min),
                work_windows=windows, blocks=blocks,
            )
        except DomainError as exc:
            return ToolResult(status=ToolStatus.REJECTED, error_code=exc.code, caller_message_hint=str(exc))
        await tx.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
            {"k": f"booking:{ctx.tenant_id}:{appointment.doctor_id}:{new_start.isoformat()}"},
        )
        appointment.slot = Range(new_start, new_end + timedelta(minutes=service.buffer_after_min), bounds="[)")
        appointment.start_at = new_start
        appointment.end_at = new_end
        appointment.status = "CONFIRMED"
        try:
            async with tx.session.begin_nested():
                await tx.session.flush()
        except IntegrityError:
            await tx.session.rollback()
            return ToolResult(status=ToolStatus.CONFLICT, error_code="SLOT_CONFLICT")
        tx.session.add(AppointmentEvent(tenant_id=ctx.tenant_id, appointment_id=appointment.id, type="rescheduled", actor="ai_agent", payload={}))
        reschedule_payload: dict[str, Any] = {"appointment_id": str(appointment.id)}
        trace_id = telemetry.current_trace_id()
        if trace_id:
            reschedule_payload["trace_id"] = trace_id
        tx.session.add(OutboxEvent(tenant_id=ctx.tenant_id, type="AppointmentRescheduled@v1", dedupe_key=f"appointment:{appointment.id}:rescheduled:{new_start.isoformat()}", payload=reschedule_payload))
        # Release the consumed slot hold (book() does the same on success).
        await redis.delete(key)
        return ToolResult(status=ToolStatus.SUCCESS, data={"appointment_id": str(appointment.id), "start_at": new_start.isoformat()})


async def handle_send_confirmation(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    from receptionist.infrastructure.db.models import Appointment, OutboxEvent
    async with uow_factory() as tx:
        appointment = (await tx.session.execute(select(Appointment).where(
            Appointment.tenant_id == ctx.tenant_id, Appointment.id == args.appointment_id,
            Appointment.active.is_(True),
        ))).scalars().first()
        if appointment is None:
            return ToolResult(status=ToolStatus.REJECTED, error_code="APPOINTMENT_NOT_FOUND")
        dedupe = f"appointment:{appointment.id}:confirmation:{args.channel}"
        confirmation_payload: dict[str, Any] = {"appointment_id": str(appointment.id), "channel": args.channel}
        trace_id = telemetry.current_trace_id()
        if trace_id:
            confirmation_payload["trace_id"] = trace_id
        tx.session.add(OutboxEvent(tenant_id=ctx.tenant_id, type="AppointmentConfirmationRequested@v1", dedupe_key=dedupe, payload=confirmation_payload))
        return ToolResult(status=ToolStatus.SUCCESS, data={"queued": True, "appointment_id": str(appointment.id)})


async def handle_transfer_to_human(ctx: ToolContext, args: Any, uow_factory: Any, redis: Any, settings: Any) -> ToolResult:
    return ToolResult(status=ToolStatus.SUCCESS, caller_message_hint="I will connect you with the clinic team.", data={"mode": "callback", "reason": args.reason_code})


HANDLERS = {
    "get_business_info": handle_get_business_info,
    "get_business_hours": handle_get_business_hours,
    "check_availability": handle_check_availability,
    "get_service_price": handle_get_service_price,
    "book_appointment": handle_book_appointment,
    "cancel_appointment": handle_cancel_appointment,
    "reschedule_appointment": handle_reschedule_appointment,
    "send_confirmation": handle_send_confirmation,
    "transfer_to_human": handle_transfer_to_human,
}
