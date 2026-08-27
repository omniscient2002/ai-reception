"""store the tenant-local booking day for one-per-day uniqueness

Revision ID: 0011
Revises: 0010
Create Date: 2026-08-22 13:00:00.000000

"""
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The one-per-day index previously baked AT TIME ZONE 'Asia/Kolkata'
    # regardless of Tenant.timezone. Store the tenant-local day explicitly so
    # the uniqueness constraint is correct for any tenant timezone.
    op.execute("ALTER TABLE appointments ADD COLUMN appointment_day date;")
    op.execute(
        "UPDATE appointments a SET appointment_day = "
        "(a.start_at AT TIME ZONE COALESCE(t.timezone, 'Asia/Kolkata'))::date "
        "FROM tenants t WHERE t.id = a.tenant_id;"
    )
    op.execute("ALTER TABLE appointments ALTER COLUMN appointment_day SET NOT NULL;")
    op.execute("DROP INDEX appointments_one_per_day;")
    op.execute(
        "CREATE UNIQUE INDEX appointments_one_per_day ON appointments("
        "tenant_id, customer_id, doctor_id, appointment_day) WHERE active;"
    )


def downgrade() -> None:
    op.execute("DROP INDEX appointments_one_per_day;")
    op.execute(
        "CREATE UNIQUE INDEX appointments_one_per_day ON appointments("
        "tenant_id, customer_id, doctor_id, "
        "((start_at AT TIME ZONE 'Asia/Kolkata')::date)) WHERE active;"
    )
    op.execute("ALTER TABLE appointments DROP COLUMN appointment_day;")
