"""The booking use case: identity → idempotency → snapshot → Decision → Execution → guarded reply.

The public entry point takes an ``AuthenticatedIdentity`` (identity only) and derives the
authorization context via ``AuthorizationService``; it captures the ``StateSnapshot`` from
authoritative state via a ``SnapshotProvider``; and it checks idempotency *before* deciding
so an at-least-once replay returns the existing effect rather than re-deciding against a
now-taken slot. A caller cannot inject permissions, trust, or a forged snapshot.
"""

from __future__ import annotations

from dataclasses import dataclass

from spine.capabilities.registry import CapabilityResolver
from spine.domain.booking import Booking
from spine.domain.errors import SlotConflict, StaleDecision
from spine.ports.repositories import BookingRepository
from spine.ports.snapshot import SnapshotProvider
from spine.runtime.decision.authorization import AuthorizationService
from spine.runtime.decision.context import AuthenticatedIdentity
from spine.runtime.decision.decision import Decision, Disposition
from spine.runtime.decision.engine import DecisionEngine, derive_idempotency_key
from spine.runtime.decision.proposal import Proposal
from spine.runtime.execution.engine import ExecutionEngine


def authoritative_confirmation(booking: Booking | None) -> str:
    """The zero-fabrication gate.

    A positive "confirmed" is emitted only when a committed booking carries a code;
    anything else falls back to a safe non-confirmation.
    """
    if booking is not None and booking.has_confirmation:
        return f"You're confirmed. Your code is {booking.confirmation_code}."
    return "I wasn't able to confirm that booking."


@dataclass(frozen=True)
class GuardedReply:
    text: str
    booking: Booking | None = None


class BookingService:
    def __init__(
        self,
        decision_engine: DecisionEngine,
        execution_engine: ExecutionEngine,
        authorization: AuthorizationService,
        snapshots: SnapshotProvider,
        capabilities: CapabilityResolver,
        repository: BookingRepository,
    ) -> None:
        self._decide = decision_engine
        self._execute = execution_engine
        self._authorization = authorization
        self._snapshots = snapshots
        self._capabilities = capabilities
        self._repository = repository

    async def book(self, proposal: Proposal, identity: AuthenticatedIdentity) -> GuardedReply:
        context = self._authorization.resolve(identity)  # server-derived, never caller-supplied

        # Idempotency pre-check (idempotency wins over availability/version): a replay of the
        # same logical request returns the existing effect instead of re-deciding.
        capability = self._capabilities.resolve(proposal.capability)
        if capability is not None and isinstance(proposal.arguments, dict):
            key = derive_idempotency_key(capability, proposal.arguments, identity.tenant_id)
            existing = await self._repository.find(identity.tenant_id, key)
            if existing is not None:
                return GuardedReply(authoritative_confirmation(existing), existing)

        snapshot = await self._snapshots.capture(identity.tenant_id, proposal)  # server-captured
        decision = self._decide.decide(proposal, snapshot, context)
        if decision.disposition is not Disposition.AUTOMATIC:
            return GuardedReply(self._denied_reply(decision))
        try:
            result = await self._execute.execute(decision, proposal.arguments)
        except SlotConflict:
            return GuardedReply("That time is no longer available — would you like a different one?")
        except StaleDecision:
            return GuardedReply("Let me double-check that time for you.")
        return GuardedReply(authoritative_confirmation(result.booking), result.booking)

    def _denied_reply(self, decision: Decision) -> str:
        if decision.disposition is Disposition.HUMAN_APPROVAL:
            return "I'll need to get a colleague to help with that."
        return "I can't do that right now."
