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
    ACCEPTED = "ACCEPTED"    # request acknowledged; external effect not yet confirmed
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
class ProviderAccountRef:
    """Canonical identity of the provider account an effect is bound to.

    The effect is bound to (provider, tenant, account) at creation. Credentials are resolved
    from this ref by a trusted resolver — never from the effect payload, and never from the
    provider response. An effect created under account A must never be reconciled using
    account B.
    """

    provider: str
    tenant_id: UUID
    account_id: str


@dataclass(frozen=True)
class IntegrationConfig:
    """Trusted, tenant-owned binding of a provider to a concrete account.

    This is the server-side authority for *which* account an effect is bound to: the
    ``account_id`` used in a ``ProviderAccountRef`` is resolved from here during
    materialization, never from an effect payload or a caller-supplied ``EffectIntent``.
    """

    integration_id: UUID
    tenant_id: UUID
    provider: str
    account_id: str
    enabled: bool = True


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
    account_id: str | None = None

    @property
    def account_ref(self) -> ProviderAccountRef:
        return ProviderAccountRef(self.provider, self.tenant_id, self.account_id or "primary")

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
        account_id: str | None = None,
    ) -> EffectIntent:
        effect_id = EffectId(event_id, definition.effect_type)
        payload_fingerprint = hashlib.sha256(
            repr(sorted(payload.items())).encode()
        ).hexdigest()
        # account_id is NEVER read from the payload: it is resolved server-side from the
        # tenant's trusted IntegrationConfig during materialization and passed explicitly.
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
            account_id=account_id,
        )


EffectManifest = dict[str, tuple[EffectDefinition, ...]]


DEFAULT_MANIFEST: EffectManifest = {
    "BookingCreated": (
        EffectDefinition("calendar.sync", "calendar"),
        EffectDefinition("whatsapp.send", "whatsapp"),
        EffectDefinition("email.send", "email"),
    ),
}


# --- Phase 2: transmission state, reconciliation, and operation-scoped capabilities ---


class TransmissionState(str, Enum):
    """How far the request got (the adapter's own record, never inferred by the caller)."""

    NOT_SENT = "NOT_SENT"              # nothing written to the socket
    SENDING = "SENDING"                # partial bytes written
    SENT = "SENT"                      # full request written, awaiting response
    RESPONSE_RECEIVED = "RESPONSE_RECEIVED"


class ReconciliationVerdict(str, Enum):
    MATCH = "MATCH"        # observed object exactly matches the expected logical effect
    FAILED = "FAILED"      # provider explicitly reports failure
    MISSING = "MISSING"    # object not found
    DRIFT = "DRIFT"        # object exists but content/owner mismatches
    UNKNOWN = "UNKNOWN"    # cannot determine


@dataclass(frozen=True)
class ReconciliationOutcome:
    verdict: ReconciliationVerdict
    provider_reference: str | None = None
    detail: dict[str, Any] | None = None


class IdempotencyLevel(str, Enum):
    NONE = "NONE"
    PARTIAL = "PARTIAL"
    STRONG = "STRONG"


class ReconciliationLevel(str, Enum):
    NONE = "NONE"
    PARTIAL = "PARTIAL"
    STRONG = "STRONG"


class LookupKeyKind(str, Enum):
    CLIENT_DERIVED = "CLIENT_DERIVED"  # reconcilable even after a lost response
    SERVER_DERIVED = "SERVER_DERIVED"  # only reconcilable if the reference was received
    NONE = "NONE"


@dataclass(frozen=True)
class ProviderCapabilities:
    """Operation-scoped capabilities for one (provider, operation) pair."""

    idempotency: IdempotencyLevel
    reconciliation: ReconciliationLevel
    lookup_key: LookupKeyKind
    async_acceptance: bool = False
    retry_on_known_failure: bool = False


# Operation-scoped capabilities registry: { provider: { effect_type: ProviderCapabilities } }.
# Calendar insert is synchronous and idempotency is PARTIAL (client event id; collisions may
# not be detected) — reconciliation is the primary correctness mechanism.
CALENDAR_CAPABILITIES: dict[str, ProviderCapabilities] = {
    "calendar.sync": ProviderCapabilities(
        idempotency=IdempotencyLevel.PARTIAL,
        reconciliation=ReconciliationLevel.STRONG,
        lookup_key=LookupKeyKind.CLIENT_DERIVED,
    ),
}

WHATSAPP_CAPABILITIES: dict[str, ProviderCapabilities] = {
    "whatsapp.send": ProviderCapabilities(
        idempotency=IdempotencyLevel.NONE,
        reconciliation=ReconciliationLevel.NONE,
        lookup_key=LookupKeyKind.SERVER_DERIVED,
        async_acceptance=True,
    ),
}

SES_CAPABILITIES: dict[str, ProviderCapabilities] = {
    "email.send": ProviderCapabilities(
        idempotency=IdempotencyLevel.NONE,
        reconciliation=ReconciliationLevel.PARTIAL,
        lookup_key=LookupKeyKind.SERVER_DERIVED,
        async_acceptance=True,
    ),
}

# Razorpay order creation: the `receipt` field is Razorpay's idempotency key (a duplicate
# create is *rejected*, not replayed → PARTIAL), and an order can be re-fetched by receipt
# (client-derived) or by id, so reconciliation is STRONG even after a lost create response.
RAZORPAY_CAPABILITIES: dict[str, ProviderCapabilities] = {
    "payment.request": ProviderCapabilities(
        idempotency=IdempotencyLevel.PARTIAL,
        reconciliation=ReconciliationLevel.STRONG,
        lookup_key=LookupKeyKind.CLIENT_DERIVED,
        async_acceptance=True,
    ),
}

PROVIDER_CAPABILITIES: dict[str, dict[str, ProviderCapabilities]] = {
    "calendar": CALENDAR_CAPABILITIES,
    "whatsapp": WHATSAPP_CAPABILITIES,
    "email": SES_CAPABILITIES,
    "razorpay": RAZORPAY_CAPABILITIES,
}


def capabilities_for(provider: str, effect_type: str) -> ProviderCapabilities | None:
    return PROVIDER_CAPABILITIES.get(provider, {}).get(effect_type)
