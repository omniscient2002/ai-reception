"""Effect model: the identity, intent, attempts, and outcomes of external side effects.

Phase 1 turns a transactionally-correct internal event into an unreliable external effect
without losing it, duplicating it, falsely reporting it, or blindly retrying an unknown
outcome. The core distinctions:

- **event_id** — identifies the durable outbox event (one event → many effects).
- **effect_id** — identifies ONE logical external effect, stable across retries.
- **effect_type** — what is being performed (e.g. ``calendar.sync``).
- **provider / provider_idempotency_key** — the provider-facing identity, distinct from the
  internal effect identity.

The internal effect identity must be stable across retries and provider attempts; the
provider idempotency key may differ per provider while the logical effect stays the same.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from spine.domain.idempotency import IdempotencyIdentity


@dataclass(frozen=True)
class EffectId:
    """One logical external effect, deterministic in (event_id, effect_type)."""

    event_id: UUID
    effect_type: str

    @property
    def key(self) -> str:
        """Stable internal identity (storage/idempotency key across retries)."""
        return f"{self.event_id}:{self.effect_type}"


class EffectStatus(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"  # may have landed → reconciliation, never blind retry


@dataclass(frozen=True)
class EffectResult:
    """What we observed for one effect."""

    effect_id: EffectId
    status: EffectStatus
    provider_reference: str | None = None
    detail: dict[str, Any] | None = None


# --- failure classification (retryability is declared by the adapter) ---


class EffectError(Exception):
    """Base class for classified side-effect failures."""


class RetryableEffectError(EffectError):
    """The request definitely did NOT land → retry is safe."""


class NonRetryableEffectError(EffectError):
    """The request definitively failed → do not retry."""


class AmbiguousEffectError(EffectError):
    """The request may have landed → UNKNOWN → reconciliation, never blind retry."""


@dataclass(frozen=True)
class EffectDefinition:
    """A manifest entry: one effect an event type requires."""

    effect_type: str
    provider: str
    desired_outcome: str = "SUCCESS"


@dataclass(frozen=True)
class EffectIntent:
    """What external effect we are trying to perform (logical intent, not an attempt)."""

    effect_id: EffectId
    event_id: UUID
    effect_type: str
    provider: str
    desired_outcome: str
    payload: dict[str, Any]
    payload_fingerprint: str
    provider_idempotency_key: str
    tenant_id: UUID
    created_at: datetime

    @classmethod
    def derive(
        cls,
        *,
        event_id: UUID,
        event_type: str,
        tenant_id: UUID,
        payload: dict[str, Any],
        definition: EffectDefinition,
        now: datetime,
    ) -> EffectIntent:
        effect_id = EffectId(event_id, definition.effect_type)
        payload_fingerprint = hashlib.sha256(
            repr(sorted(payload.items())).encode()
        ).hexdigest()
        # Provider-facing idempotency identity: stable for this (provider, effect), so a
        # provider retry of the same effect carries the same key.
        provider_key = IdempotencyIdentity(
            tenant_id=tenant_id,
            capability=f"{definition.provider}:{event_type}:{definition.effect_type}",
            fingerprint=payload_fingerprint,
        )
        return cls(
            effect_id=effect_id,
            event_id=event_id,
            effect_type=definition.effect_type,
            provider=definition.provider,
            desired_outcome=definition.desired_outcome,
            payload=payload,
            payload_fingerprint=payload_fingerprint,
            provider_idempotency_key=provider_key.key,
            tenant_id=tenant_id,
            created_at=now,
        )


EffectManifest = dict[str, tuple[EffectDefinition, ...]]


DEFAULT_MANIFEST: EffectManifest = {
    "BookingCreated": (
        EffectDefinition("calendar.sync", "calendar"),
        EffectDefinition("whatsapp.send", "whatsapp"),
        EffectDefinition("email.send", "email"),
    ),
}
