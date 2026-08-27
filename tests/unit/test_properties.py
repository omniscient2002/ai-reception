"""Property-based tests over the pure domain (fast, no DB).

Properties:
- window overlap is symmetric
- booking conflict (same resource) == window overlap
- different resources never conflict
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from hypothesis import given
from hypothesis import strategies as st

from spine.domain.booking import Booking
from spine.domain.time import TimeWindow


@st.composite
def time_windows(draw) -> TimeWindow:
    base = draw(st.datetimes(
        min_value=datetime(2000, 1, 1, tzinfo=UTC),
        max_value=datetime(2100, 1, 1, tzinfo=UTC),
        timezones=st.just(UTC),
    ))
    duration = draw(st.timedeltas(min_value=timedelta(seconds=1), max_value=timedelta(days=365)))
    return TimeWindow(base, base + duration)


@given(time_windows(), time_windows())
def test_overlaps_is_symmetric(a: TimeWindow, b: TimeWindow) -> None:
    assert a.overlaps(b) == b.overlaps(a)


@given(time_windows(), time_windows(), st.uuids())
def test_conflict_equals_overlap_for_same_resource(a: TimeWindow, b: TimeWindow, resource) -> None:
    ba = Booking(tenant_id=uuid4(), resource_id=resource, window=a)
    bb = Booking(tenant_id=uuid4(), resource_id=resource, window=b)
    assert ba.conflicts_with(bb) == a.overlaps(b)


@given(time_windows(), time_windows(), st.uuids(), st.uuids())
def test_different_resources_never_conflict(a: TimeWindow, b: TimeWindow, r1, r2) -> None:
    # resources are uuid4s; probability of collision is negligible but guard anyway
    if r1 == r2:
        return
    ba = Booking(tenant_id=uuid4(), resource_id=r1, window=a)
    bb = Booking(tenant_id=uuid4(), resource_id=r2, window=b)
    assert not ba.conflicts_with(bb)
