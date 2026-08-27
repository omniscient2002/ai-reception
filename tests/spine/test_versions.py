"""Generic state-version validation tests.

The ``StateSnapshot.aggregate_versions`` mechanism is enforced atomically in the repository:
a decision whose aggregate version no longer matches is rejected (``StaleDecision``), and each
successful mutation bumps the guarded version. These tests use booking and an unrelated
aggregate key family to prove the mechanism is genuinely generic, not booking-specific.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from spine.domain.aggregate import AggregateRef
from spine.domain.booking import Booking
from spine.domain.errors import StaleDecision
from spine.domain.time import TimeWindow
from spine.infra.repositories import SqlBookingRepository


def _window(start: int = 10, end: int = 11) -> TimeWindow:
    return TimeWindow(datetime(2026, 8, 27, start, tzinfo=UTC), datetime(2026, 8, 27, end, tzinfo=UTC))


def _booking(tenant_id, resource_id, start=10, end=11) -> Booking:
    return Booking(tenant_id=tenant_id, resource_id=resource_id, window=_window(start, end))


@pytest.mark.asyncio
async def test_stale_aggregate_version_rejected(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    ref = AggregateRef("resource", resource)

    # first booking: version 0 → commits and bumps to 1
    await repo.insert(_booking(tenant, resource, 10, 11).confirm("DM-1"), "k1",
                      expected_versions=frozenset({(ref, 0)}))

    # second booking: a stale snapshot still expects version 0, but the aggregate moved.
    # (Different window, so the exclusion constraint does NOT fire — the version check alone rejects it.)
    with pytest.raises(StaleDecision):
        await repo.insert(_booking(tenant, resource, 12, 13).confirm("DM-2"), "k2",
                          expected_versions=frozenset({(ref, 0)}))


@pytest.mark.asyncio
async def test_fresh_aggregate_version_succeeds(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    ref = AggregateRef("resource", resource)

    await repo.insert(_booking(tenant, resource, 10, 11).confirm("DM-1"), "k1",
                      expected_versions=frozenset({(ref, 0)}))
    # fresh snapshot observes version 1 (post-bump) → succeeds
    await repo.insert(_booking(tenant, resource, 12, 13).confirm("DM-2"), "k2",
                      expected_versions=frozenset({(ref, 1)}))


@pytest.mark.asyncio
async def test_version_validation_is_generic(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    # An unrelated aggregate key family (e.g. inventory) demonstrates the mechanism is generic.
    ref = AggregateRef("inventory", uuid4())

    await repo.insert(_booking(tenant, resource).confirm("DM-1"), "k1",
                      expected_versions=frozenset({(ref, 0)}))
    with pytest.raises(StaleDecision):
        await repo.insert(_booking(tenant, resource, 12, 13).confirm("DM-2"), "k2",
                          expected_versions=frozenset({(ref, 0)}))


@pytest.mark.asyncio
async def test_no_expected_versions_is_unaffected(spine_session_factory) -> None:
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    # No versions declared → no version check (backward compatible with the plain path).
    await repo.insert(_booking(tenant, resource).confirm("DM-1"), "k1")
    await repo.insert(_booking(tenant, resource, 12, 13).confirm("DM-2"), "k2")


@pytest.mark.asyncio
async def test_unrelated_aggregate_version_does_not_invalidate(spine_session_factory) -> None:
    """Version comparison is per-key: a change to an unrelated aggregate must not invalidate."""
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource_a = uuid4()
    resource_b = uuid4()

    # bump an unrelated aggregate (resource:B)
    await repo.insert(_booking(tenant, resource_b).confirm("DM-B"), "k-b",
                      expected_versions=frozenset({(AggregateRef("resource", resource_b), 0)}))

    # resource:A's version is untouched → a decision on resource:A version 0 is still valid
    await repo.insert(_booking(tenant, resource_a).confirm("DM-A"), "k-a",
                      expected_versions=frozenset({(AggregateRef("resource", resource_a), 0)}))


@pytest.mark.asyncio
async def test_replay_of_versioned_decision_is_idempotent(spine_session_factory) -> None:
    """Regression: replaying a decision (whose snapshot carried a version number that has
    since been bumped) must return the existing booking, NOT raise StaleDecision."""
    repo = SqlBookingRepository(spine_session_factory)
    tenant = uuid4()
    resource = uuid4()
    ref = AggregateRef("resource", resource)

    booking = _booking(tenant, resource).confirm("DM-1")
    first = await repo.insert(booking, "k", expected_versions=frozenset({(ref, 0)}))
    # Replay the SAME request with the SAME (now-stale) version expectation → idempotent return.
    second = await repo.insert(booking, "k", expected_versions=frozenset({(ref, 0)}))
    assert first.id == second.id


@pytest.mark.asyncio
async def test_malformed_aggregate_ref_rejected() -> None:
    with pytest.raises(ValueError):
        AggregateRef("", uuid4())
    with pytest.raises(ValueError):
        AggregateRef("bad:kind", uuid4())
