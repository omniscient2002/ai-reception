"""Phase 7 config DB + red-team: RLS isolation, real CAS, cross-tenant attacks."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from frontoffice.application.configuration import ConfigurationService
from frontoffice.domain.config import BusinessConfiguration
from frontoffice.infra.config_repo import SqlConfigurationRepository
from frontoffice.infra.models import BusinessConfigRow
from frontoffice.infra.rls import bind_tenant


def _config(tenant_id) -> BusinessConfiguration:
    return BusinessConfiguration(
        tenant_id=tenant_id, business_name="Dental", timezone="Asia/Kolkata",
        open_time="08:00", close_time="18:00", greeting="Hello!",
        allowed_actions=frozenset({"calendar.book"}),
    )


@pytest.mark.asyncio
async def test_config_is_tenant_scoped(fo_session_factory, fo_rls_session_factory) -> None:
    a, b = uuid4(), uuid4()
    service = ConfigurationService(SqlConfigurationRepository(fo_session_factory))
    await service.update_draft(_config(a), expected_version=None)
    await service.update_draft(_config(b), expected_version=None)

    # owner sees both; RLS role bound to A sees only A.
    async with fo_rls_session_factory() as s:
        bind_tenant(s, a)
        rows = (await s.execute(select(BusinessConfigRow))).scalars().all()
        assert {r.tenant_id for r in rows} == {a}


@pytest.mark.asyncio
async def test_config_rls_blocks_cross_tenant_write(fo_rls_session_factory) -> None:
    a, b = uuid4(), uuid4()
    with pytest.raises(DBAPIError):
        async with fo_rls_session_factory() as s:
            bind_tenant(s, a)
            s.add(BusinessConfigRow(tenant_id=b, version=1, status="DRAFT", payload={}))
            await s.flush()


@pytest.mark.asyncio
async def test_real_repo_cas_publish(fo_session_factory) -> None:
    repo = SqlConfigurationRepository(fo_session_factory)
    service = ConfigurationService(repo)
    tenant = uuid4()
    await service.update_draft(_config(tenant), expected_version=None)

    # A stale publish (old version) is rejected; the fresh version publishes.
    _config_obj, version, status = await repo.load_with_meta(tenant)
    assert status == "DRAFT" and version == 1
    assert await repo.publish(tenant, None, expected_version=0) is False  # stale
    assert await repo.publish(tenant, None, expected_version=1) is True
    assert await service.active(tenant) is not None


@pytest.mark.asyncio
async def test_cross_tenant_service_reads_do_not_leak(fo_session_factory) -> None:
    a, b = uuid4(), uuid4()
    service = ConfigurationService(SqlConfigurationRepository(fo_session_factory))
    await service.update_draft(_config(b), expected_version=None)
    await service.publish(b)

    # Tenant A has no config and cannot read B's published config through the service.
    assert await service.active(a) is None
