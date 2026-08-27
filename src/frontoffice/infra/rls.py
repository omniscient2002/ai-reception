"""DB engine, session factory, and RLS helpers for the front-office engine.

Mirrors the frozen spine's RLS discipline: a dedicated login role with a per-table
``tenant_isolation`` policy keyed on the session GUC ``app.tenant_id``; ``FORCE ROW LEVEL
SECURITY`` keeps the policy effective even for the table owner.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

ROLE = "fo_app_user"
ROLE_PASSWORD = "fo_dev_only"

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

TENANT_TABLES = ["fo_conversations", "fo_conversation_events", "fo_knowledge", "fo_callers", "fo_business_configs"]


def make_engine(url: str, *, pool_size: int = 5, max_overflow: int = 5) -> AsyncEngine:
    return create_async_engine(url, pool_size=pool_size, max_overflow=max_overflow, pool_pre_ping=True)


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def derive_rls_url(database_url: str, user: str, password: str) -> str:
    parts = urlsplit(database_url)
    host = parts.hostname or "localhost"
    netloc = f"{user}:{quote(password, safe='')}@{host}"
    if parts.port:
        netloc += f":{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


async def enable_rls(conn: AsyncConnection) -> None:
    """Create the app role and enable forced RLS on every tenant table. Idempotent."""
    await conn.execute(text(
        f"DO $$ BEGIN "
        f"IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{ROLE}') THEN "
        f"CREATE ROLE {ROLE} LOGIN PASSWORD '{ROLE_PASSWORD}'; "
        f"ELSE ALTER ROLE {ROLE} LOGIN PASSWORD '{ROLE_PASSWORD}'; "
        f"END IF; END $$"
    ))
    await conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {ROLE}"))
    await conn.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ROLE}"))
    await conn.execute(text(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {ROLE}"))
    for table in TENANT_TABLES:
        await conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))
        await conn.execute(text(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY"))
        await conn.execute(text(f"DROP POLICY IF EXISTS tenant_isolation ON {table}"))
        await conn.execute(text(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = {GUC}) WITH CHECK (tenant_id = {GUC})"
        ))


def bind_tenant(session: AsyncSession, tenant_id: Any) -> None:
    """Set the ``app.tenant_id`` GUC as the first statement of every transaction in this session."""

    def _apply(_session: Any, _transaction: Any, connection: Any) -> None:
        connection.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})

    event.listen(session.sync_session, "after_begin", _apply)
