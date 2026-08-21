"""rate cards and plans (billing cost sources)

Revision ID: 0008
Revises: 0007
Create Date: 2026-08-20 22:00:00.000000

"""
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE rate_cards (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  provider text NOT NULL,
  kind text NOT NULL,
  rate_paise bigint NOT NULL,
  effective_from timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now()
)
    """)
    op.execute("CREATE INDEX rate_cards_lookup ON rate_cards(provider, kind, effective_from DESC)")

    op.execute("""
CREATE TABLE plans (
  id text PRIMARY KEY,
  name text NOT NULL,
  per_minute_paise bigint NOT NULL DEFAULT 0,
  per_message_paise bigint NOT NULL DEFAULT 0,
  monthly_base_paise bigint NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now()
)
    """)

    # Platform config defaults (product decision placeholders). Cost columns
    # snapshot from these at write time, so later price edits never rewrite
    # history.
    op.execute("INSERT INTO plans (id, name, per_minute_paise, per_message_paise, monthly_base_paise) VALUES "
               "('starter', 'Starter', 300, 50, 0), "
               "('growth', 'Growth', 250, 40, 0), "
               "('scale', 'Scale', 200, 30, 0)")
    op.execute("INSERT INTO rate_cards (provider, kind, rate_paise) VALUES "
               "('vapi', 'call_minute', 200), "
               "('whatsapp', 'whatsapp_msg', 25)")

    # Platform-global tables: readable by the RLS subject, writable only by the
    # owner role (operators). No tenant scoping.
    op.execute("GRANT SELECT ON rate_cards TO app_user")
    op.execute("GRANT SELECT ON plans TO app_user")


def downgrade() -> None:
    op.execute("REVOKE ALL ON plans FROM app_user")
    op.execute("REVOKE ALL ON rate_cards FROM app_user")
    op.execute("DROP TABLE IF EXISTS plans CASCADE")
    op.execute("DROP TABLE IF EXISTS rate_cards CASCADE")
