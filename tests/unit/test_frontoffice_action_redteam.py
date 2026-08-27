"""Phase 5 red-team: adversarial attacks against the action engine + turn fencing."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest

from frontoffice.actions import ACTIONS, policy_appointment_bookable
from frontoffice.domain.action import ActionRequest, ActionStatus, derive_action_idempotency_key
from frontoffice.infra.action_engine import ActionEngine


class _R:
    def get(self, name):
        return ACTIONS.get(name)


def _engine(handlers=None, policies=None):
    return ActionEngine(_R(), handlers or {}, policies)


def _req(name, **args) -> ActionRequest:
    return ActionRequest(name, args, uuid4(), trace_id="t")


def _req_t(tenant, name, **args) -> ActionRequest:
    return ActionRequest(name, args, tenant, trace_id="t")


# --- malformed / hostile handler results ---

@pytest.mark.asyncio
async def test_handler_returning_none_is_unknown_not_crash() -> None:
    async def broken(request):
        return None  # malformed authoritative result

    engine = _engine(handlers={"calendar.book": broken})
    result = await engine.execute(
        _req("calendar.book", resource_id="r", window_start="2026-09-01T10:00:00", window_end="2026-09-01T10:30:00"),
        permissions=frozenset({"calendar.write"}),
    )
    assert result.status is ActionStatus.UNKNOWN  # fail-safe, never crash, never success


@pytest.mark.asyncio
async def test_handler_returning_wrong_type_is_unknown() -> None:
    async def broken(request):
        return {"status": "SUCCEEDED"}  # not an ActionResult

    engine = _engine(handlers={"calendar.book": broken})
    result = await engine.execute(
        _req("calendar.book", resource_id="r", window_start="2026-09-01T10:00:00", window_end="2026-09-01T10:30:00"),
        permissions=frozenset({"calendar.write"}),
    )
    assert result.status is ActionStatus.UNKNOWN


# --- policy / window validation ---

@pytest.mark.asyncio
async def test_inverted_window_rejected_by_policy() -> None:
    engine = _engine(policies={"appointment_bookable": policy_appointment_bookable})
    result = await engine.execute(
        _req("calendar.book", resource_id="r", window_start="2026-09-01T10:00:00", window_end="2026-09-01T09:00:00"),
        permissions=frozenset({"calendar.write"}),
    )
    assert result.status is ActionStatus.ESCALATED
    assert "invalid window" in (result.error or "")


@pytest.mark.asyncio
async def test_business_hours_boundary_rejected() -> None:
    engine = _engine(policies={"appointment_bookable": policy_appointment_bookable})
    result = await engine.execute(
        _req("calendar.book", resource_id="r", window_start="2026-09-01T17:30:00", window_end="2026-09-01T18:30:00"),
        permissions=frozenset({"calendar.write"}),
    )
    assert result.status is ActionStatus.ESCALATED


# --- idempotency / replay ---

@pytest.mark.asyncio
async def test_replay_same_action_yields_same_idempotency_key() -> None:
    seen: list[str] = []

    async def book(request):
        from frontoffice.domain.action import ActionResult

        seen.append(derive_action_idempotency_key(request.tenant_id, "calendar.book", request.arguments))
        return ActionResult("calendar.book", ActionStatus.SUCCEEDED)

    engine = _engine(handlers={"calendar.book": book})
    tenant = uuid4()
    args = {"resource_id": "r", "window_start": "2026-09-01T10:00:00", "window_end": "2026-09-01T10:30:00"}
    r1 = await engine.execute(_req_t(tenant, "calendar.book", **args), permissions=frozenset({"calendar.write"}))
    r2 = await engine.execute(_req_t(tenant, "calendar.book", **args), permissions=frozenset({"calendar.write"}))
    assert r1.idempotency_key == r2.idempotency_key  # replay → same key
    assert seen[0] == seen[1]


@pytest.mark.asyncio
async def test_duplicate_concurrent_actions_share_key() -> None:
    """Concurrent identical requests carry the same idempotency key (the spine dedupes)."""
    keys: list[str] = []

    async def send(request):
        keys.append(derive_action_idempotency_key(request.tenant_id, "message.send", request.arguments))
        from frontoffice.domain.action import ActionResult

        return ActionResult("message.send", ActionStatus.PENDING)

    engine = _engine(handlers={"message.send": send})
    tenant = uuid4()
    args = {"channel": "sms", "to": "+9111", "template": "confirm", "params": {}}
    results = await asyncio.gather(*[
        engine.execute(_req_t(tenant, "message.send", **args), permissions=frozenset({"messaging.write"})) for _ in range(20)
    ])
    assert all(r.status is ActionStatus.PENDING for r in results)
    assert len(set(k for k in keys)) == 1  # one logical key


# --- authorization is independent of the model ---

@pytest.mark.asyncio
async def test_model_claim_of_authorization_has_no_effect() -> None:
    """A request carrying an 'authorized' hint is still rejected without real permissions."""
    result = await _engine().execute(
        _req("calendar.book", resource_id="r", window_start="2026-09-01T10:00:00", window_end="2026-09-01T10:30:00",
             authorized=True, role="admin"),
        permissions=frozenset({"knowledge.read"}),
    )
    assert result.status is ActionStatus.FAILED
    assert "unauthorized" in (result.error or "")
