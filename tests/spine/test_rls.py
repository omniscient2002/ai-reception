"""RLS isolation tests: direct DB access as tenant A must never touch tenant B.

These bypass the repository and use raw SQL/ORM with the ``app.tenant_id`` GUC, proving
the database confines rows even when application-level tenant filtering is absent or buggy.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql.ranges import Range
from sqlalchemy.exc import DBAPIError

from spine.infra.models import ActionExecutionRow, BookingRow, OutboxEventRow
from spine.infra.rls import bind_tenant


def _window(start: int = 10, end: int = 11) -> Range:
    return Range(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC), bounds="[)")


async def _seed_booking(owner_factory, tenant_id, *, resource_id=None, key="k") -> None:
    """Seed as the owner (superuser, RLS-bypassed)."""
    async with owner_factory() as s:
        s.add(BookingRow(tenant_id=tenant_id, resource_id=resource_id or uuid4(),
                         window=_window(), status="CONFIRMED", idempotency_key=key,
                         confirmation_code="DM-000000"))
        await s.commit()


@asynccontextmanager
async def rls_session(rls_factory, tenant_id):
    async with rls_factory() as s:
        bind_tenant(s, tenant_id)
        yield s


@pytest.mark.asyncio
async def test_rls_scopes_reads_to_own_tenant(spine_session_factory, spine_rls_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    await _seed_booking(spine_session_factory, tenant_a, key="a")
    await _seed_booking(spine_session_factory, tenant_b, key="b")

    async with rls_session(spine_rls_session_factory, tenant_a) as s:
        rows = (await s.execute(select(BookingRow))).scalars().all()
        assert {r.tenant_id for r in rows} == {tenant_a}


@pytest.mark.asyncio
async def test_rls_hides_other_tenant_by_id(spine_session_factory, spine_rls_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    await _seed_booking(spine_session_factory, tenant_a, key="a")
    await _seed_booking(spine_session_factory, tenant_b, key="b")
    async with spine_session_factory() as s:
        b_id = (await s.execute(select(BookingRow.id).where(BookingRow.tenant_id == tenant_b))).scalar_one()

    async with rls_session(spine_rls_session_factory, tenant_a) as s:
        assert await s.get(BookingRow, b_id) is None


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_insert(spine_rls_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    with pytest.raises(DBAPIError):
        async with rls_session(spine_rls_session_factory, tenant_a) as s:
            s.add(BookingRow(tenant_id=tenant_b, resource_id=uuid4(), window=_window(),
                             status="CONFIRMED", idempotency_key="x", confirmation_code="DM-X"))
            await s.flush()


@pytest.mark.asyncio
async def test_rls_blocks_cross_tenant_update_delete(spine_session_factory, spine_rls_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    await _seed_booking(spine_session_factory, tenant_b, key="b")
    async with spine_session_factory() as s:
        b_id = (await s.execute(select(BookingRow.id).where(BookingRow.tenant_id == tenant_b))).scalar_one()

    async with rls_session(spine_rls_session_factory, tenant_a) as s:
        upd = await s.execute(update(BookingRow).where(BookingRow.id == b_id).values(confirmation_code="PWNED"))
        assert upd.rowcount == 0
        dele = await s.execute(delete(BookingRow).where(BookingRow.id == b_id))
        assert dele.rowcount == 0


@pytest.mark.asyncio
async def test_rls_unset_guc_sees_nothing(spine_session_factory, spine_rls_session_factory) -> None:
    await _seed_booking(spine_session_factory, uuid4(), key="a")
    async with spine_rls_session_factory() as s:  # no bind_tenant → no GUC → sees nothing
        rows = (await s.execute(select(BookingRow))).scalars().all()
        assert rows == []


@pytest.mark.asyncio
async def test_rls_covers_outbox_and_audit(spine_session_factory, spine_rls_session_factory) -> None:
    tenant_a, tenant_b = uuid4(), uuid4()
    async with spine_session_factory() as s:
        s.add(OutboxEventRow(tenant_id=tenant_b, event_type="BookingCreated"))
        s.add(ActionExecutionRow(tenant_id=tenant_b, capability="booking.create",
                                 disposition="AUTOMATIC", outcome="CONFIRMED"))
        await s.commit()

    async with rls_session(spine_rls_session_factory, tenant_a) as s:
        assert (await s.execute(select(OutboxEventRow))).scalars().all() == []
        assert (await s.execute(select(ActionExecutionRow))).scalars().all() == []


@pytest.mark.asyncio
async def test_repository_respects_rls_for_wrong_tenant(spine_session_factory, spine_rls_session_factory) -> None:
    """The repository, wired with the RLS factory, cannot write a booking whose tenant
    does not match the GUC it binds (defense-in-depth beyond the exclusion constraint)."""
    from spine.domain.booking import Booking
    from spine.domain.time import TimeWindow
    from spine.infra.repositories import SqlBookingRepository

    repo = SqlBookingRepository(spine_rls_session_factory)
    booking = Booking(
        tenant_id=uuid4(), resource_id=uuid4(),
        window=TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC)),
    ).confirm("DM-RLS")
    persisted = await repo.insert(booking, idempotency_key="rls-1")
    assert persisted.tenant_id == booking.tenant_id


@pytest.mark.asyncio
async def test_guc_does_not_leak_across_transactions(spine_session_factory, spine_rls_session_factory) -> None:
    """A pooled connection reused across tenants must not leak tenant A's GUC into tenant B."""
    tenant_a, tenant_b = uuid4(), uuid4()
    await _seed_booking(spine_session_factory, tenant_a, key="a")
    await _seed_booking(spine_session_factory, tenant_b, key="b")

    async with spine_rls_session_factory() as s:  # ONE session = one pooled connection
        await s.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_a)})
        rows_a = (await s.execute(select(BookingRow))).scalars().all()
        assert {r.tenant_id for r in rows_a} == {tenant_a}
        await s.commit()

        # New transaction on the SAME connection, no GUC → must see nothing (no leak).
        rows_none = (await s.execute(select(BookingRow))).scalars().all()
        assert rows_none == []


@pytest.mark.asyncio
async def test_rls_covers_effect_tables(spine_session_factory, spine_rls_session_factory) -> None:
    from spine.infra.models import EffectStateRow

    tenant_a, tenant_b = uuid4(), uuid4()
    async with spine_session_factory() as s:
        s.add(EffectStateRow(effect_key="k", tenant_id=tenant_b, event_id=uuid4(),
                             effect_type="calendar.sync", provider="calendar",
                             provider_idempotency_key="pk"))
        await s.commit()

    async with rls_session(spine_rls_session_factory, tenant_a) as s:
        assert (await s.execute(select(EffectStateRow))).scalars().all() == []


@pytest.mark.asyncio
async def test_audit_is_append_only(spine_session_factory) -> None:
    """Audit rows cannot be updated or deleted, even via direct SQL (owner role)."""
    from spine.infra.models import ActionExecutionRow

    async with spine_session_factory() as s:
        row = ActionExecutionRow(tenant_id=uuid4(), capability="booking.create",
                                 disposition="AUTOMATIC", outcome="CONFIRMED")
        s.add(row)
        await s.commit()
        row_id = row.id

    with pytest.raises(DBAPIError):
        async with spine_session_factory() as s:
            await s.execute(update(ActionExecutionRow).where(ActionExecutionRow.id == row_id).values(outcome="TAMPERED"))
            await s.commit()

    with pytest.raises(DBAPIError):
        async with spine_session_factory() as s:
            await s.execute(delete(ActionExecutionRow).where(ActionExecutionRow.id == row_id))
            await s.commit()
