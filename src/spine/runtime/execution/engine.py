"""The Execution Engine: authoritative execution of an approved Decision.

The only code path that writes state. It guarantees, in order:

    1. single ownership — claims a lease; a concurrent worker is fenced (``AlreadyExecuted``)
    2. staleness       — an expired ``StateSnapshot`` is rejected (``StaleDecision``)
    3. transition      — builds the domain aggregate and performs the (validated) transition
    4. commit          — persists via the repository; the *database* is the final authority
                        (idempotency key → exactly-once-in-effect; exclusion constraint → no double-booking)

At-least-once delivery + idempotent effects + execution ownership = exactly-once-in-effect.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from spine.domain.audit import ActionExecution
from spine.domain.booking import Booking
from spine.domain.errors import InvalidArguments, InvalidDecision, StaleDecision
from spine.domain.events import OutboxEvent
from spine.domain.execution import ExecutionOutcome, ExecutionState
from spine.domain.time import TimeWindow
from spine.ports.repositories import BookingRepository
from spine.runtime.decision.decision import Decision, Disposition
from spine.runtime.execution.claim import AlreadyExecuted, ClaimStore


def generate_confirmation_code() -> str:
    return f"DM-{uuid.uuid4().hex[:6].upper()}"


@dataclass(frozen=True)
class ExecutionResult:
    booking: Booking
    state: ExecutionState = ExecutionState.COMPLETED
    outcome: ExecutionOutcome = ExecutionOutcome.SUCCEEDED


class ExecutionEngine:
    def __init__(
        self,
        repository: BookingRepository,
        claims: ClaimStore,
        owner: str = "worker-1",
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._repo = repository
        self._claims = claims
        self._owner = owner
        self._now = now or (lambda: datetime.now(UTC))

    async def execute(self, decision: Decision, arguments: dict[str, Any]) -> ExecutionResult:
        # Refuse to execute anything that was not an approved, in-scope decision.
        # This closes the "construct a fake Decision / bypass the Decision Engine" path.
        if decision.disposition is not Disposition.AUTOMATIC:
            raise InvalidDecision(f"decision not approved: {decision.disposition.value}")
        if decision.capability != "booking.create":
            raise InvalidDecision(f"this engine executes booking.create, got {decision.capability!r}")
        claim = await self._claims.acquire(decision.idempotency_key, self._owner)
        if claim is None:
            raise AlreadyExecuted(f"decision {decision.idempotency_key} is already being executed")
        try:
            if decision.state_snapshot.is_expired(self._now()):
                raise StaleDecision("state snapshot is expired")
            booking = self._build_booking(decision, arguments).confirm(generate_confirmation_code())
            event = OutboxEvent(
                "BookingCreated",
                {"resource_id": str(booking.resource_id), "confirmation_code": booking.confirmation_code},
            )
            action = ActionExecution(
                capability=decision.capability,
                capability_version=decision.version,
                disposition=decision.disposition.value,
                outcome="CONFIRMED",
                actor_id=decision.actor_id,
                reasons=tuple(reason.code for reason in decision.reasons),
                decision_id=decision.decision_id,
                decision_fingerprint=decision.fingerprint,
            )
            persisted = await self._repo.insert(
                booking, decision.idempotency_key, outbox=event, action=action,
                expected_versions=decision.state_snapshot.aggregate_versions,
            )
            return ExecutionResult(booking=persisted)
        finally:
            await self._claims.release(claim)

    def _build_booking(self, decision: Decision, arguments: dict[str, Any]) -> Booking:
        resource_id = arguments.get("resource_id")
        window = arguments.get("window")
        if not isinstance(resource_id, UUID) or not isinstance(window, TimeWindow):
            raise InvalidArguments("booking.create requires resource_id (UUID) and window (TimeWindow)")
        return Booking(tenant_id=decision.tenant_id, resource_id=resource_id, window=window)
