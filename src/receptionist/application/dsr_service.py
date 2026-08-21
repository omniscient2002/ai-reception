"""Data-subject request service (doc §29.2): erasure + export.

Erasure anonymizes PII in place (rather than physically deleting rows) to
preserve FK/booking integrity and the financial-ledger exemption; recording
objects are returned as S3 prefixes for the worker to delete via the storage
port. Every completed request writes a receipt.
"""
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from receptionist.infrastructure.db.models import (
    Appointment,
    Call,
    Conversation,
    Customer,
    DsrRequest,
    Message,
)
from receptionist.ports.canonical import PermanentError

ERASED_NAME = "Erased"


async def create_dsr_request(session: Any, *, tenant_id: uuid.UUID, kind: str,
                             subject_type: str, subject_id: uuid.UUID,
                             requested_by: str | None) -> DsrRequest:
    row = DsrRequest(
        tenant_id=tenant_id, kind=kind, subject_type=subject_type,
        subject_id=subject_id, requested_by=requested_by,
    )
    session.add(row)
    await session.flush()
    return row


def _anonymize_customer(customer: Customer) -> None:
    customer.full_name = ERASED_NAME
    customer.phone_e164 = f"erased-{uuid.uuid4().hex[:12]}"
    customer.notes = None
    customer.consent = {}


async def _scrub_calls(session: Any, *, tenant_id: uuid.UUID,
                       customer_id: uuid.UUID | None, phone: str | None) -> tuple[int, list[str]]:
    stmt = select(Call).where(Call.tenant_id == tenant_id)
    if phone is not None:
        stmt = stmt.where(Call.caller_phone_e164 == phone)
    calls = (await session.execute(stmt)).scalars().all()
    prefixes: list[str] = []
    for call in calls:
        call.caller_phone_e164 = None
        call.transcript_text = None
        call.summary = None
        prefixes.append(f"tenants/{tenant_id}/calls/{call.id}/")
    return len(calls), prefixes


async def process_erasure(session: Any, *, tenant_id: uuid.UUID,
                          subject_type: str, subject_id: uuid.UUID) -> dict[str, Any]:
    stats = {"customers": 0, "appointments": 0, "messages": 0, "conversations": 0, "calls": 0}
    prefixes: list[str] = []

    if subject_type == "customer":
        customer = await session.get(Customer, subject_id)
        if customer is None or customer.tenant_id != tenant_id:
            raise PermanentError("customer not found")
        phone = customer.phone_e164
        _anonymize_customer(customer)
        stats["customers"] = 1

        appointments = (await session.execute(select(Appointment).where(
            Appointment.customer_id == customer.id,
        ))).scalars().all()
        for a in appointments:
            a.notes = None
            a.confirmation_code = "erased"
        stats["appointments"] = len(appointments)

        messages = (await session.execute(select(Message).where(
            Message.customer_id == customer.id,
        ))).scalars().all()
        for m in messages:
            m.body = None
            m.template = None
            m.customer_id = None
        stats["messages"] = len(messages)

        conversations = (await session.execute(select(Conversation).where(
            Conversation.customer_id == customer.id,
        ))).scalars().all()
        for c in conversations:
            c.collected_details = {}
            c.customer_id = None
        stats["conversations"] = len(conversations)

        stats["calls"], prefixes = await _scrub_calls(
            session, tenant_id=tenant_id, customer_id=customer.id, phone=phone,
        )
    else:
        customers = (await session.execute(select(Customer).where(
            Customer.tenant_id == tenant_id,
        ))).scalars().all()
        for customer in customers:
            _anonymize_customer(customer)
        stats["customers"] = len(customers)

        appointments = (await session.execute(select(Appointment).where(
            Appointment.tenant_id == tenant_id,
        ))).scalars().all()
        for a in appointments:
            a.notes = None
            a.confirmation_code = "erased"
        stats["appointments"] = len(appointments)

        messages = (await session.execute(select(Message).where(
            Message.tenant_id == tenant_id,
        ))).scalars().all()
        for m in messages:
            m.body = None
            m.template = None
            m.customer_id = None
        stats["messages"] = len(messages)

        stats["calls"], _ = await _scrub_calls(session, tenant_id=tenant_id, customer_id=None, phone=None)
        prefixes.append(f"tenants/{tenant_id}/")

    return {"prefixes": prefixes, "anonymized": stats}


async def process_export(session: Any, *, tenant_id: uuid.UUID,
                         subject_type: str, subject_id: uuid.UUID) -> dict[str, Any]:
    if subject_type == "customer":
        customer = await session.get(Customer, subject_id)
        if customer is None or customer.tenant_id != tenant_id:
            raise PermanentError("customer not found")
        appointments = (await session.execute(select(Appointment).where(
            Appointment.customer_id == customer.id,
        ))).scalars().all()
        messages = (await session.execute(select(Message).where(
            Message.customer_id == customer.id,
        ))).scalars().all()
        calls = (await session.execute(select(Call).where(
            Call.tenant_id == tenant_id, Call.caller_phone_e164 == customer.phone_e164,
        ))).scalars().all()
        return {
            "customer": {"full_name": customer.full_name, "phone_e164": customer.phone_e164,
                         "consent": customer.consent},
            "appointments": [{"id": str(a.id), "start_at": a.start_at.isoformat(),
                              "status": a.status} for a in appointments],
            "messages": [{"id": str(m.id), "channel": m.channel, "status": m.status} for m in messages],
            "calls": [{"id": str(c.id), "status": c.status, "transcript": c.transcript_text} for c in calls],
        }
    customers = (await session.execute(select(Customer).where(
        Customer.tenant_id == tenant_id,
    ))).scalars().all()
    return {"customers": [{"id": str(c.id), "full_name": c.full_name,
                           "phone_e164": c.phone_e164} for c in customers]}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()
