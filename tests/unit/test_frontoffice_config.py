"""Phase 7 config tests: validation, draft/publish, concurrency (in-memory + domain)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from frontoffice.application.configuration import ConfigurationService
from frontoffice.domain.config import BusinessConfiguration, Service


def _config(**kw) -> BusinessConfiguration:
    base = dict(tenant_id=uuid4(), business_name="Dental", timezone="Asia/Kolkata",
                open_time="08:00", close_time="18:00", greeting="Hello!",
                services=(Service("Cleaning", 30, 50000),),
                allowed_actions=frozenset({"calendar.book", "message.send"}))
    base.update(kw)
    return BusinessConfiguration(**base)


# --- validation ---

def test_valid_config() -> None:
    assert _config().valid


def test_invalid_hours_rejected() -> None:
    assert not _config(close_time="08:00").valid          # close == open
    assert not _config(open_time="18:00", close_time="08:00").valid  # inverted
    assert not _config(open_time="25:00").valid            # malformed


def test_invalid_service_rejected() -> None:
    assert not _config(services=(Service("", 30),)).valid
    assert not _config(services=(Service("Cleaning", 0),)).valid
    assert not _config(services=(Service("Cleaning", 30, -1),)).valid


def test_unknown_allowed_action_rejected() -> None:
    assert not _config(allowed_actions=frozenset({"calendar.book", "evil.do_thing"})).valid


def test_required_fields_rejected() -> None:
    assert not _config(business_name="").valid
    assert not _config(timezone="").valid
    assert not _config(greeting="").valid


# --- service (in-memory repo) ---

class _Repo:
    def __init__(self) -> None:
        self.row: tuple | None = None  # (config, version, status)

    async def load(self, tenant_id, location_id=None):
        return self.row[0] if self.row else None

    async def load_with_meta(self, tenant_id, location_id=None):
        return self.row if self.row else (None, 0, "DRAFT")

    async def save_draft(self, config, expected_version):
        if expected_version is None:
            if self.row is not None:
                return False
            self.row = (config, 1, "DRAFT")
            return True
        if self.row is None or self.row[1] != expected_version:
            return False
        self.row = (config, expected_version + 1, "DRAFT")
        return True

    async def publish(self, tenant_id, location_id, expected_version):
        if self.row is None or self.row[1] != expected_version:
            return False
        self.row = (self.row[0], self.row[1], "PUBLISHED")
        return True


@pytest.mark.asyncio
async def test_invalid_draft_not_saved() -> None:
    service = ConfigurationService(_Repo())
    saved, errors = await service.update_draft(_config(business_name=""), expected_version=None)
    assert saved is False and errors


@pytest.mark.asyncio
async def test_draft_then_publish_becomes_active() -> None:
    service = ConfigurationService(_Repo())
    config = _config()
    saved, _ = await service.update_draft(config, expected_version=None)
    assert saved
    assert await service.active(config.tenant_id) is None  # draft only, not active

    published, err = await service.publish(config.tenant_id)
    assert published and not err
    active = await service.active(config.tenant_id)
    assert active is not None and active.business_name == "Dental"


@pytest.mark.asyncio
async def test_invalid_config_cannot_be_published() -> None:
    service = ConfigurationService(_Repo())
    config = _config(close_time="08:00")  # invalid
    saved, _ = await service.update_draft(config, expected_version=None)
    assert saved is False  # invalid draft rejected at save
    # Even if a bad config were in the store, publish re-validates.
    repo = _Repo()
    repo.row = (config, 1, "DRAFT")
    service = ConfigurationService(repo)
    published, err = await service.publish(config.tenant_id)
    assert published is False and err


@pytest.mark.asyncio
async def test_stale_publish_rejected_by_cas() -> None:
    repo = _Repo()
    service = ConfigurationService(repo)
    config = _config()
    await service.update_draft(config, expected_version=None)  # version 1
    await service.update_draft(config, expected_version=1)     # version 2

    # A publish that raced an edit (still expecting the older version) is rejected at CAS.
    assert await repo.publish(config.tenant_id, None, expected_version=1) is False
    # The current version publishes fine (no lost update).
    assert await repo.publish(config.tenant_id, None, expected_version=2) is True


@pytest.mark.asyncio
async def test_publish_after_concurrent_edit_uses_latest_version() -> None:
    repo = _Repo()
    service = ConfigurationService(repo)
    config = _config()
    await service.update_draft(config, expected_version=None)  # version 1
    await service.update_draft(config, expected_version=1)     # version 2 (a "concurrent" editor)

    # Publishing re-reads the latest version and activates it — the newer draft is not lost.
    published, err = await service.publish(config.tenant_id)
    assert published and not err
    assert await service.active(config.tenant_id) is not None
