import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from receptionist.infrastructure.db.models import (
    Agent,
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

class SqlOutboxRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
        
    async def fetch_pending(self, limit: int = 200, *, max_attempts: int = 5) -> Sequence[OutboxEvent]:
        # Delivery candidates: undelivered PENDING rows, plus DISPATCHED rows whose
        # retry window has elapsed and that have not exhausted attempts. FOR UPDATE
        # SKIP LOCKED keeps concurrent dispatchers from double-claiming a row.
        now = datetime.now(UTC)
        stmt = (
            select(OutboxEvent)
            .where(
                OutboxEvent.status.in_(["PENDING", "DISPATCHED"]),
                OutboxEvent.attempts < max_attempts,
                or_(
                    OutboxEvent.status == "PENDING",
                    OutboxEvent.next_retry_at.is_(None),
                    OutboxEvent.next_retry_at <= now,
                ),
            )
            .order_by(OutboxEvent.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        res = await self.session.execute(stmt)
        return res.scalars().all()
