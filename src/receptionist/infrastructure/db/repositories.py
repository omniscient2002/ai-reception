import uuid
from collections.abc import Sequence
from datetime import UTC
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from receptionist.infrastructure.db.models import (
    Agent,
    Appointment,
    BusinessHour,
    Customer,
    Holiday,
    OutboxEvent,
    PhoneNumber,
    Tenant,
)


class SqlTenantRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
        
    async def resolve_by_called_number(self, number_e164: str) -> tuple[Tenant, Agent, PhoneNumber]:
        # simplified mapping
        stmt = select(PhoneNumber, Tenant, Agent).join(Tenant, PhoneNumber.tenant_id == Tenant.id).join(Agent, Agent.tenant_id == Tenant.id).where(PhoneNumber.number_e164 == number_e164)
        res = await self.session.execute(stmt)
        row = res.first()
        if not row:
            raise ValueError("Tenant not found")
        return row.Tenant, row.Agent, row.PhoneNumber

class SqlCustomerRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_or_create(self, tenant_id: uuid.UUID, phone: str, name: str) -> Customer:
        stmt = select(Customer).where(Customer.tenant_id == tenant_id, Customer.phone_e164 == phone)
        res = await self.session.execute(stmt)
        cust = res.scalars().first()
        if cust:
            # update name if it was a placeholder (in a real app we'd check placeholder string, here just update if requested maybe)
            return cust
        cust = Customer(tenant_id=tenant_id, full_name=name, phone_e164=phone)
        self.session.add(cust)
        await self.session.flush()
        return cust

class SqlScheduleRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def get_business_hours(self, tenant_id: uuid.UUID, doctor_id: uuid.UUID | None) -> Sequence[BusinessHour]:
        stmt = select(BusinessHour).where(BusinessHour.tenant_id == tenant_id)
        if doctor_id:
            stmt = stmt.where(and_(BusinessHour.doctor_id == doctor_id))
        res = await self.session.execute(stmt)
        return res.scalars().all()

    async def get_holidays(self, tenant_id: uuid.UUID, doctor_id: uuid.UUID | None) -> Sequence[Holiday]:
        stmt = select(Holiday).where(Holiday.tenant_id == tenant_id)
        if doctor_id:
            stmt = stmt.where(and_(Holiday.doctor_id == doctor_id))
        res = await self.session.execute(stmt)
        return res.scalars().all()

class SqlAppointmentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
        
    async def get_by_id(self, tenant_id: uuid.UUID, appointment_id: uuid.UUID) -> Appointment | None:
        stmt = select(Appointment).where(Appointment.tenant_id == tenant_id, Appointment.id == appointment_id, Appointment.active == True)
        res = await self.session.execute(stmt)
        return res.scalars().first()
        
    async def get_by_phone_date(self, tenant_id: uuid.UUID, phone: str, apt_date: Any) -> Sequence[Appointment]:
        from datetime import datetime, time
        start = datetime.combine(apt_date, time.min, tzinfo=UTC)
        end = datetime.combine(apt_date, time.max, tzinfo=UTC)
        stmt = select(Appointment).join(Customer).where(
            Appointment.tenant_id == tenant_id, Customer.phone_e164 == phone,
            Appointment.active.is_(True), Appointment.start_at >= start, Appointment.start_at <= end,
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

class SqlOutboxRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
        
    async def fetch_pending(self, limit: int = 200) -> Sequence[OutboxEvent]:
        # FOR UPDATE SKIP LOCKED
        stmt = select(OutboxEvent).where(OutboxEvent.status == "PENDING").limit(limit).with_for_update(skip_locked=True)
        res = await self.session.execute(stmt)
        return res.scalars().all()
