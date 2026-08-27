"""Integration-config resolution port.

The authority for binding an effect to a concrete provider account. Account resolution is
keyed on the server-derived tenant and the manifest-declared provider — never on anything
from the effect payload. ``find`` returns ``None`` when the tenant has no integration for the
provider; a disabled (revoked) integration is returned with ``enabled=False`` so the caller
can fail safely with a distinct reason.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from spine.domain.effects import IntegrationConfig


class IntegrationConfigRepository(Protocol):
    """Resolve a tenant's trusted integration for a provider."""

    async def find(self, tenant_id: UUID, provider: str) -> IntegrationConfig | None:
        ...

    async def list_enabled(self, provider: str) -> list[IntegrationConfig]:
        """All enabled integrations for a provider (used for webhook account resolution)."""
