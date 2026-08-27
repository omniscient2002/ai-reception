"""Row-level security for spine tenant tables.

Mirrors the proven ``receptionist`` pattern (migration 0002): a dedicated login role
(``spine_app_user``) with a per-table ``tenant_isolation`` policy keyed on the session GUC
``app.tenant_id``. ``FORCE ROW LEVEL SECURITY`` keeps the policy effective even for the
table owner. An unset/empty GUC yields ``NULL``, so every comparison is ``NULL`` → denied.

RLS remains effective even if application-level tenant filtering is buggy or absent — the
database confines rows, not the application.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

ROLE = "spine_app_user"
ROLE_PASSWORD = "spine_dev_only"

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

# Tenant-scoped tables. Global infrastructure tables (execution_claims, aggregate_versions)
# are coordination tables and are intentionally NOT RLS-scoped.
TENANT_TABLES = ["spine_bookings", "spine_outbox_events", "spine_action_executions",
                 "spine_effect_state", "spine_effect_attempts", "spine_integration_configs",
                 "spine_webhook_inbox"]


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
        await conn.execute(text(
            f"DROP POLICY IF EXISTS tenant_isolation ON {table}"
        ))
        await conn.execute(text(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (tenant_id = {GUC}) WITH CHECK (tenant_id = {GUC})"
        ))
    await _enable_append_only_audit(conn)


async def _enable_append_only_audit(conn: AsyncConnection) -> None:
    """Make the audit trail append-only at the database level.

    ``spine_action_executions`` may be INSERTed but never UPDATE'd or DELETE'd — not even
    by the table owner — so audit evidence cannot be tampered with via direct SQL.
    """
    await conn.execute(text("""
        CREATE OR REPLACE FUNCTION spine_block_audit_mutation() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'spine_action_executions is append-only';
        END;
        $$ LANGUAGE plpgsql
    """))
    await conn.execute(text("DROP TRIGGER IF EXISTS spine_audit_append_only ON spine_action_executions"))
    await conn.execute(text("""
        CREATE TRIGGER spine_audit_append_only
        BEFORE UPDATE OR DELETE ON spine_action_executions
        FOR EACH ROW EXECUTE FUNCTION spine_block_audit_mutation()
    """))


def bind_tenant(session: AsyncSession, tenant_id: UUID) -> None:
    """Set the ``app.tenant_id`` GUC as the first statement of every transaction in this session.

    Re-applied on every ``after_begin`` (including autobegin after a rollback), so a mid-unit
    rollback cannot silently drop the tenant confinement.
    """

    def _apply(_session: Any, _transaction: Any, connection: Any) -> None:
        connection.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})

    event.listen(session.sync_session, "after_begin", _apply)
