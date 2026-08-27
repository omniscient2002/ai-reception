"""Business-action contracts (pure domain).

An ``ActionRequest`` is a validated decision from the AI layer — it carries no authority.
The ``ActionEngine`` (infra) enforces schema/authorization/policy, derives a deterministic
idempotency key, and delegates to an authoritative handler (the spine). The handler returns an
``ActionResult`` whose status is authoritative; the AI layer is fed this and nothing else.

Statuses are never collapsed: ``PENDING``/``UNKNOWN``/``TIMEOUT``/``FAILED`` are distinct from
``SUCCEEDED`` and must never be reported as success.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum
from typing import Any
from uuid import UUID


def derive_action_idempotency_key(tenant_id: UUID, name: str, arguments: dict[str, Any]) -> str:
    """Deterministic logical idempotency key for a business operation.

    Keyed on (tenant, action, canonical arguments), so a retry/replay of the same logical
    operation carries the same key (and the spine dedupes it), while a materially different
    operation carries a different key.
    """
    canonical = repr(sorted(arguments.items()))
    digest = hashlib.sha256(f"{tenant_id}:{name}:{canonical}".encode()).hexdigest()
    return f"{name}:{digest}"


class ActionStatus(str, Enum):
    REQUESTED = "REQUESTED"    # accepted, not yet dispatched
    PENDING = "PENDING"        # dispatched, awaiting an external/async result
    SUCCEEDED = "SUCCEEDED"    # authoritative result confirms the action
    FAILED = "FAILED"          # definitively failed
    UNKNOWN = "UNKNOWN"        # may or may not have happened → reconcile, never claim
    ESCALATED = "ESCALATED"    # requires human review


@dataclass(frozen=True)
class ActionRequest:
    name: str
    arguments: dict[str, Any]
    tenant_id: UUID
    account_id: str | None = None
    trace_id: str = ""


@dataclass(frozen=True)
class ActionResult:
    """The authoritative result of one action attempt."""

    name: str
    status: ActionStatus
    idempotency_key: str | None = None
    payload: dict[str, Any] | None = None
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.status is ActionStatus.SUCCEEDED

    @property
    def terminal(self) -> bool:
        return self.status in (ActionStatus.SUCCEEDED, ActionStatus.FAILED, ActionStatus.ESCALATED)


@dataclass(frozen=True)
class ActionSpec:
    """Declared contract of a business action."""

    name: str
    input_schema: dict[str, Any]
    permissions: frozenset[str]
    idempotent: bool
    state_changing: bool
    handler: str
    policy: str | None = None  # business-policy key, resolved by the engine
