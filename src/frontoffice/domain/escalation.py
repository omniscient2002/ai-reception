"""Human escalation (pure domain)."""

from __future__ import annotations

from enum import Enum


class EscalationReason(str, Enum):
    LOW_CONFIDENCE = "low_confidence"
    REPEATED_MISUNDERSTANDING = "repeated_misunderstanding"
    SENSITIVE_REQUEST = "sensitive_request"
    CALLER_REQUEST = "caller_request"
    POLICY_RESTRICTION = "policy_restriction"
    TOOL_FAILURE = "tool_failure"
    EMERGENCY = "emergency"
    UNKNOWN = "unknown"
