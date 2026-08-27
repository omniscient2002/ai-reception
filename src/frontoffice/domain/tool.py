"""The strict tool execution boundary (pure domain types).

The model emits a ``ToolRequest`` (a decision, never an action). The executor validates the
arguments against a typed schema, checks authorization and tenant scope, applies a timeout,
and runs the authoritative handler. The result is a deterministic ``ToolResult`` with an
explicit status — the model is only ever fed this result, so it cannot claim success the
authoritative system did not produce.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class ToolStatus(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    DENIED = "DENIED"                # authorization/scope rejected
    INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
    TIMEOUT = "TIMEOUT"
    UNKNOWN = "UNKNOWN"              # may or may not have happened → reconcile, never claim


class ToolErrorCategory(str, Enum):
    RETRYABLE = "RETRYABLE"          # definitely did not happen → safe to retry
    NON_RETRYABLE = "NON_RETRYABLE"  # definitively failed
    AMBIGUOUS = "AMBIGUOUS"          # may have happened → UNKNOWN, never blind-retry


@dataclass(frozen=True)
class ToolRequest:
    name: str
    arguments: dict[str, Any]
    tenant_id: Any  # UUID
    trace_id: str


@dataclass(frozen=True)
class ToolResult:
    request_name: str
    status: ToolStatus
    payload: dict[str, Any] | None = None
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.status is ToolStatus.SUCCEEDED


@dataclass(frozen=True)
class ToolSpec:
    """Declared contract of a tool: typed input, permissions, scope, timeout, handler id."""

    name: str
    input_schema: dict[str, Any]
    permissions: frozenset[str]
    state_changing: bool
    timeout_seconds: float
    handler: str
