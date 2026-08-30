"""receptionist_versions (configuration versioning)

Revision ID: 0012
Revises: 0011
Create Date: 2026-08-31 10:00:00.000000

"""
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
CREATE TABLE receptionist_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  config jsonb NOT NULL DEFAULT '{}',
  status text NOT NULL DEFAULT 'DRAFT'
    CHECK (status IN ('DRAFT','PUBLISHED','ARCHIVED')),
  created_by text,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz
)
    """)
    op.execute("CREATE INDEX receptionist_versions_tenant_time "
               "ON receptionist_versions(tenant_id, created_at DESC)")
    # At most one editable draft and one live published version per tenant.
    op.execute("CREATE UNIQUE INDEX receptionist_versions_one_draft "
               "ON receptionist_versions(tenant_id) WHERE status = 'DRAFT'")
    op.execute("CREATE UNIQUE INDEX receptionist_versions_one_published "
               "ON receptionist_versions(tenant_id) WHERE status = 'PUBLISHED'")

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON receptionist_versions TO app_user")

    op.execute("ALTER TABLE receptionist_versions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE receptionist_versions FORCE ROW LEVEL SECURITY")
    op.execute(f"""
CREATE POLICY tenant_isolation ON receptionist_versions
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON receptionist_versions")
    op.execute("ALTER TABLE receptionist_versions DISABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON receptionist_versions FROM app_user")
    op.execute("DROP TABLE IF EXISTS receptionist_versions CASCADE")
