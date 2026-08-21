"""consent fields and data-subject requests (DPDP erasure/export)

Revision ID: 0009
Revises: 0008
Create Date: 2026-08-21 10:00:00.000000

"""
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("ALTER TABLE customers ADD COLUMN consent jsonb NOT NULL DEFAULT '{}'")
    op.execute("ALTER TABLE calls ADD COLUMN recording_consent boolean NOT NULL DEFAULT false")
    op.execute("ALTER TABLE calls ADD COLUMN recording_consent_at timestamptz")
    op.execute("ALTER TABLE agents ADD COLUMN settings jsonb NOT NULL DEFAULT '{}'")

    op.execute("""
CREATE TABLE dsr_requests (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  kind text NOT NULL CHECK (kind IN ('erasure','export')),
  subject_type text NOT NULL CHECK (subject_type IN ('customer','tenant')),
  subject_id uuid NOT NULL,
  status text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','processing','completed','failed')),
  requested_by text,
  error text,
  receipt jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz
)
    """)
    op.execute("CREATE INDEX dsr_requests_tenant ON dsr_requests(tenant_id, status)")

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON dsr_requests TO app_user")
    op.execute("ALTER TABLE dsr_requests ENABLE ROW LEVEL SECURITY")
    op.execute(f"""
CREATE POLICY tenant_isolation ON dsr_requests
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON dsr_requests")
    op.execute("ALTER TABLE dsr_requests DISABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON dsr_requests FROM app_user")
    op.execute("DROP TABLE IF EXISTS dsr_requests CASCADE")
    op.execute("ALTER TABLE agents DROP COLUMN IF EXISTS settings")
    op.execute("ALTER TABLE calls DROP COLUMN IF EXISTS recording_consent_at")
    op.execute("ALTER TABLE calls DROP COLUMN IF EXISTS recording_consent")
    op.execute("ALTER TABLE customers DROP COLUMN IF EXISTS consent")
