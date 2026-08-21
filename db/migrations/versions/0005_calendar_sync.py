"""calendar connections and external resource mappings

Revision ID: 0005
Revises: 0004
Create Date: 2026-08-20 16:00:00.000000

"""
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
CREATE TABLE calendar_connections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  doctor_id uuid REFERENCES doctors(id),
  provider text NOT NULL CHECK (provider IN ('internal','google','microsoft')),
  calendar_id text NOT NULL,
  credential jsonb NOT NULL DEFAULT '{}',
  conflict_mode text NOT NULL DEFAULT 'ADVISORY' CHECK (conflict_mode IN ('ENFORCED','ADVISORY','IGNORE')),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, doctor_id, provider, calendar_id)
)
    """)
    op.execute("CREATE INDEX calendar_connections_tenant ON calendar_connections(tenant_id)")

    op.execute("""
CREATE TABLE external_resource_mappings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  external_system text NOT NULL,
  external_id text NOT NULL,
  resource_type text NOT NULL,
  resource_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (external_system, external_id),
  UNIQUE (resource_type, resource_id)
)
    """)
    op.execute("CREATE INDEX ext_map_tenant ON external_resource_mappings(tenant_id)")

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON calendar_connections TO app_user")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON external_resource_mappings TO app_user")

    for table in ("calendar_connections", "external_resource_mappings"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""
CREATE POLICY tenant_isolation ON {table}
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
        """)


def downgrade() -> None:
    for table in ("external_resource_mappings", "calendar_connections"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM app_user")
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
