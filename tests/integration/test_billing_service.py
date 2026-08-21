import uuid

import pytest
from sqlalchemy import select

from receptionist.application import billing_service
from receptionist.infrastructure.db.models import Invoice, Subscription, Tenant
from receptionist.ports.billing import CanonicalBillingEvent


async def _tenant(session) -> uuid.UUID:
    tenant = Tenant(name="BillingTenant", timezone="Asia/Kolkata")
    session.add(tenant)
    await session.flush()
    return tenant.id


def _event(**kwargs) -> CanonicalBillingEvent:
    defaults = {
        "event_type": "subscription.activated", "provider_event_id": "evt-1",
        "subscription_id": "sub_1", "customer_id": "cust_1", "plan_id": "starter",
        "invoice_id": None, "amount_paise": None, "notes": {},
    }
    defaults.update(kwargs)
    return CanonicalBillingEvent(**defaults)


@pytest.mark.asyncio
async def test_activated_creates_subscription(session):
    tenant_id = await _tenant(session)
    await billing_service.apply_event(session, _event(notes={"tenant_id": str(tenant_id)}))
    await session.commit()
    sub = (await session.execute(select(Subscription).where(
        Subscription.provider_subscription_id == "sub_1",
    ))).scalars().first()
    assert sub is not None
    assert sub.status == "active"
    assert sub.tenant_id == tenant_id


@pytest.mark.asyncio
async def test_status_transitions_are_monotonic(session):
    tenant_id = await _tenant(session)
    await billing_service.apply_event(session, _event(notes={"tenant_id": str(tenant_id)}))
    await session.commit()
    # cancelled, then a late "activated" replay must NOT resurrect it
    await billing_service.apply_event(session, _event(event_type="subscription.cancelled"))
    await session.commit()
    await billing_service.apply_event(session, _event(event_type="subscription.activated"))
    await session.commit()
    sub = (await session.execute(select(Subscription).where(
        Subscription.provider_subscription_id == "sub_1",
    ))).scalars().first()
    assert sub.status == "cancelled"


@pytest.mark.asyncio
async def test_halted_sets_past_due(session):
    tenant_id = await _tenant(session)
    await billing_service.apply_event(session, _event(notes={"tenant_id": str(tenant_id)}))
    await session.commit()
    await billing_service.apply_event(session, _event(event_type="subscription.halted"))
    await session.commit()
    sub = (await session.execute(select(Subscription).where(
        Subscription.provider_subscription_id == "sub_1",
    ))).scalars().first()
    assert sub.status == "past_due"


@pytest.mark.asyncio
async def test_invoice_paid_creates_invoice(session):
    tenant_id = await _tenant(session)
    await billing_service.apply_event(session, _event(notes={"tenant_id": str(tenant_id)}))
    await session.commit()
    await billing_service.apply_event(session, _event(
        event_type="invoice.paid", invoice_id="inv_1", amount_paise=10000,
    ))
    await session.commit()
    invoice = (await session.execute(select(Invoice).where(
        Invoice.provider_invoice_id == "inv_1",
    ))).scalars().first()
    assert invoice is not None
    assert invoice.status == "paid"
    assert invoice.amount_paise == 10000
    assert invoice.tenant_id == tenant_id


@pytest.mark.asyncio
async def test_unresolvable_event_is_noop(session):
    await billing_service.apply_event(session, _event(notes={}, customer_id=None, subscription_id=None))
    await session.commit()
    subs = (await session.execute(select(Subscription))).scalars().all()
    assert subs == []
