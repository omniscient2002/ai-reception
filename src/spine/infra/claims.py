"""Postgres-backed execution claims (authoritative, cross-process).

``acquire`` is a single atomic statement: insert-or-takeover-if-expired. If another worker
holds a live lease, the ``DO UPDATE ... WHERE lease_until <= :now`` clause leaves the row
untouched, so the row's fencing token is *not* ours and we report "not acquired".

This makes two separate processes (or two connections) race correctly without a distributed
lock manager: Postgres is the authority, not Redis and not the caller.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spine.infra.models import ExecutionClaimRow
from spine.runtime.execution.claim import ExecutionClaim

_ACQUIRE = """
INSERT INTO spine_execution_claims (decision_key, owner, fencing_token, lease_until)
VALUES (:key, :owner, :token, :lease_until)
ON CONFLICT (decision_key) DO UPDATE
  SET owner = :owner, fencing_token = :token, lease_until = :lease_until
  WHERE spine_execution_claims.lease_until <= :now
"""

_RELEASE = """
DELETE FROM spine_execution_claims
WHERE decision_key = :key AND fencing_token = :token
"""


class PostgresClaimStore:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._factory = session_factory
        self._now = now or (lambda: datetime.now(UTC))

    async def acquire(self, decision_key: str, owner: str, lease_seconds: int = 30) -> ExecutionClaim | None:
        token = uuid.uuid4().hex
        now = self._now()
        lease_until = now + timedelta(seconds=lease_seconds)
        async with self._factory() as session:
            await session.execute(text(_ACQUIRE), {
                "key": decision_key, "owner": owner, "token": token,
                "lease_until": lease_until, "now": now,
            })
            await session.commit()
            row = await session.get(ExecutionClaimRow, decision_key)
        if row is not None and row.fencing_token == token:
            return ExecutionClaim(decision_key, owner, token, lease_until)
        return None

    async def release(self, claim: ExecutionClaim) -> None:
        async with self._factory() as session:
            await session.execute(text(_RELEASE), {"key": claim.decision_key, "token": claim.fencing_token})
            await session.commit()
