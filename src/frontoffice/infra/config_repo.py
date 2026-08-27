"""SQLAlchemy implementation of the configuration repository + serialization."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from frontoffice.domain.config import BusinessConfiguration, Service
from frontoffice.infra.models import BusinessConfigRow


class SqlConfigurationRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def load(self, tenant_id: UUID, location_id: UUID | None = None) -> BusinessConfiguration | None:
        config, _version, _status = await self.load_with_meta(tenant_id, location_id)
        return config

    async def load_with_meta(self, tenant_id: UUID, location_id: UUID | None = None) -> tuple[BusinessConfiguration | None, int, str]:
        async with self._factory() as session:
            row = await session.get(BusinessConfigRow, tenant_id)
        if row is None:
            return None, 0, "DRAFT"
        return _deserialize(row.payload, tenant_id), row.version, row.status

    async def save_draft(self, config: BusinessConfiguration, expected_version: int | None) -> bool:
        async with self._factory() as session:
            if expected_version is None:
                result = await session.execute(
                    pg_insert(BusinessConfigRow)
                    .values(tenant_id=config.tenant_id, version=1, status="DRAFT",
                            payload=_serialize(config))
                    .on_conflict_do_nothing(index_elements=["tenant_id"])
                    .returning(BusinessConfigRow.tenant_id)
                )
                await session.commit()
                return result.first() is not None
            result = await session.execute(
                update(BusinessConfigRow)
                .where(BusinessConfigRow.tenant_id == config.tenant_id,
                       BusinessConfigRow.version == expected_version)
                .values(version=BusinessConfigRow.version + 1, status="DRAFT",
                        payload=_serialize(config))
                .returning(BusinessConfigRow.tenant_id)
            )
            await session.commit()
            return result.first() is not None

    async def publish(self, tenant_id: UUID, location_id: UUID | None, expected_version: int) -> bool:
        async with self._factory() as session:
            result = await session.execute(
                update(BusinessConfigRow)
                .where(BusinessConfigRow.tenant_id == tenant_id,
                       BusinessConfigRow.version == expected_version)
                .values(status="PUBLISHED")
                .returning(BusinessConfigRow.tenant_id)
            )
            await session.commit()
            return result.first() is not None


def _serialize(config: BusinessConfiguration) -> dict[str, Any]:
    return {
        "business_name": config.business_name,
        "timezone": config.timezone,
        "open_time": config.open_time,
        "close_time": config.close_time,
        "greeting": config.greeting,
        "services": [{"name": s.name, "duration_minutes": s.duration_minutes, "price_paise": s.price_paise}
                     for s in config.services],
        "allowed_actions": sorted(config.allowed_actions),
        "escalation_notes": config.escalation_notes,
    }


def _deserialize(payload: dict[str, Any], tenant_id: UUID) -> BusinessConfiguration:
    return BusinessConfiguration(
        tenant_id=tenant_id,
        business_name=payload.get("business_name", ""),
        timezone=payload.get("timezone", ""),
        open_time=payload.get("open_time", ""),
        close_time=payload.get("close_time", ""),
        greeting=payload.get("greeting", ""),
        services=tuple(Service(s["name"], s["duration_minutes"], s.get("price_paise"))
                       for s in payload.get("services", [])),
        allowed_actions=frozenset(payload.get("allowed_actions", [])),
        escalation_notes=payload.get("escalation_notes", {}),
    )
