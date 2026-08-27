import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql.ranges import Range
from sqlalchemy.exc import DBAPIError

from receptionist.application.uow import UnitOfWork
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import (
    Appointment,
    Customer,
)
from tests.conftest import mk_tenant_with_data


@pytest_asyncio.fixture
async def two_tenants(_setup_db):
    async with _setup_db() as s:
        await s.execute(text("TRUNCATE TABLE tenants CASCADE;"))
        await s.commit()
    async with _setup_db() as s:
        a = await mk_tenant_with_data(s, "Alpha")
        b = await mk_tenant_with_data(s, "Beta")
    return {"a": a, "b": b}


def rls_uow(tenant_id: uuid.UUID | None) -> UnitOfWork:
    return UnitOfWork(db_engine.rls_async_session_factory, tenant_id=tenant_id)


@pytest.mark.asyncio
async def test_rls_scopes_reads_to_own_tenant(two_tenants):
    a = two_tenants["a"]
    async with rls_uow(a["tenant_id"]) as tx:
        rows = (await tx.session.execute(select(Appointment))).scalars().all()
        assert len(rows) == 1
        assert rows[0].tenant_id == a["tenant_id"]
        customers = (await tx.session.execute(select(Customer))).scalars().all()
        assert {c.tenant_id for c in customers} == {a["tenant_id"]}


@pytest.mark.asyncio
async def test_rls_hides_other_tenant_by_id_lookup(two_tenants):
    a, b = two_tenants["a"], two_tenants["b"]
    async with rls_uow(a["tenant_id"]) as tx:
        stolen = await tx.session.get(Appointment, b["appointment_id"])
        assert stolen is None
        stolen_customer = await tx.session.get(Customer, b["customer_id"])
        assert stolen_customer is None


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_insert(two_tenants):
    a, b = two_tenants["a"], two_tenants["b"]
    with pytest.raises(DBAPIError):
        async with rls_uow(a["tenant_id"]) as tx:
            start = datetime.now(UTC).replace(microsecond=0) + timedelta(days=2)
            tx.session.add(Appointment(
                tenant_id=b["tenant_id"], business_id=b["business_id"],
                customer_id=b["customer_id"], doctor_id=b["doctor_id"],
                service_id=b["service_id"],
                slot=Range(start, start + timedelta(minutes=30), bounds="[)"),
                start_at=start, end_at=start + timedelta(minutes=30),
                appointment_day=start.date(),
                confirmation_code="XX9999",
            ))
            await tx.session.flush()


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_update_and_delete(two_tenants):
    a, b = two_tenants["a"], two_tenants["b"]
    async with rls_uow(a["tenant_id"]) as tx:
        upd = await tx.session.execute(
            update(Customer).where(Customer.id == b["customer_id"]).values(full_name="pwned")
        )
        assert upd.rowcount == 0
        dele = await tx.session.execute(
            delete(Appointment).where(Appointment.id == b["appointment_id"])
        )
        assert dele.rowcount == 0


@pytest.mark.asyncio
async def test_rls_unset_guc_sees_nothing(two_tenants):
    # app_user with no tenant GUC set must not see any tenant rows.
    async with UnitOfWork(db_engine.rls_async_session_factory) as tx:
        rows = (await tx.session.execute(select(Appointment))).scalars().all()
        assert rows == []
        customers = (await tx.session.execute(select(Customer))).scalars().all()
        assert customers == []


@pytest.mark.asyncio
async def test_rls_allows_own_tenant_write(two_tenants):
    a = two_tenants["a"]
    async with rls_uow(a["tenant_id"]) as tx:
        customer = Customer(tenant_id=a["tenant_id"], full_name="New Patient", phone_e164="+919000000001")
        tx.session.add(customer)
        await tx.session.flush()
        assert customer.id is not None
