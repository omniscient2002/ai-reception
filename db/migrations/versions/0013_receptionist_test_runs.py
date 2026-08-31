"""receptionist_test_runs (durable test runner jobs)

Revision ID: 0013
Revises: 0012
Create Date: 2026-08-31 12:00:00.000000

"""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
CREATE TABLE receptionist_test_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  receptionist_version_id uuid NOT NULL REFERENCES receptionist_versions(id),
  scenario_id text NOT NULL,
  input text,
  status text NOT NULL DEFAULT 'QUEUED'
    CHECK (status IN ('QUEUED','RUNNING','COMPLETED','FAILED','CANCELLED')),
  error_code text,
  error_message text,
  result jsonb,
  idempotency_key text NOT NULL,
  created_by text,
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz,
  completed_at timestamptz
)
    """)
    op.execute("CREATE UNIQUE INDEX receptionist_test_runs_idem "
               "ON receptionist_test_runs(tenant_id, idempotency_key)")
    op.execute("CREATE INDEX receptionist_test_runs_tenant_time "
               "ON receptionist_test_runs(tenant_id, created_at DESC)")
    op.execute("CREATE INDEX receptionist_test_runs_version "
               "ON receptionist_test_runs(receptionist_version_id)")

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON receptionist_test_runs TO app_user")

    op.execute("ALTER TABLE receptionist_test_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE receptionist_test_runs FORCE ROW LEVEL SECURITY")
    op.execute(f"""
CREATE POLICY tenant_isolation ON receptionist_test_runs
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tenant_isolation ON receptionist_test_runs")
    op.execute("ALTER TABLE receptionist_test_runs DISABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON receptionist_test_runs FROM app_user")
    op.execute("DROP TABLE IF EXISTS receptionist_test_runs CASCADE")
