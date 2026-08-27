"""SQLAlchemy implementation of the ``IntegrationConfigRepository`` port.

The dispatcher runs as the owner role (RLS-bypassed, like the other spine workers), so this
query scopes by ``tenant_id`` explicitly — resolution is always confined to the tenant that
owns the event. A caller can never reach another tenant's integration, because the tenant id
comes from the server-side event, not from any payload.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spine.domain.effects import IntegrationConfig
from spine.infra.models import IntegrationConfigRow


class SqlIntegrationConfigRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def find(self, tenant_id: UUID, provider: str) -> IntegrationConfig | None:
        async with self._factory() as session:
            row = (await session.execute(
                select(IntegrationConfigRow).where(
                    IntegrationConfigRow.tenant_id == tenant_id,
                    IntegrationConfigRow.provider == provider,
                )
            )).scalar_one_or_none()
            if row is None:
                return None
            return IntegrationConfig(
                integration_id=row.id,
                tenant_id=row.tenant_id,
                provider=row.provider,
                account_id=row.account_id,
                enabled=row.enabled,
            )

    async def list_enabled(self, provider: str) -> list[IntegrationConfig]:
        async with self._factory() as session:
            rows = (await session.execute(
                select(IntegrationConfigRow).where(
                    IntegrationConfigRow.provider == provider,
                    IntegrationConfigRow.enabled.is_(True),
                )
            )).scalars().all()
            return [
                IntegrationConfig(
                    integration_id=row.id,
                    tenant_id=row.tenant_id,
                    provider=row.provider,
                    account_id=row.account_id,
                    enabled=row.enabled,
                )
                for row in rows
            ]
