"""usage_records dedupe key (idempotent metering)

Revision ID: 0007
Revises: 0006
Create Date: 2026-08-20 20:00:00.000000

"""
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE usage_records ADD COLUMN dedupe_key text")
    op.execute("CREATE UNIQUE INDEX usage_records_dedupe ON usage_records(tenant_id, dedupe_key)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS usage_records_dedupe")
    op.execute("ALTER TABLE usage_records DROP COLUMN IF EXISTS dedupe_key")
