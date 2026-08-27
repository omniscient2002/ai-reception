import secrets
import uuid
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from receptionist.application.dto import SlotOffer, SlotSearchResult
from receptionist.domain.intervals import Interval, to_utc
from receptionist.domain.scheduling import BookingPolicy, compute_slots
from receptionist.infrastructure.db.models import (
    Appointment,
    BusinessHour,
    Customer,
    Doctor,
    Holiday,
    Service,
    Tenant,
)
from receptionist.infrastructure.redis_client import RedisClient


async def search_slots(
    *, tenant_id: uuid.UUID, doctor_id: uuid.UUID | None, service_id: uuid.UUID,
    day: date, time_window: str, now_utc: datetime, session: Any, redis_client: RedisClient,
    settings: Any, caller_phone: str | None = None,
) -> SlotSearchResult:
    service = await session.get(Service, service_id)
    if service is None or service.tenant_id != tenant_id or not service.active:
        return SlotSearchResult(offers=[], spoken_date_hint=day.strftime("%A, %d %B"))

    doctor_stmt = select(Doctor).where(Doctor.tenant_id == tenant_id, Doctor.status == "active")
    if doctor_id:
        doctor_stmt = doctor_stmt.where(Doctor.id == doctor_id)
    doctors = (await session.execute(doctor_stmt)).scalars().all()
    tenant = await session.get(Tenant, tenant_id)
    tz = ZoneInfo(tenant.timezone if tenant else settings.ist_tz)

    caller_existing: list[dict[str, Any]] = []
    blocked_doctors: set[uuid.UUID] = set()
    if caller_phone:
        customer = (await session.execute(select(Customer).where(
            Customer.tenant_id == tenant_id, Customer.phone_e164 == caller_phone,
        ))).scalars().first()
        if customer:
            day_start = datetime.combine(day, time.min, tzinfo=tz).astimezone(ZoneInfo("UTC"))
            day_end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz).astimezone(ZoneInfo("UTC"))
            existing_for_caller = (await session.execute(select(Appointment).where(
                Appointment.tenant_id == tenant_id, Appointment.customer_id == customer.id,
                Appointment.active.is_(True),
                Appointment.start_at >= day_start, Appointment.start_at < day_end,
            ))).scalars().all()
            for appointment in existing_for_caller:
                blocked_doctors.add(appointment.doctor_id)
                doc = next((d for d in doctors if d.id == appointment.doctor_id), None)
                caller_existing.append({
                    "doctor_name": doc.full_name if doc else "the doctor",
                    "start_utc": appointment.start_at.isoformat(),
                    "end_utc": appointment.end_at.isoformat(),
                    "start_local": appointment.start_at.astimezone(tz).strftime("%I:%M %p").lstrip("0"),
                })
    async def slots_for_day(search_day: date) -> list[SlotOffer]:
        day_start = datetime.combine(search_day, time.min, tzinfo=tz).astimezone(ZoneInfo("UTC"))
        day_end = datetime.combine(search_day + timedelta(days=1), time.min, tzinfo=tz).astimezone(ZoneInfo("UTC"))

        # Batch the per-doctor lookups into one query each (removes the N+1 in the
        # original loop: 3 queries per doctor per day, plus one per appointment).
        hours_rows = (await session.execute(select(BusinessHour).where(
            BusinessHour.tenant_id == tenant_id,
            BusinessHour.weekday == search_day.weekday(),
            BusinessHour.kind == "work",
        ))).scalars().all()
        holiday_rows = (await session.execute(select(Holiday).where(
            Holiday.tenant_id == tenant_id, Holiday.date == search_day,
        ))).scalars().all()
        appt_rows = (await session.execute(select(Appointment).where(
            Appointment.tenant_id == tenant_id, Appointment.active.is_(True),
            Appointment.start_at < day_end, Appointment.end_at > day_start,
        ))).scalars().all()

        global_hours = [h for h in hours_rows if h.doctor_id is None]
        global_holiday = any(h.doctor_id is None for h in holiday_rows)
        hours_by_doc: dict[uuid.UUID, list[BusinessHour]] = {}
        for h in hours_rows:
            if h.doctor_id is not None:
                hours_by_doc.setdefault(h.doctor_id, []).append(h)
        holiday_docs = {h.doctor_id for h in holiday_rows if h.doctor_id is not None}
        appts_by_doc: dict[uuid.UUID, list[Appointment]] = {}
        for a in appt_rows:
            appts_by_doc.setdefault(a.doctor_id, []).append(a)

        service_ids = {a.service_id for a in appt_rows}
        services_by_id: dict[uuid.UUID, Service] = {}
        if service_ids:
            srows = (await session.execute(select(Service).where(Service.id.in_(service_ids)))).scalars().all()
            services_by_id = {s.id: s for s in srows}

        policy = BookingPolicy(
            min_notice=timedelta(minutes=settings.booking_min_notice_minutes),
            max_advance=timedelta(days=settings.booking_max_advance_days),
            granularity=timedelta(minutes=settings.slot_granularity_minutes),
        )

        day_offers: list[SlotOffer] = []
        for doctor in doctors:
            if doctor.id in blocked_doctors:
                continue
            hours = hours_by_doc.get(doctor.id, []) + global_hours
            if not hours:
                continue
            if global_holiday or doctor.id in holiday_docs:
                continue
            windows = [Interval(to_utc(search_day, h.start_time, tz), to_utc(search_day, h.end_time, tz)) for h in hours]
            max_end = max(w.end for w in windows)
            min_start = min(w.start for w in windows)
            existing: list[Interval] = []
            for appointment in appts_by_doc.get(doctor.id, []):
                if appointment.start_at >= max_end or appointment.end_at <= min_start:
                    continue
                booked_service = services_by_id.get(appointment.service_id)
                before = timedelta(minutes=booked_service.buffer_before_min) if booked_service else timedelta()
                after = timedelta(minutes=booked_service.buffer_after_min) if booked_service else timedelta()
                existing.append(Interval(appointment.start_at - before, appointment.end_at + after))
            slots = compute_slots(
                work_windows=windows, blocks=[], existing=existing,
                duration=timedelta(minutes=service.duration_min),
                buffer_after=timedelta(minutes=service.buffer_after_min),
                buffer_before=timedelta(minutes=service.buffer_before_min),
                policy=policy, now=now_utc, timezone_name=tz.key,
            )
            for slot in slots:
                local_hour = slot.start.astimezone(tz).hour
                if time_window == "morning" and local_hour >= 12:
                    continue
                if time_window == "afternoon" and not 12 <= local_hour < 17:
                    continue
                if time_window == "evening" and local_hour < 17:
                    continue
                new_token = secrets.token_urlsafe(24)
                key = f"hold:{tenant_id}:{doctor.id}:{slot.start.isoformat()}"
                acquired = await redis_client.set_hold(key, new_token, settings.slot_hold_ttl_seconds)
                token: str | None = new_token
                if not acquired:
                    # Availability is read repeatedly by voice agents. Reuse the live
                    # hold instead of making a second read incorrectly look full.
                    token = await redis_client.get(key)
                    if token:
                        await redis_client.refresh_hold(key, settings.slot_hold_ttl_seconds)
                if token:
                    day_offers.append(SlotOffer(
                        service_id=service.id, service_name=service.name,
                        start_utc=slot.start, end_utc=slot.end, doctor_id=doctor.id,
                        doctor_name=doctor.full_name, hold_token=token,
                        expires_at=now_utc + timedelta(seconds=settings.slot_hold_ttl_seconds),
                    ))
        return day_offers

    offers = await slots_for_day(day)
    next_available = None
    if not offers:
        for offset in range(1, 8):
            candidate_day = day + timedelta(days=offset)
            candidate_offers = await slots_for_day(candidate_day)
            if candidate_offers:
                next_available = {
                    "date": candidate_day.isoformat(),
                    "spoken_date_hint": candidate_day.strftime("%A, %d %B"),
                    "offers": [offer.model_dump() for offer in candidate_offers[:3]],
                }
                break
    return SlotSearchResult(
        offers=offers[:10], spoken_date_hint=day.strftime("%A, %d %B"), next_available=next_available,
        caller_existing_appointments=caller_existing or None,
    )
