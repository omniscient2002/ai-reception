"""security events, app_user role, row level security

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-20 10:00:00.000000

"""
import os

from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

# Tenant-scoped tables get a strict isolation policy: rows are visible/writable
# only when the session GUC app.tenant_id matches. Unset/empty GUC -> NULL ->
# every comparison is NULL -> deny. Owners/superusers bypass RLS (workers,
# dispatcher, migrations run as the owner role by design).
TENANT_TABLES = [
    "businesses",
    "agents",
    "customers",
    "doctors",
    "services",
    "business_hours",
    "holidays",
    "appointments",
    "appointment_events",
    "conversations",
    "calls",
    "call_events",
    "tool_executions",
    "outbox_events",
    "messages",
    "usage_records",
]

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def _run(sql: str) -> None:
    for stmt in sql.split(";"):
        stmt = stmt.strip()
        if stmt:
            op.execute(stmt)


def upgrade() -> None:
    _run("""
CREATE TABLE security_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id uuid,
  kind text NOT NULL,
  actor text,
  source_ip inet,
  detail jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX security_events_tenant_time ON security_events(tenant_id, created_at DESC);
CREATE INDEX security_events_kind_time ON security_events(kind, created_at DESC);
    """)

    password = os.environ.get("APP_USER_PASSWORD", "app_user_dev_only")
    escaped = password.replace("'", "''")
    op.execute(f"""
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_user') THEN
    CREATE ROLE app_user LOGIN PASSWORD '{escaped}';
  ELSE
    ALTER ROLE app_user LOGIN PASSWORD '{escaped}';
  END IF;
END
$$
    """)

    op.execute("GRANT USAGE ON SCHEMA public TO app_user")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user")

    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""
CREATE POLICY tenant_isolation ON {table}
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
        """)

    # Resolution tables: SELECT must work before the tenant is known
    # (destination number -> tenant lookup). Writes still require the GUC.
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenants_read ON tenants FOR SELECT USING (true)")
    op.execute(f"""
CREATE POLICY tenants_write ON tenants
  USING (id = {GUC})
  WITH CHECK (id = {GUC})
    """)
    op.execute("ALTER TABLE phone_numbers ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY phone_numbers_resolve ON phone_numbers FOR SELECT USING (true)")
    op.execute(f"""
CREATE POLICY phone_numbers_write ON phone_numbers
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
    """)

    # Audit trail: must be writable even when authentication fails before any
    # tenant context exists; readable only for own-tenant or global rows.
    op.execute("ALTER TABLE security_events ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY security_events_insert ON security_events FOR INSERT WITH CHECK (true)")
    op.execute(f"""
CREATE POLICY security_events_read ON security_events FOR SELECT
  USING (tenant_id IS NULL OR tenant_id = {GUC})
    """)

    # webhook_inbox and processed_events are global infrastructure tables
    # (no tenant_id column); access is controlled by grants only.


def downgrade() -> None:
    for table in TENANT_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS tenants_write ON tenants")
    op.execute("DROP POLICY IF EXISTS tenants_read ON tenants")
    op.execute("ALTER TABLE tenants DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS phone_numbers_write ON phone_numbers")
    op.execute("DROP POLICY IF EXISTS phone_numbers_resolve ON phone_numbers")
    op.execute("ALTER TABLE phone_numbers DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS security_events_read ON security_events")
    op.execute("DROP POLICY IF EXISTS security_events_insert ON security_events")
    op.execute("ALTER TABLE security_events DISABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_user")
    op.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM app_user")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM app_user")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM app_user")
    op.execute("REVOKE USAGE ON SCHEMA public FROM app_user")
    # The role itself is intentionally NOT dropped: roles are cluster-global,
    # dropping breaks pooled connections (they keep the dead role's OID and
    # lose all grants when the role is recreated), and a re-upgrade must be
    # able to restore the exact same role identity.
    op.execute("DROP TABLE IF EXISTS security_events CASCADE")
