"""Billing application service (doc §24): apply normalized provider events to
our own subscriptions/invoices ledger. All writes are idempotent (caller gates
on provider_event_id) and subscription status transitions are monotonic."""
import uuid
from typing import Any

from sqlalchemy import select

from receptionist.infrastructure.db.models import Invoice, Subscription
from receptionist.ports.billing import CanonicalBillingEvent

PROVIDER = "razorpay"

_STATUS_RANK = {"trial": 0, "active": 1, "past_due": 2, "cancelled": 3, "completed": 4}

_EVENT_STATUS = {
    "subscription.activated": "active",
    "subscription.authenticated": "active",
    "subscription.pending": "active",
    "subscription.halted": "past_due",
    "subscription.cancelled": "cancelled",
    "subscription.completed": "completed",
}


async def _find_subscription(session: Any, subscription_id: str | None) -> Subscription | None:
    if not subscription_id:
        return None
    sub: Subscription | None = (await session.execute(select(Subscription).where(
        Subscription.provider == PROVIDER,
        Subscription.provider_subscription_id == subscription_id,
    ))).scalars().first()
    return sub


async def _resolve_tenant_id(session: Any, event: CanonicalBillingEvent) -> uuid.UUID | None:
    # Server-side resolution (doc §12.2): existing subscription by id, then by
    # customer id, then notes.tenant_id (which we authored at creation time).
    if event.subscription_id:
        sub = await _find_subscription(session, event.subscription_id)
        if sub is not None:
            return sub.tenant_id
    if event.customer_id:
        sub_by_customer: Subscription | None = (await session.execute(select(Subscription).where(
            Subscription.provider == PROVIDER,
            Subscription.provider_customer_id == event.customer_id,
        ))).scalars().first()
        if sub_by_customer is not None:
            return sub_by_customer.tenant_id
    raw = (event.notes or {}).get("tenant_id")
    if raw:
        try:
            return uuid.UUID(str(raw))
        except ValueError:
            return None
    return None


async def apply_event(session: Any, event: CanonicalBillingEvent) -> None:
    if event.event_type in _EVENT_STATUS:
        target = _EVENT_STATUS[event.event_type]
        sub = await _find_subscription(session, event.subscription_id)
        if sub is None:
            tenant_id = await _resolve_tenant_id(session, event)
            if tenant_id is None:
                return
            sub = Subscription(
                tenant_id=tenant_id, provider=PROVIDER,
                provider_subscription_id=event.subscription_id or "",
                provider_customer_id=event.customer_id,
                plan_id=event.plan_id or "starter", status="trial",
            )
            session.add(sub)
            await session.flush()
        current_rank = _STATUS_RANK.get(sub.status, 0)
        new_rank = _STATUS_RANK.get(target, 0)
        if new_rank >= current_rank and sub.status != target:
            sub.status = target
        return

    if event.event_type == "invoice.paid" and event.invoice_id:
        invoice_tenant_id: uuid.UUID | None = None
        if event.subscription_id:
            sub = await _find_subscription(session, event.subscription_id)
            if sub is not None:
                invoice_tenant_id = sub.tenant_id
        if invoice_tenant_id is None:
            invoice_tenant_id = await _resolve_tenant_id(session, event)
        if invoice_tenant_id is None:
            return
        invoice = (await session.execute(select(Invoice).where(
            Invoice.provider == PROVIDER, Invoice.provider_invoice_id == event.invoice_id,
        ))).scalars().first()
        if invoice is None:
            session.add(Invoice(
                tenant_id=invoice_tenant_id, provider=PROVIDER,
                provider_invoice_id=event.invoice_id,
                amount_paise=event.amount_paise or 0, status="paid",
            ))
        elif invoice.status != "paid":
            invoice.status = "paid"
            invoice.amount_paise = event.amount_paise or invoice.amount_paise
        return

    # Unknown/unsupported event types are persisted raw upstream and are a no-op here.
