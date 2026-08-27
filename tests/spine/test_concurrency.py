"""The 100-concurrent single-winner test.

One hundred coroutines attempt to book the same resource/window simultaneously. The
database exclusion constraint guarantees exactly one winner; the other 99 receive
``SlotConflict``.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from spine.domain.booking import Booking
from spine.domain.errors import SlotConflict
from spine.domain.time import TimeWindow
from spine.infra.models import BookingRow
from spine.infra.repositories import SqlBookingRepository


@pytest.mark.asyncio
async def test_100_concurrent_single_winner(spine_session_factory) -> None:
    resource_id = uuid4()
    window = TimeWindow(datetime(2026, 8, 27, 10, tzinfo=UTC), datetime(2026, 8, 27, 11, tzinfo=UTC))
    repo = SqlBookingRepository(spine_session_factory)

    results = await asyncio.gather(*[
        repo.insert(
            Booking(tenant_id=uuid4(), resource_id=resource_id, window=window),
            idempotency_key=f"key-{i}",
        )
        for i in range(100)
    ], return_exceptions=True)

    winners = [r for r in results if isinstance(r, Booking)]
    conflicts = [r for r in results if isinstance(r, SlotConflict)]
    unexpected = [r for r in results if not isinstance(r, (Booking, SlotConflict))]

    assert unexpected == [], f"unexpected results: {unexpected[:3]}"
    assert len(winners) == 1, f"expected exactly 1 winner, got {len(winners)}"
    assert len(conflicts) == 99, f"expected 99 conflicts, got {len(conflicts)}"

    async with spine_session_factory() as session:
        count = (await session.execute(
            select(func.count()).select_from(BookingRow).where(BookingRow.resource_id == resource_id)
        )).scalar_one()
    assert count == 1, "database must contain exactly one booking for the resource"
