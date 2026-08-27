"""The Decision Engine: pure, deterministic, side-effect-free.

Given a Proposal + StateSnapshot + ActorContext, decide whether the action may happen.
Stages run in order and fail closed on the first refusal:

    1. capability resolution  — unknown capability → DENIED
    2. trust                  — HUMAN_ONLY → HUMAN_APPROVAL; HIGH_RISK → DENIED
    3. authorization          — missing permission → DENIED
    4. policy                 — risk → disposition (CRITICAL → PROHIBITED, HIGH → HUMAN_APPROVAL)
    5. preconditions          — any failing precondition → DENIED (with reason)
    6. idempotency key        — derived deterministically from (tenant, capability, arguments)

No database, no network, no mutation. Unit-testable without either.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from spine.capabilities.registry import Capability, CapabilityResolver, Risk
from spine.domain.idempotency import IdempotencyIdentity
from spine.domain.time import TimeWindow
from spine.runtime.decision.context import ActorContext, TrustLevel
from spine.runtime.decision.decision import Decision, Disposition, Reason, Verdict
from spine.runtime.decision.proposal import Proposal
from spine.runtime.decision.snapshot import StateSnapshot

Precondition = Callable[[dict[str, Any], StateSnapshot], Verdict]


def _canonical(value: Any) -> str:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, TimeWindow):
        return f"[{value.start.isoformat()},{value.end.isoformat()})"
    if isinstance(value, datetime):
        return value.isoformat()
    return repr(value)


def derive_idempotency_identity(capability: Capability, arguments: dict[str, Any], tenant_id: UUID) -> IdempotencyIdentity:
    """The deterministic semantic identity of a mutating request: (tenant, capability, fingerprint).

    The fingerprint is a SHA-256 of a canonical serialization of the arguments, so field
    order and irrelevant metadata do not change it, while materially different semantics do.
    """
    canonical = ";".join(f"{key}={_canonical(arguments[key])}" for key in sorted(arguments, key=str))
    fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
    return IdempotencyIdentity(tenant_id=tenant_id, capability=capability.id, fingerprint=fingerprint)


def derive_idempotency_key(capability: Capability, arguments: dict[str, Any], tenant_id: UUID) -> str:
    """The stable storage key for an idempotency identity."""
    return derive_idempotency_identity(capability, arguments, tenant_id).key


def default_disposition(capability: Capability, _context: ActorContext) -> Disposition:
    """Policy: map risk to disposition. (Policy is data in the full design; this is the default.)"""
    if capability.risk is Risk.CRITICAL:
        return Disposition.PROHIBITED
    if capability.risk is Risk.HIGH:
        return Disposition.HUMAN_APPROVAL
    return Disposition.AUTOMATIC


class DecisionEngine:
    def __init__(
        self,
        capabilities: CapabilityResolver,
        preconditions: dict[str, Precondition],
        policy: Callable[[Capability, ActorContext], Disposition] = default_disposition,
    ) -> None:
        self._capabilities = capabilities
        self._preconditions = preconditions
        self._policy = policy

    def decide(self, proposal: Proposal, snapshot: StateSnapshot, context: ActorContext) -> Decision:
        # 0. reject malformed proposals before anything else can read their fields
        if not isinstance(proposal.arguments, dict):
            return self._result(Disposition.DENIED, proposal.capability, 0, Risk.LOW, snapshot, context,
                                Reason("INVALID_ARGUMENTS", "arguments must be a mapping"))
        # 1. capability resolution
        capability = self._capabilities.resolve(proposal.capability)
        if capability is None:
            return self._result(Disposition.DENIED, proposal.capability, 0, Risk.LOW, snapshot, context,
                                Reason("UNKNOWN_CAPABILITY", f"no capability {proposal.capability!r}"))

        # 2. trust
        if context.trust is TrustLevel.HUMAN_ONLY:
            return self._result(Disposition.HUMAN_APPROVAL, capability.id, capability.version, capability.risk,
                                snapshot, context, Reason("TRUST_HUMAN_ONLY", "interaction is human-only"),
                                approvals=("human",))
        if context.trust is TrustLevel.HIGH_RISK:
            return self._result(Disposition.DENIED, capability.id, capability.version, capability.risk,
                                snapshot, context, Reason("TRUST_HIGH_RISK", "actor is flagged high-risk"))

        # 3. authorization
        missing = capability.permissions - context.permissions
        if missing:
            return self._result(Disposition.DENIED, capability.id, capability.version, capability.risk,
                                snapshot, context, Reason("UNAUTHORIZED", f"missing permissions {sorted(missing)}"))

        # 4. policy
        disposition = self._policy(capability, context)
        if disposition is Disposition.PROHIBITED:
            return self._result(Disposition.DENIED, capability.id, capability.version, capability.risk,
                                snapshot, context, Reason("PROHIBITED", "action is prohibited by policy"))

        # 5. preconditions
        for name in capability.preconditions:
            predicate = self._preconditions.get(name)
            if predicate is None:
                return self._result(Disposition.DENIED, capability.id, capability.version, capability.risk,
                                    snapshot, context, Reason("MISSING_PRECONDITION", f"no precondition {name!r}"))
            verdict = predicate(proposal.arguments, snapshot)
            if not verdict.ok:
                return self._result(Disposition.DENIED, capability.id, capability.version, capability.risk,
                                    snapshot, context, Reason(verdict.code or "PRECONDITION_FAILED", verdict.message))

        # 6. success → a Decision with a derived idempotency key
        return self._result(disposition, capability.id, capability.version, capability.risk, snapshot, context,
                            idempotency_key=derive_idempotency_key(capability, proposal.arguments, context.tenant_id))

    def _result(
        self,
        disposition: Disposition,
        capability: str,
        version: int,
        risk: Risk,
        snapshot: StateSnapshot,
        context: ActorContext,
        *reasons: Reason,
        approvals: tuple[str, ...] = (),
        idempotency_key: str = "",
    ) -> Decision:
        return Decision(
            disposition, capability, version, risk, reasons, approvals,
            snapshot, snapshot.expires_at, idempotency_key, context.tenant_id, context.actor_id,
            uuid.uuid4(),
        )
