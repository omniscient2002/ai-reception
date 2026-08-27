"""Repository behavior: idempotent create + conflict detection."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from spine.domain.booking import Booking
from spine.domain.errors import SlotConflict
from spine.domain.time import TimeWindow
from spine.infra.repositories import SqlBookingRepository


def _booking(*, tenant_id: uuid4 | None = None, resource_id: uuid4 | None = None, start: int = 10, end: int = 11) -> Booking:
    return Booking(
        tenant_id=tenant_id or uuid4(),
        resource_id=resource_id or uuid4(),
        window=TimeWindow(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC)),
    )


@pytest.mark.asyncio
async def test_insert_assigns_id(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    persisted = await repo.insert(_booking(), idempotency_key="k1")
    assert persisted.id is not None
    assert persisted.status.value == "HELD"


@pytest.mark.asyncio
async def test_duplicate_key_returns_existing(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    first = await repo.insert(_booking(tenant_id=tenant, resource_id=resource), idempotency_key="dup")
    second = await repo.insert(_booking(tenant_id=tenant, resource_id=resource), idempotency_key="dup")
    assert first.id == second.id


@pytest.mark.asyncio
async def test_overlap_raises_slot_conflict(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    resource = uuid4()
    await repo.insert(_booking(resource_id=resource, start=10, end=12), idempotency_key="k1")
    with pytest.raises(SlotConflict):
        await repo.insert(_booking(resource_id=resource, start=11, end=13), idempotency_key="k2")


@pytest.mark.asyncio
async def test_adjacent_windows_both_insert(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    resource = uuid4()
    await repo.insert(_booking(resource_id=resource, start=10, end=11), idempotency_key="k1")
    await repo.insert(_booking(resource_id=resource, start=11, end=12), idempotency_key="k2")
