"""Generic idempotency identity.

Every mutating capability has a deterministic semantic identity = (tenant, capability,
canonical request fingerprint). The same identity replays safely; the same identity with
materially different semantics is an ``IdempotencyConflict`` (enforced by the repository's
payload check). An explicit business scope / client idempotency key is a future extension
for capabilities that need one (e.g. a payment gateway's idempotency header).
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class IdempotencyIdentity:
    tenant_id: UUID
    capability: str
    fingerprint: str

    @property
    def key(self) -> str:
        return f"{self.tenant_id}:{self.capability}:{self.fingerprint}"
