"""Domain error taxonomy for the spine.

Each error has a stable machine-readable ``code`` used by callers, policy, and the
eval/audit layer — never matched on the human message text.
"""

from __future__ import annotations


class DomainError(Exception):
    """Base class for all spine domain errors."""

    code: str = "DOMAIN_ERROR"


class SlotConflict(DomainError):
    """The requested window overlaps an existing booking for the same resource."""

    code = "SLOT_CONFLICT"


class IllegalTransition(DomainError):
    """The booking state machine does not allow this transition."""

    code = "ILLEGAL_TRANSITION"


class StaleDecision(DomainError):
    """A decision was based on a StateSnapshot that no longer matches authoritative state."""

    code = "STALE_DECISION"


class Unauthorized(DomainError):
    """The actor is not permitted to perform this action."""

    code = "UNAUTHORIZED"


class DuplicateRequest(DomainError):
    """An idempotency key was seen before; the request is a duplicate."""

    code = "DUPLICATE_REQUEST"


class IdempotencyConflict(DomainError):
    """An idempotency key was reused with a *different* payload."""

    code = "IDEMPOTENCY_CONFLICT"


class InvalidDecision(DomainError):
    """A Decision is not executable (wrong disposition/capability for the engine)."""

    code = "INVALID_DECISION"


class InvalidArguments(DomainError):
    """Arguments did not satisfy a capability's required shape."""

    code = "INVALID_ARGUMENTS"
