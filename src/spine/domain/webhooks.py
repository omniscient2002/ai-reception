"""Canonical inbound external-event model (webhooks).

The generic webhook pipeline proves *origin* (authenticated provider account) and *identity*
(provider event id) before any effect is touched, then normalizes the provider payload into a
canonical ``ExternalEvent`` for correlation and a monotonic, fenced state transition.

``tenant_id``/``account_id`` are always resolved from the authenticated integration — never
from the webhook body.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from uuid import UUID


class WebhookRejected(Exception):
    """A webhook failed authentication or normalization — reject, do not trust or process."""


class ExternalOutcome(str, Enum):
    SUCCEEDED = "SUCCEEDED"  # provider authoritatively confirms the effect completed
    FAILED = "FAILED"        # provider authoritatively reports the effect failed
    DRIFT = "DRIFT"          # provider state does not match what we sent (never success)
    UNKNOWN = "UNKNOWN"      # cannot determine (no transition; reconciliation handles)
    PENDING = "PENDING"      # in-flight (no terminal transition)


@dataclass(frozen=True)
class VerifiedWebhook:
    """A webhook whose origin (tenant + provider account) and identity are proven.

    ``raw_body`` is the exact bytes the signature covered (for replay and debugging).
    """

    provider: str
    tenant_id: UUID
    account_id: str
    event_id: str
    event_type: str
    raw_body: bytes


@dataclass(frozen=True)
class ExternalEvent:
    """A normalized provider event, ready for correlation + a monotonic transition.

    ``resource_id`` is the immutable provider resource identifier used to correlate to exactly
    one effect (WhatsApp message id, Razorpay order id). ``facts`` are provider-verified values
    (amount, currency, effectKey, …) the generic processor cross-checks against the effect.
    """

    resource_id: str
    outcome: ExternalOutcome
    facts: dict[str, Any] = field(default_factory=dict)
