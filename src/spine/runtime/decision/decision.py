"""Decision types: disposition, risk, reasons, and the decision value object."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from uuid import UUID

from spine.capabilities.registry import Risk
from spine.runtime.decision.snapshot import StateSnapshot


class Disposition(str, Enum):
    """What should happen next (the Decision Engine's verdict)."""

    AUTOMATIC = "AUTOMATIC"
    CONDITIONAL = "CONDITIONAL"
    HUMAN_APPROVAL = "HUMAN_APPROVAL"
    PROHIBITED = "PROHIBITED"
    DENIED = "DENIED"


@dataclass(frozen=True)
class Reason:
    """A machine-readable code + human message explaining a decision stage."""

    code: str
    message: str


@dataclass(frozen=True)
class Verdict:
    """Result of a precondition evaluation."""

    ok: bool
    code: str | None = None
    message: str = ""

    @classmethod
    def allow(cls) -> Verdict:
        return cls(ok=True)

    @classmethod
    def deny(cls, code: str, message: str) -> Verdict:
        return cls(ok=False, code=code, message=message)


@dataclass(frozen=True)
class Decision:
    """The immutable verdict produced by the Decision Engine (self-contained for execution).

    ``decision_id`` is the stable identity of this specific decision; ``fingerprint`` is a
    deterministic hash of the binding fields (tenant, capability, version, policy, snapshot
    versions, idempotency key), so a substituted or modified decision is detectable via its
    identity — recorded in the audit trail rather than silently executed.
    """

    disposition: Disposition
    capability: str
    version: int
    risk: Risk
    reasons: tuple[Reason, ...]
    approvals_required: tuple[str, ...]
    state_snapshot: StateSnapshot
    expires_at: datetime
    idempotency_key: str
    tenant_id: UUID
    actor_id: UUID | None = None
    decision_id: UUID | None = None

    @property
    def fingerprint(self) -> str:
        """Deterministic SHA-256 over the decision's binding fields."""
        versions = ";".join(
            f"{ref.key}={v}" for ref, v in sorted(self.state_snapshot.aggregate_versions, key=lambda kv: kv[0].key)
        )
        payload = "|".join([
            str(self.tenant_id),
            self.capability,
            str(self.version),
            self.disposition.value,
            str(self.state_snapshot.policy_version),
            versions,
            self.idempotency_key,
        ])
        return hashlib.sha256(payload.encode()).hexdigest()
