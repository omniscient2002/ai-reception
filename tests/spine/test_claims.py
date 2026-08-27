"""DB-backed execution-claim tests (multi-worker racing, lease expiry, stale tokens)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from spine.infra.claims import PostgresClaimStore
from spine.runtime.execution.claim import InMemoryClaimStore


async def _assert_claim_contract(store) -> None:
    """Both claim-store implementations must satisfy the same behavioral contract."""
    c1 = await store.acquire("k", "w1")
    assert c1 is not None
    assert await store.acquire("k", "w2") is None  # exclusive while leased
    await store.release(c1)
    assert await store.acquire("k", "w2") is not None  # re-acquirable after release


@pytest.mark.asyncio
async def test_inmemory_claim_contract() -> None:
    await _assert_claim_contract(InMemoryClaimStore())


@pytest.mark.asyncio
async def test_postgres_claim_contract(spine_session_factory) -> None:
    await _assert_claim_contract(PostgresClaimStore(spine_session_factory))


@pytest.mark.asyncio
async def test_two_workers_race_for_same_decision(spine_session_factory) -> None:
    worker_a = PostgresClaimStore(spine_session_factory)
    worker_b = PostgresClaimStore(spine_session_factory)

    claim_a = await worker_a.acquire("decision-1", "worker-a")
    claim_b = await worker_b.acquire("decision-1", "worker-b")
    assert claim_a is not None
    assert claim_b is None  # worker B loses the race

    await worker_a.release(claim_a)
    claim_b2 = await worker_b.acquire("decision-1", "worker-b")
    assert claim_b2 is not None  # after release, B can acquire


@pytest.mark.asyncio
async def test_lease_expiry_allows_takeover(spine_session_factory) -> None:
    now = [datetime.now(UTC)]
    store = PostgresClaimStore(spine_session_factory, now=lambda: now[0])

    c1 = await store.acquire("decision-1", "worker-1", lease_seconds=1)
    assert c1 is not None
    assert await store.acquire("decision-1", "worker-2", lease_seconds=1) is None  # still leased
    now[0] += timedelta(seconds=2)
    c2 = await store.acquire("decision-1", "worker-2", lease_seconds=1)
    assert c2 is not None  # takeover after lease expiry
    assert c2.fencing_token != c1.fencing_token


@pytest.mark.asyncio
async def test_stale_fencing_token_cannot_release(spine_session_factory) -> None:
    now = [datetime.now(UTC)]
    store = PostgresClaimStore(spine_session_factory, now=lambda: now[0])

    c1 = await store.acquire("decision-1", "worker-1", lease_seconds=1)
    assert c1 is not None
    now[0] += timedelta(seconds=2)
    c2 = await store.acquire("decision-1", "worker-2", lease_seconds=1)  # worker-2 takes over
    assert c2 is not None

    # worker-1's OLD claim (stale token) must NOT release worker-2's live claim
    await store.release(c1)
    assert await store.acquire("decision-1", "worker-3") is None  # worker-2 still holds it


@pytest.mark.asyncio
async def test_worker_crash_then_reclaim(spine_session_factory) -> None:
    now = [datetime.now(UTC)]
    store = PostgresClaimStore(spine_session_factory, now=lambda: now[0])

    c1 = await store.acquire("decision-1", "crashed-worker", lease_seconds=1)
    assert c1 is not None
    # crashed worker never releases; lease expires
    now[0] += timedelta(seconds=2)
    c2 = await store.acquire("decision-1", "recovering-worker", lease_seconds=30)
    assert c2 is not None
