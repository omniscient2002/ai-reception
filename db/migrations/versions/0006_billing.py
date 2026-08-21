"""usage cost columns, subscriptions, invoices (billing)

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-20 18:00:00.000000

"""
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None

GUC = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    # Two cost columns on every usage row (doc §24.1): unit_cost_paise is what
    # the provider charges us; billable_cost_paise is what we charge the tenant.
    # Snapshotted at write time so price changes never rewrite history.
    op.execute("ALTER TABLE usage_records ADD COLUMN unit_cost_paise bigint NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE usage_records ADD COLUMN billable_cost_paise bigint NOT NULL DEFAULT 0")

    op.execute("""
CREATE TABLE subscriptions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  provider text NOT NULL DEFAULT 'razorpay',
  provider_subscription_id text NOT NULL,
  provider_customer_id text,
  plan_id text NOT NULL DEFAULT 'starter',
  status text NOT NULL DEFAULT 'trial'
    CHECK (status IN ('trial','active','past_due','cancelled','completed')),
  current_period_start timestamptz,
  current_period_end timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, provider_subscription_id)
)
    """)
    op.execute("CREATE INDEX subscriptions_tenant ON subscriptions(tenant_id)")

    op.execute("""
CREATE TABLE invoices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  subscription_id uuid REFERENCES subscriptions(id),
  provider text NOT NULL DEFAULT 'razorpay',
  provider_invoice_id text NOT NULL,
  amount_paise bigint NOT NULL DEFAULT 0,
  tax_paise bigint NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT 'issued' CHECK (status IN ('issued','paid','failed','refunded')),
  issued_at timestamptz,
  paid_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, provider_invoice_id)
)
    """)
    op.execute("CREATE INDEX invoices_tenant ON invoices(tenant_id)")

    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON subscriptions TO app_user")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON invoices TO app_user")

    for table in ("subscriptions", "invoices"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""
CREATE POLICY tenant_isolation ON {table}
  USING (tenant_id = {GUC})
  WITH CHECK (tenant_id = {GUC})
        """)


def downgrade() -> None:
    for table in ("invoices", "subscriptions"):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON {table} FROM app_user")
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("ALTER TABLE usage_records DROP COLUMN IF EXISTS billable_cost_paise")
    op.execute("ALTER TABLE usage_records DROP COLUMN IF EXISTS unit_cost_paise")
