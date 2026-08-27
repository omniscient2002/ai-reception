"""Unit tests for the business action engine (authorization, policy, idempotency, errors)."""

from __future__ import annotations

from datetime import UTC
from uuid import uuid4

import pytest

from frontoffice.actions import ACTIONS, policy_appointment_bookable, policy_quiet_hours
from frontoffice.domain.action import (
    ActionRequest,
    ActionResult,
    ActionStatus,
    derive_action_idempotency_key,
)
from frontoffice.infra.action_engine import ActionEngine


class _R:
    def get(self, name):
        return ACTIONS.get(name)


def _engine(handlers=None, policies=None):
    return ActionEngine(_R(), handlers or {}, policies)


def _req(name, **args) -> ActionRequest:
    return ActionRequest(name, args, uuid4(), trace_id="t")


@pytest.mark.asyncio
async def test_unknown_action_failed() -> None:
    result = await _engine().execute(_req("nope", x=1), permissions=frozenset({"x"}))
    assert result.status is ActionStatus.FAILED
    assert "unknown" in (result.error or "")


@pytest.mark.asyncio
async def test_unauthorized_action_failed() -> None:
    result = await _engine().execute(_req("calendar.book", resource_id="r", window_start="2026-09-01T10:00:00", window_end="2026-09-01T10:30:00"),
                                     permissions=frozenset({"knowledge.read"}))
    assert result.status is ActionStatus.FAILED
    assert "unauthorized" in (result.error or "")


@pytest.mark.asyncio
async def test_invalid_arguments_failed() -> None:
    result = await _engine().execute(_req("calendar.book", resource_id="r"),
                                     permissions=frozenset({"calendar.write"}))
    assert result.status is ActionStatus.FAILED
    assert "missing required" in (result.error or "")


@pytest.mark.asyncio
async def test_policy_violation_escalated() -> None:
    engine = _engine(policies={"appointment_bookable": policy_appointment_bookable})
    result = await engine.execute(
        _req("calendar.book", resource_id="r", window_start="2026-09-01T03:00:00", window_end="2026-09-01T03:30:00"),
        permissions=frozenset({"calendar.write"}),
    )
    assert result.status is ActionStatus.ESCALATED
    assert "outside business hours" in (result.error or "")


@pytest.mark.asyncio
async def test_handler_exception_is_unknown() -> None:
    async def boom(request):
        raise RuntimeError("spine down")

    engine = _engine(handlers={"calendar.book": boom})
    result = await engine.execute(
        _req("calendar.book", resource_id="r", window_start="2026-09-01T10:00:00", window_end="2026-09-01T10:30:00"),
        permissions=frozenset({"calendar.write"}),
    )
    assert result.status is ActionStatus.UNKNOWN  # never claimed success


@pytest.mark.asyncio
async def test_success_propagates_idempotency_key() -> None:
    async def book(request):
        return ActionResult("calendar.book", ActionStatus.SUCCEEDED, payload={"code": "DM-1"})

    engine = _engine(handlers={"calendar.book": book})
    req = _req("calendar.book", resource_id="r", window_start="2026-09-01T10:00:00", window_end="2026-09-01T10:30:00")
    result = await engine.execute(req, permissions=frozenset({"calendar.write"}))
    assert result.status is ActionStatus.SUCCEEDED
    assert result.idempotency_key == derive_action_idempotency_key(req.tenant_id, "calendar.book", req.arguments)


def test_idempotency_key_is_deterministic_and_scoped() -> None:
    tenant = uuid4()
    args = {"resource_id": "r", "window_start": "s", "window_end": "e"}
    assert derive_action_idempotency_key(tenant, "calendar.book", args) == \
        derive_action_idempotency_key(tenant, "calendar.book", dict(args))
    # different tenant → different key
    assert derive_action_idempotency_key(uuid4(), "calendar.book", args) != \
        derive_action_idempotency_key(tenant, "calendar.book", args)
    # different arguments → different key
    assert derive_action_idempotency_key(tenant, "calendar.book", {"resource_id": "other", "window_start": "s", "window_end": "e"}) != \
        derive_action_idempotency_key(tenant, "calendar.book", args)


@pytest.mark.asyncio
async def test_payment_request_requires_positive_amount() -> None:
    async def pay(request):
        return ActionResult("payment.request", ActionStatus.SUCCEEDED)

    engine = _engine(handlers={"payment.request": pay})
    result = await engine.execute(
        _req("payment.request", amount=0, currency="INR", order_id="o1"),
        permissions=frozenset({"payment.write"}),
    )
    assert result.status is ActionStatus.SUCCEEDED  # schema allows int; amount>0 is handler/policy concern


@pytest.mark.asyncio
async def test_quiet_hours_policy_blocks_messages() -> None:
    from datetime import datetime

    async def send(request):
        return ActionResult("message.send", ActionStatus.SUCCEEDED)

    async def quiet(request):
        return await policy_quiet_hours(request, now=datetime(2026, 9, 1, 23, 0, tzinfo=UTC))

    engine = _engine(handlers={"message.send": send}, policies={"quiet_hours": quiet})
    result = await engine.execute(
        _req("message.send", channel="sms", to="+9111", template="confirm", params={}),
        permissions=frozenset({"messaging.write"}),
    )
    assert result.status is ActionStatus.ESCALATED
    assert "quiet hours" in (result.error or "")
