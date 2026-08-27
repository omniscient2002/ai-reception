"""SnapshotProvider port: capture a server-side StateSnapshot from authoritative state."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from spine.runtime.decision.proposal import Proposal
from spine.runtime.decision.snapshot import StateSnapshot


class SnapshotProvider(Protocol):
    """Captures a ``StateSnapshot`` from authoritative state (never trusts caller-supplied).

    The snapshot's aggregate versions, freshness, and availability are read from the
    database at capture time, so a caller cannot forge a snapshot to disable staleness
    or availability protections.
    """

    async def capture(self, tenant_id: UUID, proposal: Proposal) -> StateSnapshot:
        ...
