"""Declared business actions (contracts) + business-policy validators.

The specs here are the typed contract layer; the authoritative handlers (which talk to the
frozen spine) are wired by composition. Policies are server-side validators, independent of
the model: a policy violation escalates the action rather than proceeding.
"""

from __future__ import annotations

from datetime import datetime
from datetime import time as dtime
from typing import Any

from frontoffice.domain.action import ActionRequest, ActionSpec

_PHONE = {"type": "string"}
_WINDOW = {"type": "string"}


def _obj(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required}


ACTIONS: dict[str, ActionSpec] = {
    "calendar.availability": ActionSpec(
        name="calendar.availability", input_schema=_obj(
            {"resource_id": _PHONE, "window_start": _WINDOW, "window_end": _WINDOW},
            ["resource_id", "window_start", "window_end"],
        ), permissions=frozenset({"calendar.read"}), idempotent=False, state_changing=False,
        handler="calendar.availability",
    ),
    "calendar.book": ActionSpec(
        name="calendar.book", input_schema=_obj(
            {"resource_id": _PHONE, "window_start": _WINDOW, "window_end": _WINDOW, "customer_id": _PHONE},
            ["resource_id", "window_start", "window_end"],
        ), permissions=frozenset({"calendar.write"}), idempotent=True, state_changing=True,
        handler="calendar.book", policy="appointment_bookable",
    ),
    "calendar.reschedule": ActionSpec(
        name="calendar.reschedule", input_schema=_obj(
            {"appointment_id": _PHONE, "window_start": _WINDOW, "window_end": _WINDOW},
            ["appointment_id", "window_start", "window_end"],
        ), permissions=frozenset({"calendar.write"}), idempotent=True, state_changing=True,
        handler="calendar.reschedule", policy="appointment_bookable",
    ),
    "calendar.cancel": ActionSpec(
        name="calendar.cancel", input_schema=_obj(
            {"appointment_id": _PHONE, "reason": _PHONE},
            ["appointment_id"],
        ), permissions=frozenset({"calendar.write"}), idempotent=True, state_changing=True,
        handler="calendar.cancel",
    ),
    "calendar.lookup": ActionSpec(
        name="calendar.lookup", input_schema=_obj(
            {"appointment_id": _PHONE}, ["appointment_id"],
        ), permissions=frozenset({"calendar.read"}), idempotent=False, state_changing=False,
        handler="calendar.lookup",
    ),
    "customer.lookup": ActionSpec(
        name="customer.lookup", input_schema=_obj(
            {"identifier_kind": {"type": "string", "enum": ["phone", "email"]}, "identifier": _PHONE},
            ["identifier_kind", "identifier"],
        ), permissions=frozenset({"customer.read"}), idempotent=False, state_changing=False,
        handler="customer.lookup",
    ),
    "customer.create": ActionSpec(
        name="customer.create", input_schema=_obj(
            {"name": _PHONE, "phone": _PHONE}, ["name", "phone"],
        ), permissions=frozenset({"customer.write"}), idempotent=True, state_changing=True,
        handler="customer.create",
    ),
    "customer.update": ActionSpec(
        name="customer.update", input_schema=_obj(
            {"customer_id": _PHONE, "name": _PHONE}, ["customer_id"],
        ), permissions=frozenset({"customer.write"}), idempotent=True, state_changing=True,
        handler="customer.update",
    ),
    "lead.create": ActionSpec(
        name="lead.create", input_schema=_obj(
            {"name": _PHONE, "phone": _PHONE, "source": _PHONE}, ["name", "phone"],
        ), permissions=frozenset({"lead.write"}), idempotent=True, state_changing=True,
        handler="lead.create",
    ),
    "lead.update": ActionSpec(
        name="lead.update", input_schema=_obj(
            {"lead_id": _PHONE, "qualified": {"type": "boolean"}, "assigned_to": _PHONE}, ["lead_id"],
        ), permissions=frozenset({"lead.write"}), idempotent=True, state_changing=True,
        handler="lead.update",
    ),
    "lead.callback": ActionSpec(
        name="lead.callback", input_schema=_obj(
            {"lead_id": _PHONE, "phone": _PHONE}, ["lead_id"],
        ), permissions=frozenset({"lead.write"}), idempotent=True, state_changing=True,
        handler="lead.callback",
    ),
    "message.send": ActionSpec(
        name="message.send", input_schema=_obj(
            {"channel": {"type": "string", "enum": ["sms", "whatsapp", "email"]},
             "to": _PHONE, "template": _PHONE, "params": {"type": "object"}},
            ["channel", "to", "template"],
        ), permissions=frozenset({"messaging.write"}), idempotent=True, state_changing=True,
        handler="message.send", policy="quiet_hours",
    ),
    "payment.request": ActionSpec(
        name="payment.request", input_schema=_obj(
            {"amount": {"type": "integer"}, "currency": _PHONE, "order_id": _PHONE},
            ["amount", "currency", "order_id"],
        ), permissions=frozenset({"payment.write"}), idempotent=True, state_changing=True,
        handler="payment.request",
    ),
    "payment.status": ActionSpec(
        name="payment.status", input_schema=_obj(
            {"order_id": _PHONE}, ["order_id"],
        ), permissions=frozenset({"payment.read"}), idempotent=False, state_changing=False,
        handler="payment.status",
    ),
}


class _Registry:
    def get(self, name: str) -> ActionSpec | None:
        return ACTIONS.get(name)


# --- business-policy validators (server-side, independent of the model) ---


async def policy_appointment_bookable(request: ActionRequest) -> str | None:
    """Reject appointments outside business hours (08:00–18:00) or with an invalid window."""
    from datetime import time as dtime_

    start = request.arguments.get("window_start", "")
    end = request.arguments.get("window_end", "")
    try:
        start_dt = datetime.fromisoformat(start)
        end_dt = datetime.fromisoformat(end)
    except (ValueError, TypeError):
        return "invalid window"
    if end_dt <= start_dt:
        return "invalid window"
    if start_dt.time() < dtime_(8, 0) or end_dt.time() > dtime_(18, 0):
        return "outside business hours"
    return None


async def policy_quiet_hours(request: ActionRequest, *, now: datetime | None = None) -> str | None:
    """Reject non-urgent messages between 21:00 and 09:00 (quiet hours)."""
    current = now or datetime.now()
    t = current.time()
    if t >= dtime(21, 0) or t < dtime(9, 0):
        return "quiet hours"
    return None
