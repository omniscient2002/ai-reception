"""Reconciliation: settle UNKNOWN effects by reading the provider's actual state.

Reconciliation is idempotent (running it twice yields the same final state and never
duplicates an external effect) and bounded (a cap on attempts, then HUMAN_REVIEW/ESCALATED).
It never blind-retries an ambiguous outcome — it queries the provider via ``read_observed``.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from spine.domain.effects import ReconciliationVerdict
from spine.infra.effects_repo import (
    DONE,
    FAILED,
    EffectAttemptRepository,
    EffectStateRepository,
    reconstruct_intent,
)
from spine.infra.models import EffectStateRow
from spine.ports.effects import EffectObserver


class Reconciler:
    def __init__(
        self,
        states: EffectStateRepository,
        attempts: EffectAttemptRepository,
        observer: EffectObserver,
        now: Callable[[], datetime] | None = None,
        backoff_seconds: int = 30,
    ) -> None:
        self._states = states
        self._attempts = attempts
        self._observer = observer
        self._now = now or (lambda: datetime.now(UTC))
        self._backoff = backoff_seconds

    async def reconcile(self, limit: int = 100) -> int:
        due = await self._states.poll_reconciliation(self._now(), limit)
        settled = 0
        for state in due:
            if await self._reconcile_one(state):
                settled += 1
        return settled

    async def escalate_exhausted(self) -> int:
        rows = await self._states.poll_exhausted()
        for row in rows:
            await self._states.escalate(row.effect_key, self._now())
        return len(rows)

    async def _reconcile_one(self, state: EffectStateRow) -> bool:
        claimed = await self._states.claim_reconciliation(state.effect_key, self._now(), self._backoff)
        if not claimed:
            return False
        intent = reconstruct_intent(state, self._now())
        provider_reference = await self._attempts.latest_reference(state.effect_key)
        try:
            outcome = await self._observer.read_observed(intent, provider_reference)
        except Exception:
            # reconciliation itself failed → stay in the current status; the bounded counter
            # (already incremented by claim_reconciliation) drives escalation to human review.
            return True

        await self._attempts.append(
            tenant_id=state.tenant_id, effect_key=state.effect_key,
            attempt_number=state.reconciliation_attempts + 1,
            observed_status=f"RECONCILED:{outcome.verdict.value}",
            provider_reference=outcome.provider_reference, detail=outcome.detail,
        )
        if outcome.verdict is ReconciliationVerdict.MATCH:
            await self._states.settle_reconciliation(state.effect_key, status=DONE)
        elif outcome.verdict is ReconciliationVerdict.FAILED:
            await self._states.settle_reconciliation(state.effect_key, status=FAILED)
        elif outcome.verdict is ReconciliationVerdict.DRIFT:
            # object exists but mismatched / wrong owner → never treat as success; surface to a human.
            await self._states.escalate(state.effect_key, self._now())
        elif outcome.verdict is ReconciliationVerdict.MISSING:
            # object definitively absent → the effect did not occur; settle as FAILED (human can re-run).
            await self._states.settle_reconciliation(state.effect_key, status=FAILED)
        else:  # UNKNOWN → keep the current status (in flight); the bounded counter handles escalation.
            await self._states.settle_reconciliation(state.effect_key, status=state.status)
        return True
