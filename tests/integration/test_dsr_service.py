import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select, text

from receptionist.application import dsr_service
from receptionist.infrastructure.db import engine as db_engine
from receptionist.infrastructure.db.models import (
    Agent,
    Appointment,
    Call,
    Conversation,
    Customer,
    DsrRequest,
    Message,
)
from tests.conftest import mk_tenant_with_data


async def _seed_customer_with_data(session, tenant_id: uuid.UUID, doctor_id, service_id,
                                   business_id, agent_id: uuid.UUID,
                                   phone: str = "+919812345678") -> Customer:
    customer = Customer(tenant_id=tenant_id, full_name="Jane Doe", phone_e164=phone, notes="allergic to latex")
    session.add(customer)
    await session.flush()
    from datetime import UTC, datetime, timedelta

    from sqlalchemy.dialects.postgresql.ranges import Range
    start = datetime.now(UTC) + timedelta(days=2)
    session.add(Appointment(
        tenant_id=tenant_id, business_id=business_id, customer_id=customer.id,
        doctor_id=doctor_id, service_id=service_id,
        slot=Range(start, start + timedelta(minutes=30), bounds="[)"),
        start_at=start, end_at=start + timedelta(minutes=30),
        appointment_day=start.date(),
        confirmation_code="SC-ERASE1", notes="wants evening slot",
    ))
    session.add(Message(tenant_id=tenant_id, customer_id=customer.id, channel="whatsapp",
                        body="Hi Jane", idempotency_key=f"m-{uuid.uuid4().hex[:8]}"))
    conversation = Conversation(tenant_id=tenant_id, agent_id=agent_id, customer_id=customer.id,
                                collected_details={"allergies": "latex"})
    session.add(conversation)
    await session.flush()
    session.add(Call(tenant_id=tenant_id, conversation_id=conversation.id, agent_id=agent_id,
                     provider_call_id=f"c-{uuid.uuid4().hex[:8]}", caller_phone_e164=phone,
                     transcript_text="patient transcript", summary="cleaning booked"))
    await session.commit()
    return customer


@pytest_asyncio.fixture
async def dsr_tenant(_setup_db):
    async with _setup_db() as s:
        await s.execute(text("TRUNCATE TABLE tenants, users CASCADE;"))
        await s.commit()
    async with _setup_db() as s:
        t = await mk_tenant_with_data(s, "DsrClinic")
        agent = Agent(tenant_id=t["tenant_id"], business_id=t["business_id"], name="Asha")
        s.add(agent)
        await s.flush()
        customer = await _seed_customer_with_data(
            s, t["tenant_id"], t["doctor_id"], t["service_id"], t["business_id"], agent.id,
        )
        await s.commit()
    return {**t, "customer_id": customer.id}


@pytest.mark.asyncio
async def test_erasure_anonymizes_customer_and_dependents(dsr_tenant):
    t = dsr_tenant
    async with db_engine.async_session_factory() as session:
        result = await dsr_service.process_erasure(
            session, tenant_id=t["tenant_id"], subject_type="customer", subject_id=t["customer_id"],
        )
        await session.commit()
    assert result["anonymized"]["customers"] == 1
    assert result["anonymized"]["appointments"] == 1
    assert result["anonymized"]["calls"] == 1

    async with db_engine.async_session_factory() as session:
        customer = await session.get(Customer, t["customer_id"])
        assert customer.full_name == "Erased"
        assert customer.phone_e164.startswith("erased-")
        assert customer.notes is None
        appointment = (await session.execute(select(Appointment).where(
            Appointment.customer_id == t["customer_id"],
        ))).scalars().first()
        assert appointment.confirmation_code == "erased"
        assert appointment.notes is None
        call = (await session.execute(select(Call).where(
            Call.tenant_id == t["tenant_id"],
        ))).scalars().first()
        assert call.transcript_text is None
        assert call.caller_phone_e164 is None


@pytest.mark.asyncio
async def test_erasure_returns_recording_prefixes(dsr_tenant):
    t = dsr_tenant
    async with db_engine.async_session_factory() as session:
        result = await dsr_service.process_erasure(
            session, tenant_id=t["tenant_id"], subject_type="customer", subject_id=t["customer_id"],
        )
        await session.commit()
    assert len(result["prefixes"]) == 1
    assert result["prefixes"][0].startswith(f"tenants/{t['tenant_id']}/calls/")


@pytest.mark.asyncio
async def test_export_returns_customer_data(dsr_tenant):
    t = dsr_tenant
    async with db_engine.async_session_factory() as session:
        result = await dsr_service.process_export(
            session, tenant_id=t["tenant_id"], subject_type="customer", subject_id=t["customer_id"],
        )
    assert result["customer"]["full_name"] == "Jane Doe"
    assert len(result["appointments"]) == 1
    assert len(result["calls"]) == 1
    assert result["calls"][0]["transcript"] == "patient transcript"


@pytest.mark.asyncio
async def test_tenant_erasure_anonymizes_all(dsr_tenant):
    t = dsr_tenant
    async with db_engine.async_session_factory() as session:
        result = await dsr_service.process_erasure(
            session, tenant_id=t["tenant_id"], subject_type="tenant", subject_id=t["tenant_id"],
        )
        await session.commit()
    assert result["anonymized"]["customers"] >= 1
    assert any(p == f"tenants/{t['tenant_id']}/" for p in result["prefixes"])
    async with db_engine.async_session_factory() as session:
        customers = (await session.execute(select(Customer).where(
            Customer.tenant_id == t["tenant_id"],
        ))).scalars().all()
        assert all(c.full_name == "Erased" for c in customers)


@pytest.mark.asyncio
async def test_process_dsr_worker_completes_erasure(dsr_tenant):
    t = dsr_tenant
    async with db_engine.async_session_factory() as session:
        request = await dsr_service.create_dsr_request(
            session, tenant_id=t["tenant_id"], kind="erasure",
            subject_type="customer", subject_id=t["customer_id"], requested_by="owner",
        )
        await session.commit()
        request_id = request.id

    from receptionist.workers.jobs.dsr import process_dsr

    await process_dsr({"job_try": 1}, {
        "tenant_id": t["tenant_id"],
        "payload": {"dsr_request_id": str(request_id)},
        "dedupe_key": "dsr-job-1",
        "type": "DsrRequested@v1",
    })

    async with db_engine.async_session_factory() as session:
        req = await session.get(DsrRequest, request_id)
        assert req.status == "completed"
        assert req.receipt["anonymized"]["customers"] == 1
        customer = await session.get(Customer, t["customer_id"])
        assert customer.full_name == "Erased"
