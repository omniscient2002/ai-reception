"""users and memberships (dashboard identity plane)

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-20 14:00:00.000000

"""
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute("""
CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  subject text NOT NULL,
  email text NOT NULL,
  full_name text,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  created_at timestamptz NOT NULL DEFAULT now()
)
    """)
    op.execute("CREATE UNIQUE INDEX users_subject ON users(subject)")

    op.execute("""
CREATE TABLE memberships (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  user_id uuid NOT NULL REFERENCES users(id),
  role text NOT NULL CHECK (role IN ('owner','admin','staff','viewer')),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled')),
  invited_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, user_id)
)
    """)
    op.execute("CREATE INDEX memberships_user ON memberships(user_id)")
    op.execute("CREATE INDEX memberships_tenant ON memberships(tenant_id)")

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON users TO app_user")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON memberships TO app_user")

    # users: global profile table (no tenant_id). Readable for identity
    # resolution; never writable from request paths.
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY users_read ON users FOR SELECT USING (true)")

    # memberships: authorization lookup happens before the tenant is known
    # (membership check IS the resolution). Writes confined to own tenant.
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY memberships_auth ON memberships FOR SELECT USING (true)")
    op.execute(f"""
CREATE POLICY memberships_write ON memberships
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS memberships_write ON memberships")
    op.execute("DROP POLICY IF EXISTS memberships_auth ON memberships")
    op.execute("ALTER TABLE memberships DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS users_read ON users")
    op.execute("ALTER TABLE users DISABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL ON users FROM app_user")
    op.execute("REVOKE ALL ON memberships FROM app_user")
    op.execute("DROP TABLE IF EXISTS memberships CASCADE")
    op.execute("DROP TABLE IF EXISTS users CASCADE")
