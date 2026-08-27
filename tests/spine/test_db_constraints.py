"""DB tests: the database enforces booking correctness independently of the app."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.dialects.postgresql.ranges import Range
from sqlalchemy.exc import IntegrityError

from spine.infra.models import BookingRow


def _window(start_hour: int, end_hour: int) -> Range:
    start = datetime(2026, 8, 27, start_hour, tzinfo=UTC)
    end = datetime(2026, 8, 27, end_hour, tzinfo=UTC)
    return Range(start, end, bounds="[)")


def _row(*, tenant_id: uuid4 | None = None, resource_id: uuid4 | None = None,
          window: Range | None = None, key: str | None = None, status: str = "HELD") -> BookingRow:
    return BookingRow(
        tenant_id=tenant_id or uuid4(),
        resource_id=resource_id or uuid4(),
        window=window or _window(10, 11),
        idempotency_key=key or str(uuid4()),
        status=status,
    )


@pytest.mark.asyncio
async def test_exclusion_constraint_blocks_overlap(spine_session) -> None:
    resource = uuid4()
    spine_session.add(_row(resource_id=resource, window=_window(10, 12), key="k1"))
    await spine_session.commit()

    spine_session.add(_row(resource_id=resource, window=_window(11, 13), key="k2"))
    with pytest.raises(IntegrityError) as exc:
        await spine_session.commit()
    assert "spine_no_double_booking" in str(exc.value.orig)
    await spine_session.rollback()


@pytest.mark.asyncio
async def test_adjacent_windows_do_not_conflict(spine_session) -> None:
    resource = uuid4()
    spine_session.add(_row(resource_id=resource, window=_window(10, 11), key="k1"))
    await spine_session.commit()
    spine_session.add(_row(resource_id=resource, window=_window(11, 12), key="k2"))
    await spine_session.commit()  # no exception


@pytest.mark.asyncio
async def test_different_resource_no_conflict(spine_session) -> None:
    spine_session.add(_row(resource_id=uuid4(), window=_window(10, 12), key="k1"))
    await spine_session.commit()
    spine_session.add(_row(resource_id=uuid4(), window=_window(10, 12), key="k2"))
    await spine_session.commit()  # no exception


@pytest.mark.asyncio
async def test_cancelled_booking_frees_slot(spine_session) -> None:
    resource = uuid4()
    b1 = _row(resource_id=resource, window=_window(10, 12), key="k1", status="CONFIRMED")
    spine_session.add(b1)
    await spine_session.commit()

    b1.status = "CANCELLED"
    await spine_session.commit()

    b2 = _row(resource_id=resource, window=_window(11, 13), key="k2", status="CONFIRMED")
    spine_session.add(b2)
    await spine_session.commit()  # no exception: cancelled booking freed the slot


@pytest.mark.asyncio
async def test_idempotency_key_unique_per_tenant(spine_session) -> None:
    tenant = uuid4()
    spine_session.add(_row(tenant_id=tenant, key="dup"))
    await spine_session.commit()

    spine_session.add(_row(tenant_id=tenant, key="dup"))
    with pytest.raises(IntegrityError) as exc:
        await spine_session.commit()
    assert "uq_spine_bookings_idempotency" in str(exc.value.orig)
    await spine_session.rollback()


@pytest.mark.asyncio
async def test_same_idempotency_key_different_tenant_ok(spine_session) -> None:
    spine_session.add(_row(tenant_id=uuid4(), key="dup"))
    await spine_session.commit()
    spine_session.add(_row(tenant_id=uuid4(), key="dup"))
    await spine_session.commit()  # no exception: uniqueness is per-tenant
