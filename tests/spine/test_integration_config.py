"""Integration-config materialization: trusted account binding + fail-safe behavior.

These tests prove that an effect's ``ProviderAccountRef`` is resolved from the tenant's
server-side integration config — never from the event payload — and that a missing, revoked,
wrong-provider, or cross-tenant integration fails safely (terminal FAILED, never dispatched).
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from spine.domain.effects import (
    EffectDefinition,
    EffectId,
    EffectResult,
    EffectStatus,
    ReconciliationOutcome,
    ReconciliationVerdict,
)
from spine.infra.dispatcher import Dispatcher
from spine.infra.effects_repo import EffectAttemptRepository, EffectStateRepository
from spine.infra.integrations import SqlIntegrationConfigRepository
from spine.infra.models import EffectStateRow, IntegrationConfigRow, OutboxEventRow
from spine.infra.rls import bind_tenant

MANIFEST = {"BookingCreated": (EffectDefinition("whatsapp.send", "whatsapp"),)}


class _RecordingHandler:
    def __init__(self) -> None:
        self.accounts: list[str] = []
        self.calls = 0

    async def handle(self, intent) -> EffectResult:
        self.calls += 1
        self.accounts.append(intent.account_ref.account_id)
        return EffectResult(intent.effect_id, EffectStatus.SUCCEEDED,
                            provider_reference=f"ref:{intent.effect_id.key}")

    async def read_observed(self, intent, provider_reference=None) -> ReconciliationOutcome:
        return ReconciliationOutcome(ReconciliationVerdict.MATCH)


async def _seed_config(spine_session_factory, tenant_id, provider, account_id, *, enabled=True) -> None:
    async with spine_session_factory() as s:
        s.add(IntegrationConfigRow(tenant_id=tenant_id, provider=provider,
                                   account_id=account_id, enabled=enabled))
        await s.commit()


async def _seed_event(spine_session_factory, tenant_id, *, payload=None) -> uuid4:
    async with spine_session_factory() as s:
        event = OutboxEventRow(tenant_id=tenant_id, event_type="BookingCreated",
                               payload=payload or {"to": "+919999999999"})
        s.add(event)
        await s.commit()
        return event.id


def _dispatcher(spine_session_factory, handler, *, integrations=None):
    states = EffectStateRepository(spine_session_factory)
    attempts = EffectAttemptRepository(spine_session_factory)
    return Dispatcher(states, attempts, handler, MANIFEST, spine_session_factory,
                      now=lambda: datetime.now(UTC), integrations=integrations)


async def _state(spine_session_factory, event_id) -> EffectStateRow | None:
    async with spine_session_factory() as s:
        key = EffectId(event_id, "whatsapp.send").key
        return await s.get(EffectStateRow, key)


async def _resolver(spine_session_factory) -> SqlIntegrationConfigRepository:
    return SqlIntegrationConfigRepository(spine_session_factory)


@pytest.mark.asyncio
async def test_config_resolves_account_id(spine_session_factory) -> None:
    tenant_id = uuid4()
    await _seed_config(spine_session_factory, tenant_id, "whatsapp", "wa-acct-1")
    event_id = await _seed_event(spine_session_factory, tenant_id)

    handler = _RecordingHandler()
    dispatcher = _dispatcher(spine_session_factory, handler, integrations=await _resolver(spine_session_factory))
    await dispatcher.materialize()

    state = await _state(spine_session_factory, event_id)
    assert state is not None and state.account_id == "wa-acct-1"

    await dispatcher.dispatch()
    assert handler.accounts == ["wa-acct-1"]  # the account reached the adapter


@pytest.mark.asyncio
async def test_payload_account_id_is_ignored_when_config_exists(spine_session_factory) -> None:
    """A caller-supplied account_id in the payload must not override the trusted config."""
    tenant_id = uuid4()
    await _seed_config(spine_session_factory, tenant_id, "whatsapp", "wa-config-acct")
    event_id = await _seed_event(spine_session_factory, tenant_id,
                                 payload={"to": "+919999999999", "account_id": "attacker-acct"})

    dispatcher = _dispatcher(spine_session_factory, _RecordingHandler(),
                             integrations=await _resolver(spine_session_factory))
    await dispatcher.materialize()

    state = await _state(spine_session_factory, event_id)
    assert state is not None
    assert state.account_id == "wa-config-acct"  # config wins, payload ignored


@pytest.mark.asyncio
async def test_missing_config_fails_safe(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory, uuid4())  # no config

    handler = _RecordingHandler()
    dispatcher = _dispatcher(spine_session_factory, handler,
                             integrations=await _resolver(spine_session_factory))
    await dispatcher.materialize()

    state = await _state(spine_session_factory, event_id)
    assert state is not None and state.status == "FAILED"
    assert "no integration configured" in (state.last_error or "")

    await dispatcher.dispatch()
    assert handler.calls == 0  # never dispatched


@pytest.mark.asyncio
async def test_revoked_config_fails_safe(spine_session_factory) -> None:
    tenant_id = uuid4()
    await _seed_config(spine_session_factory, tenant_id, "whatsapp", "wa-acct", enabled=False)
    event_id = await _seed_event(spine_session_factory, tenant_id)

    handler = _RecordingHandler()
    dispatcher = _dispatcher(spine_session_factory, handler,
                             integrations=await _resolver(spine_session_factory))
    await dispatcher.materialize()

    state = await _state(spine_session_factory, event_id)
    assert state is not None and state.status == "FAILED"
    assert "disabled" in (state.last_error or "")
    await dispatcher.dispatch()
    assert handler.calls == 0


@pytest.mark.asyncio
async def test_cross_tenant_config_is_not_resolved(spine_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    await _seed_config(spine_session_factory, tenant_b, "whatsapp", "b-acct")
    event_id = await _seed_event(spine_session_factory, tenant_a)  # A has no config

    dispatcher = _dispatcher(spine_session_factory, _RecordingHandler(),
                             integrations=await _resolver(spine_session_factory))
    await dispatcher.materialize()

    state = await _state(spine_session_factory, event_id)
    assert state is not None
    assert state.status == "FAILED"          # A's effect never resolves B's account
    assert state.account_id is None          # and never carries B's account id


@pytest.mark.asyncio
async def test_wrong_provider_config_fails_safe(spine_session_factory) -> None:
    tenant_id = uuid4()
    await _seed_config(spine_session_factory, tenant_id, "email", "email-acct")  # wrong provider
    event_id = await _seed_event(spine_session_factory, tenant_id)

    dispatcher = _dispatcher(spine_session_factory, _RecordingHandler(),
                             integrations=await _resolver(spine_session_factory))
    await dispatcher.materialize()

    state = await _state(spine_session_factory, event_id)
    assert state is not None and state.status == "FAILED"


@pytest.mark.asyncio
async def test_failed_materialization_is_idempotent(spine_session_factory) -> None:
    event_id = await _seed_event(spine_session_factory, uuid4())  # no config

    dispatcher = _dispatcher(spine_session_factory, _RecordingHandler(),
                             integrations=await _resolver(spine_session_factory))
    await dispatcher.materialize()
    await dispatcher.materialize()  # second run must be a no-op

    async with spine_session_factory() as s:
        key = EffectId(event_id, "whatsapp.send").key
        rows = (await s.execute(select(EffectStateRow).where(EffectStateRow.effect_key == key))).scalars().all()
        assert len(rows) == 1
        assert rows[0].status == "FAILED"


@pytest.mark.asyncio
async def test_dispatcher_without_resolver_leaves_account_unbound(spine_session_factory) -> None:
    """Without a wired resolver the account stays unbound (None → "primary"), never payload-supplied."""
    event_id = await _seed_event(spine_session_factory, uuid4(),
                                 payload={"to": "+919999999999", "account_id": "attacker-acct"})

    handler = _RecordingHandler()
    dispatcher = _dispatcher(spine_session_factory, handler)  # no resolver
    await dispatcher.materialize()

    state = await _state(spine_session_factory, event_id)
    assert state is not None
    assert state.account_id is None           # payload account_id is NOT trusted
    assert state.status == "PENDING"          # legacy default: materialized, awaiting dispatch

    await dispatcher.dispatch()
    assert handler.accounts == ["primary"]    # unbound → "primary"


@pytest.mark.asyncio
async def test_rls_covers_integration_configs(spine_session_factory, spine_rls_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    await _seed_config(spine_session_factory, tenant_a, "whatsapp", "a-acct")
    await _seed_config(spine_session_factory, tenant_b, "whatsapp", "b-acct")

    async with spine_rls_session_factory() as s:
        bind_tenant(s, tenant_a)
        rows = (await s.execute(select(IntegrationConfigRow))).scalars().all()
        assert {r.tenant_id for r in rows} == {tenant_a}
        assert {r.account_id for r in rows} == {"a-acct"}
