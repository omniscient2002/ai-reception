"""The configuration service: draft → validate → publish.

An invalid configuration is never saved as a draft and never published; a stale or concurrent
edit is rejected by optimistic concurrency rather than silently overwriting a newer config.
Only a PUBLISHED, valid configuration is returned as active.
"""

from __future__ import annotations

from uuid import UUID

from frontoffice.domain.config import BusinessConfiguration
from frontoffice.ports import ConfigurationRepository


class ConfigurationService:
    def __init__(self, repository: ConfigurationRepository) -> None:
        self._repository = repository

    async def update_draft(self, config: BusinessConfiguration, *, expected_version: int | None) -> tuple[bool, list[str]]:
        """Validate and persist a draft (CAS). Returns (saved, errors)."""
        errors = config.validate()
        if errors:
            return False, errors
        saved = await self._repository.save_draft(config, expected_version)
        if not saved:
            return False, ["concurrent edit detected — reload and retry"]
        return True, []

    async def publish(self, tenant_id: UUID, location_id: UUID | None = None) -> tuple[bool, str]:
        """Validate the current draft and activate it (CAS). Returns (published, error)."""
        config, version, _status = await self._repository.load_with_meta(tenant_id, location_id)
        if config is None:
            return False, "no draft to publish"
        errors = config.validate()
        if errors:
            return False, "; ".join(errors)
        published = await self._repository.publish(tenant_id, location_id, version)
        if not published:
            return False, "concurrent edit detected — reload and retry"
        return True, ""

    async def active(self, tenant_id: UUID, location_id: UUID | None = None) -> BusinessConfiguration | None:
        """Return the PUBLISHED configuration, or None if there is no published config."""
        config, _version, status = await self._repository.load_with_meta(tenant_id, location_id)
        return config if status == "PUBLISHED" else None
