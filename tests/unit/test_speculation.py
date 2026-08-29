"""Unit tests for Phase 13 primitives: turn identity, speculation budget, interruption,
and cancel-tokened speculative execution."""

from __future__ import annotations

import asyncio

import pytest

from receptionist.conversation.interruption import Interruption
from receptionist.conversation.speculation import SpeculationBudget, run_speculative
from receptionist.conversation.turn_identity import TurnIdentity

# --- TurnIdentity ---


def test_turn_identity_generation_and_hypothesis():
    base = TurnIdentity(call_id="c1", turn_id="t1")
    gen = base.next_generation()
    assert gen.generation_id == 1
    assert base.same_turn(gen) and base.is_stale(gen)

    hyp = base.new_hypothesis("h2")
    assert hyp.hypothesis_id == "h2" and hyp.transcript_version == 1
    assert base.is_stale(hyp)


def test_turn_identity_isolation_across_turns():
    a = TurnIdentity(call_id="c1", turn_id="t1")
    b = TurnIdentity(call_id="c1", turn_id="t2")
    assert not a.same_turn(b)


# --- SpeculationBudget ---


def test_speculation_budget_limits_requests():
    b = SpeculationBudget(max_requests=2, max_wall_clock_ms=10_000)
    assert b.acquire_request() is True
    assert b.acquire_request() is True
    assert b.acquire_request() is False  # exhausted
    assert b.exhausted is True


def test_speculation_budget_token_limit():
    b = SpeculationBudget(max_requests=10, max_wall_clock_ms=10_000, max_tokens=3)
    b.record_tokens(3)
    assert b.token_exceeded is True
    assert b.exhausted is True


def test_speculation_budget_rejects_invalid():
    with pytest.raises(ValueError):
        SpeculationBudget(max_requests=0, max_wall_clock_ms=100)
    with pytest.raises(ValueError):
        SpeculationBudget(max_requests=1, max_wall_clock_ms=0)


@pytest.mark.asyncio
async def test_speculation_budget_lifetime():
    b = SpeculationBudget(max_requests=10, max_wall_clock_ms=1)
    await asyncio.sleep(0.01)
    assert b.lifetime_exceeded is True
    assert b.exhausted is True


# --- Interruption + run_speculative ---


@pytest.mark.asyncio
async def test_run_speculative_returns_result_when_uninterrupted():
    interruption = Interruption()
    cancelled, result = await run_speculative(
        lambda: asyncio.sleep(0, result="ok"), interruption=interruption
    )
    assert cancelled is False and result == "ok"


@pytest.mark.asyncio
async def test_run_speculative_cancels_on_interruption():
    interruption = Interruption()

    async def slow() -> str:
        await asyncio.sleep(10)
        return "never"

    async def request_later() -> None:
        await asyncio.sleep(0.01)
        interruption.request()

    (cancelled, result), _ = await asyncio.gather(
        run_speculative(slow, interruption=interruption),
        request_later(),
    )
    assert cancelled is True and result is None


@pytest.mark.asyncio
async def test_run_speculative_skips_when_budget_exhausted():
    interruption = Interruption()
    ran = False

    async def draft() -> str:
        nonlocal ran
        ran = True
        return "x"

    budget = SpeculationBudget(max_requests=1, max_wall_clock_ms=10_000)
    assert budget.acquire_request() is True  # consume the only slot
    cancelled, result = await run_speculative(draft, interruption=interruption, budget=budget)
    assert cancelled is True and result is None and ran is False
