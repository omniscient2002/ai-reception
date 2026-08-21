"""per-tenant hashed api keys

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-20 12:00:00.000000

"""
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
CREATE TABLE api_keys (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  name text NOT NULL,
  key_hash text NOT NULL,
  key_prefix text NOT NULL,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked')),
  created_at timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz,
  revoked_at timestamptz
)
    """)
    op.execute("CREATE UNIQUE INDEX api_keys_hash ON api_keys(key_hash)")
    op.execute("CREATE INDEX api_keys_tenant ON api_keys(tenant_id)")

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON api_keys TO app_user")
    op.execute("ALTER TABLE api_keys ENABLE ROW LEVEL SECURITY")
    # Auth lookup must work before the tenant is known (the key IS the tenant
    # resolution). Writes are confined to the resolved tenant.
    op.execute("CREATE POLICY api_keys_auth ON api_keys FOR SELECT USING (true)")
    op.execute(f"""
CREATE POLICY api_keys_write ON api_keys
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS api_keys_write ON api_keys")
    op.execute("DROP POLICY IF EXISTS api_keys_auth ON api_keys")
    op.execute("ALTER TABLE api_keys DISABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON api_keys FROM app_user")
    op.execute("DROP TABLE IF EXISTS api_keys CASCADE")
