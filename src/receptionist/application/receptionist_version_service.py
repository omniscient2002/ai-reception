from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import select, update

from receptionist.infrastructure.db.models import ReceptionistVersion


class ReceptionistVersionError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _now() -> datetime:
    return datetime.now(UTC)


def validate_config(config: dict[str, Any]) -> None:
    """Minimal publication safety gate. Backend remains the final authority."""
    if not isinstance(config, dict) or not config:
        raise ReceptionistVersionError("config_empty", "Receptionist configuration is empty")
    if not config.get("name"):
        raise ReceptionistVersionError("config_invalid", "Receptionist name is required")
    if not isinstance(config.get("business_hours"), list):
        raise ReceptionistVersionError("config_invalid", "Business hours must be a list")


async def get_draft(session: Any, tenant_id: Any) -> ReceptionistVersion | None:
    return cast(
        ReceptionistVersion | None,
        (await session.execute(
            select(ReceptionistVersion).where(
                ReceptionistVersion.tenant_id == tenant_id,
                ReceptionistVersion.status == "DRAFT",
            )
        )).scalars().first(),
    )


async def get_live(session: Any, tenant_id: Any) -> ReceptionistVersion | None:
    return cast(
        ReceptionistVersion | None,
        (await session.execute(
            select(ReceptionistVersion).where(
                ReceptionistVersion.tenant_id == tenant_id,
                ReceptionistVersion.status == "PUBLISHED",
            )
        )).scalars().first(),
    )


async def list_versions(session: Any, tenant_id: Any) -> list[ReceptionistVersion]:
    return cast(
        list[ReceptionistVersion],
        (await session.execute(
            select(ReceptionistVersion)
            .where(ReceptionistVersion.tenant_id == tenant_id)
            .order_by(ReceptionistVersion.created_at.desc())
        )).scalars().all(),
    )


async def save_draft(
    session: Any, tenant_id: Any, config: dict[str, Any], actor: str,
) -> ReceptionistVersion:
    validate_config(config)
    draft = await get_draft(session, tenant_id)
    if draft is None:
        draft = ReceptionistVersion(
            tenant_id=tenant_id, config=config, status="DRAFT", created_by=actor,
        )
        session.add(draft)
    else:
        draft.config = config
        draft.created_by = actor
    await session.flush()
    return draft


async def publish(session: Any, tenant_id: Any, actor: str) -> ReceptionistVersion:
    draft = await get_draft(session, tenant_id)
    if draft is None:
        raise ReceptionistVersionError("no_draft", "Save a draft before publishing")
    validate_config(draft.config)

    await session.execute(
        update(ReceptionistVersion)
        .where(ReceptionistVersion.tenant_id == tenant_id, ReceptionistVersion.status == "PUBLISHED")
        .values(status="ARCHIVED")
    )
    published = ReceptionistVersion(
        tenant_id=tenant_id, config=draft.config, status="PUBLISHED",
        created_by=actor, published_at=_now(),
    )
    session.add(published)
    await session.flush()
    return published


async def rollback(
    session: Any, tenant_id: Any, version_id: Any, actor: str,
) -> ReceptionistVersion:
    version = (await session.execute(
        select(ReceptionistVersion).where(
            ReceptionistVersion.id == version_id,
            ReceptionistVersion.tenant_id == tenant_id,
        )
    )).scalars().first()
    if version is None:
        raise ReceptionistVersionError("version_not_found", "Version not found")
    if version.status not in ("PUBLISHED", "ARCHIVED"):
        raise ReceptionistVersionError("version_not_rollbackable", "Only published/archived versions can be restored")

    await session.execute(
        update(ReceptionistVersion)
        .where(ReceptionistVersion.tenant_id == tenant_id, ReceptionistVersion.status == "PUBLISHED")
        .values(status="ARCHIVED")
    )
    restored = ReceptionistVersion(
        tenant_id=tenant_id, config=version.config, status="PUBLISHED",
        created_by=actor, published_at=_now(),
    )
    session.add(restored)
    await session.flush()
    return restored
