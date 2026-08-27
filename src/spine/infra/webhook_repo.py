"""Durable webhook inbox persistence: dedupe, claim (fencing), crash-safe processing.

The inbox is the single durable record of every verified webhook. Deduplication is enforced by
the unique index on ``(provider, account_id, event_id)`` — a duplicate delivery is a no-op, not
a second effect. Claiming uses a lease so a stuck processor (crash) is reclaimable, and the
downstream transition is idempotent so reclaim is always safe.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from spine.domain.webhooks import VerifiedWebhook
from spine.infra.models import WebhookInboxRow

RECEIVED = "RECEIVED"
PROCESSING = "PROCESSING"
PROCESSED = "PROCESSED"
FAILED = "FAILED"


class WebhookInboxRepository:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def persist(self, verified: VerifiedWebhook) -> tuple[WebhookInboxRow, bool]:
        """Durably accept an event, deduplicated on (provider, account_id, event_id).

        Returns ``(row, inserted)``; ``inserted`` is False on a duplicate delivery.
        """
        async with self._factory() as session:
            result = await session.execute(
                pg_insert(WebhookInboxRow)
                .values(
                    tenant_id=verified.tenant_id,
                    provider=verified.provider,
                    account_id=verified.account_id,
                    event_id=verified.event_id,
                    event_type=verified.event_type,
                    raw_body=verified.raw_body,
                )
                .on_conflict_do_nothing(index_elements=["provider", "account_id", "event_id"])
                .returning(WebhookInboxRow.id)
            )
            inserted = result.first() is not None
            await session.commit()
            row = (await session.execute(
                select(WebhookInboxRow).where(
                    WebhookInboxRow.provider == verified.provider,
                    WebhookInboxRow.account_id == verified.account_id,
                    WebhookInboxRow.event_id == verified.event_id,
                )
            )).scalars().one()
            return row, inserted

    async def claim(self, row_id: Any, worker: str, now: datetime, lease_seconds: int = 30) -> WebhookInboxRow | None:
        """Atomically claim a RECEIVED event (or reclaim a lease-expired one). Fenced."""
        lease_until = now + timedelta(seconds=lease_seconds)
        async with self._factory() as session:
            result = await session.execute(
                update(WebhookInboxRow)
                .where(
                    WebhookInboxRow.id == row_id,
                    (WebhookInboxRow.status == RECEIVED)
                    | ((WebhookInboxRow.status == PROCESSING) & (WebhookInboxRow.lease_until <= now)),
                )
                .values(status=PROCESSING, worker=worker, lease_until=lease_until,
                        attempts=WebhookInboxRow.attempts + 1)
                .returning(WebhookInboxRow)
            )
            row = result.scalars().first()
            await session.commit()
            return row

    async def mark_processed(self, row_id: Any, *, correlation: str, now: datetime, error: str | None = None) -> None:
        async with self._factory() as session:
            await session.execute(
                update(WebhookInboxRow)
                .where(WebhookInboxRow.id == row_id)
                .values(status=PROCESSED, processed_at=now, correlation=correlation,
                        worker=None, lease_until=None, error=error)
            )
            await session.commit()

    async def mark_failed(self, row_id: Any, *, error: str) -> None:
        async with self._factory() as session:
            await session.execute(
                update(WebhookInboxRow)
                .where(WebhookInboxRow.id == row_id)
                .values(status=FAILED, error=error, worker=None, lease_until=None)
            )
            await session.commit()

    async def poll_due(self, now: datetime, limit: int = 100) -> list[WebhookInboxRow]:
        async with self._factory() as session:
            result = await session.execute(
                select(WebhookInboxRow)
                .where(
                    (WebhookInboxRow.status == RECEIVED)
                    | ((WebhookInboxRow.status == PROCESSING) & (WebhookInboxRow.lease_until <= now))
                )
                .limit(limit)
            )
            return list(result.scalars().all())
