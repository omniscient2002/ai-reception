"""Execution claims (leases) with fencing tokens.

A lease + fencing token guarantees only one worker executes a given decision at a time.
Two implementations: ``InMemoryClaimStore`` (fast, single-process tests) and
``PostgresClaimStore`` (authoritative, cross-process). Redis may cache but is never the
authority — the database is.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol


class AlreadyExecuted(Exception):
    """Another worker currently holds the execution lease for this decision."""


@dataclass(frozen=True)
class ExecutionClaim:
    decision_key: str
    owner: str
    fencing_token: str
    lease_until: datetime


class ClaimStore(Protocol):
    async def acquire(self, decision_key: str, owner: str, lease_seconds: int = 30) -> ExecutionClaim | None:
        """Claim a decision, or return ``None`` if another worker holds a live lease."""
        ...

    async def release(self, claim: ExecutionClaim) -> None:
        """Release a claim, but only if the fencing token still matches (never release someone else's)."""
        ...


class InMemoryClaimStore:
    """In-memory lease store (single-process only; used by unit tests)."""

    def __init__(self, now: Callable[[], datetime] | None = None) -> None:
        self._now = now or (lambda: datetime.now(UTC))
        self._claims: dict[str, ExecutionClaim] = {}

    async def acquire(self, decision_key: str, owner: str, lease_seconds: int = 30) -> ExecutionClaim | None:
        now = self._now()
        existing = self._claims.get(decision_key)
        if existing is not None and existing.lease_until > now:
            return None
        claim = ExecutionClaim(decision_key, owner, uuid.uuid4().hex, now + timedelta(seconds=lease_seconds))
        self._claims[decision_key] = claim
        return claim

    async def release(self, claim: ExecutionClaim) -> None:
        existing = self._claims.get(claim.decision_key)
        if existing is not None and existing.fencing_token == claim.fencing_token:
            del self._claims[claim.decision_key]
