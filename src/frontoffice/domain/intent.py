"""Structured intent classification (pure domain).

The engine classifies caller text into a bounded intent vocabulary with a confidence score;
it never executes a consequential action below a confidence/validation threshold.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Intent(str, Enum):
    GENERAL_INQUIRY = "general_inquiry"
    FAQ = "faq"
    APPOINTMENT_REQUEST = "appointment_request"
    APPOINTMENT_CHANGE = "appointment_change"
    APPOINTMENT_CANCEL = "appointment_cancel"
    LEAD_INQUIRY = "lead_inquiry"
    CUSTOMER_LOOKUP = "customer_lookup"
    CALLBACK_REQUEST = "callback_request"
    TRANSFER_REQUEST = "transfer_request"
    PAYMENT_REQUEST = "payment_request"
    COMPLAINT = "complaint"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class IntentClassification:
    """An intent with a confidence in [0, 1] and (optional) matched evidence for audit."""

    intent: Intent
    confidence: float
    evidence: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be in [0, 1]")
