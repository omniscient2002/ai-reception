import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.dialects.postgresql.ranges import Range
from sqlalchemy.exc import IntegrityError

from receptionist import telemetry
from receptionist.application.availability_service import search_slots
from receptionist.application.dto import BookingResult, ToolStatus
from receptionist.domain.booking import make_confirmation_code
from receptionist.infrastructure.db.models import (
    Appointment,
    AppointmentEvent,
    OutboxEvent,
    Service,
    Tenant,
)
from receptionist.infrastructure.db.repositories import SqlCustomerRepository
from receptionist.logging import get_logger


class TenantContext:
    def __init__(self, tenant_id: uuid.UUID, business_id: uuid.UUID, caller_phone: str | None = None):
        self.tenant_id = tenant_id
        self.business_id = business_id
        self.caller_phone = caller_phone


class BookAppointmentArgs:
    def __init__(self, service_id: uuid.UUID, doctor_id: uuid.UUID, start_at: datetime,
                 slot_hold_token: str, customer_name: str, customer_phone_e164: str | None = None,
                 notes: str | None = None) -> None:
        if start_at.tzinfo is None or start_at.utcoffset() is None:
            raise ValueError("start_at must include a timezone; copy start_utc exactly from the selected offer")
        self.service_id = service_id
        self.doctor_id = doctor_id
        self.start_at = start_at
        self.slot_hold_token = slot_hold_token
        self.customer_name = customer_name
        self.customer_phone_e164 = customer_phone_e164
        self.notes = notes


async def book(*, ctx: TenantContext, args: BookAppointmentArgs, call_id: uuid.UUID,
               conversation_id: uuid.UUID, uow_factory: Any, redis: Any, settings: Any) -> BookingResult:
    with telemetry.tracer().start_as_current_span(
        "booking.book",
        attributes={"tenant_id": str(ctx.tenant_id), "doctor_id": str(args.doctor_id)},
    ):
        result = await _book(ctx=ctx, args=args, call_id=call_id, conversation_id=conversation_id,
                             uow_factory=uow_factory, redis=redis, settings=settings)
        telemetry.booking_total.add(1, {"status": result.status.value})
        log = get_logger()
        log_context = {
            "tenant_id": str(ctx.tenant_id),
            "doctor_id": str(args.doctor_id),
            "service_id": str(args.service_id),
        }
        if result.status is ToolStatus.SUCCESS:
            log.info("booking_created", **log_context, result="success")
        elif result.status is ToolStatus.CONFLICT:
            log.warning("booking_conflict", **log_context, result="conflict")
        elif result.status not in (ToolStatus.REJECTED, ToolStatus.VALIDATION_ERROR):
            log.error("booking_failed", **log_context, result=result.status.value,
                      error_code=result.error_code or "unknown")
        return result


async def _book(*, ctx: TenantContext, args: BookAppointmentArgs, call_id: uuid.UUID,
                conversation_id: uuid.UUID, uow_factory: Any, redis: Any, settings: Any) -> BookingResult:
    start_at = args.start_at.astimezone(UTC)
    key = f"hold:{ctx.tenant_id}:{args.doctor_id}:{start_at.isoformat()}"
    held_token = await redis.get(key)
    if held_token != args.slot_hold_token:
        return BookingResult(status=ToolStatus.REJECTED, error_code="SLOT_HOLD_EXPIRED",
                             error_message="That slot has expired. Call check_availability again for the same date and offer the fresh slots.")
    phone = args.customer_phone_e164 or ctx.caller_phone
    if not phone:
        return BookingResult(status=ToolStatus.REJECTED, error_code="PHONE_REQUIRED",
                             error_message="A caller phone number is required.")

    async with uow_factory() as tx:
        await tx.set_tenant(ctx.tenant_id)
        tenant = await tx.session.get(Tenant, ctx.tenant_id)
        tz = ZoneInfo(tenant.timezone if tenant else settings.ist_tz)
        # Serialize concurrent bookings for the same doctor+slot. Without this,
        # parallel inserts of overlapping ranges deadlock on the exclusion
        # constraint (each waits on the other's uncommitted row). With it,
        # contenders queue; the loser sees the committed row and gets a clean
        # conflict instead of a deadlock.
        await tx.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
            {"k": f"booking:{ctx.tenant_id}:{args.doctor_id}:{start_at.isoformat()}"},
        )
        service = await tx.session.get(Service, args.service_id)
        if service is None or service.tenant_id != ctx.tenant_id or not service.active:
            return BookingResult(status=ToolStatus.REJECTED, error_code="SERVICE_UNAVAILABLE",
                                 error_message="That service is unavailable. Copy the service_id from the SlotOffer the caller chose; do not invent it.")
        customer = await SqlCustomerRepository(tx.session).get_or_create(
            ctx.tenant_id, phone, args.customer_name
        )
        end_at = start_at + timedelta(minutes=service.duration_min)
        slot_end = end_at + timedelta(minutes=service.buffer_after_min)
        appointment = Appointment(
            tenant_id=ctx.tenant_id, business_id=ctx.business_id,
            customer_id=customer.id, doctor_id=args.doctor_id, service_id=args.service_id,
            slot=Range(start_at, slot_end, bounds="[)"), start_at=start_at, end_at=end_at,
            appointment_day=start_at.astimezone(tz).date(),
            confirmation_code=make_confirmation_code(), booked_via_call_id=call_id,
            notes=args.notes,
        )
        tx.session.add(appointment)
        try:
            async with tx.session.begin_nested():
                await tx.session.flush()
        except IntegrityError as exc:
            message = str(exc.orig).lower()
            await tx.session.rollback()
            if "appointments_one_per_day" in message:
                return BookingResult(
                    status=ToolStatus.REJECTED, error_code="ONE_APPOINTMENT_PER_DAY",
                    error_message="This caller already has an appointment with that doctor on the same day. Tell them, and offer the next available day or to reschedule the existing appointment.",
                )
            if "no_double_booking" in message or "exclusion" in message:
                local_day = start_at.astimezone(tz).date()
                try:
                    alternatives = await search_slots(
                        tenant_id=ctx.tenant_id, doctor_id=args.doctor_id,
                        service_id=args.service_id, day=local_day, time_window="any",
                        now_utc=datetime.now(UTC), session=tx.session,
                        redis_client=redis, settings=settings, caller_phone=phone,
                    )
                    offers = alternatives.offers[:3]
                except Exception:
                    offers = []
                result = BookingResult.conflict(offers)
                result.error_message = "That slot was just taken. Offer these alternative slots to the caller."
                return result
            raise
        tx.session.add(AppointmentEvent(
            tenant_id=ctx.tenant_id, appointment_id=appointment.id, type="booked",
            actor="ai_agent", payload={"conversation_id": str(conversation_id)},
        ))
        outbox_payload: dict[str, Any] = {"appointment_id": str(appointment.id)}
        trace_id = telemetry.current_trace_id()
        if trace_id:
            outbox_payload["trace_id"] = trace_id
        tx.session.add(OutboxEvent(
            tenant_id=ctx.tenant_id, type="AppointmentBooked@v1",
            dedupe_key=f"appointment:{appointment.id}:booked",
            payload=outbox_payload,
        ))
        await redis.delete(key)
        return BookingResult.success(appointment.confirmation_code)
