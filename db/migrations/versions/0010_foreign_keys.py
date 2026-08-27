"""foreign keys: referential integrity (phase 1)

Revision ID: 0010
Revises: 0009
Create Date: 2026-08-22 12:00:00.000000

"""
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


# Tenant-scoped tables whose tenant_id must reference tenants(id). dsr_requests
# already declares its FK in 0009; security_events.tenant_id is a nullable audit
# column and intentionally left unconstrained.
TENANT_TABLES = [
    "businesses", "phone_numbers", "agents", "customers", "doctors", "services",
    "business_hours", "holidays", "appointments", "appointment_events",
    "conversations", "calls", "call_events", "tool_executions", "outbox_events",
    "messages", "usage_records", "api_keys", "memberships", "calendar_connections",
    "external_resource_mappings", "subscriptions", "invoices",
]


def upgrade() -> None:
    # Backfill: drop orphaned tenant rows before adding the constraints.
    for t in TENANT_TABLES:
        op.execute(
            f"DELETE FROM {t} x WHERE NOT EXISTS "
            f"(SELECT 1 FROM tenants tnt WHERE tnt.id = x.tenant_id)"
        )

    # Backfill: drop orphaned booking/entity references.
    op.execute("DELETE FROM appointments a WHERE NOT EXISTS (SELECT 1 FROM businesses b WHERE b.id = a.business_id)")
    op.execute("DELETE FROM appointments a WHERE NOT EXISTS (SELECT 1 FROM customers c WHERE c.id = a.customer_id)")
    op.execute("DELETE FROM appointments a WHERE NOT EXISTS (SELECT 1 FROM doctors d WHERE d.id = a.doctor_id)")
    op.execute("DELETE FROM appointments a WHERE NOT EXISTS (SELECT 1 FROM services s WHERE s.id = a.service_id)")
    op.execute("DELETE FROM appointment_events e WHERE NOT EXISTS (SELECT 1 FROM appointments a WHERE a.id = e.appointment_id)")
    op.execute("DELETE FROM agents a WHERE NOT EXISTS (SELECT 1 FROM businesses b WHERE b.id = a.business_id)")
    op.execute("DELETE FROM doctors d WHERE NOT EXISTS (SELECT 1 FROM businesses b WHERE b.id = d.business_id)")

    # tenant_id -> tenants(id): deleting a tenant cascades to its data.
    for t in TENANT_TABLES:
        op.execute(
            f"ALTER TABLE {t} ADD CONSTRAINT fk_{t}_tenant "
            "FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE"
        )

    # Intra-tenant referential integrity (booking correctness core).
    op.execute("ALTER TABLE appointments ADD CONSTRAINT fk_appointments_business FOREIGN KEY (business_id) REFERENCES businesses(id)")
    op.execute("ALTER TABLE appointments ADD CONSTRAINT fk_appointments_customer FOREIGN KEY (customer_id) REFERENCES customers(id)")
    op.execute("ALTER TABLE appointments ADD CONSTRAINT fk_appointments_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id)")
    op.execute("ALTER TABLE appointments ADD CONSTRAINT fk_appointments_service FOREIGN KEY (service_id) REFERENCES services(id)")
    op.execute("ALTER TABLE appointment_events ADD CONSTRAINT fk_appointment_events_appointment FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE CASCADE")
    op.execute("ALTER TABLE agents ADD CONSTRAINT fk_agents_business FOREIGN KEY (business_id) REFERENCES businesses(id)")
    op.execute("ALTER TABLE doctors ADD CONSTRAINT fk_doctors_business FOREIGN KEY (business_id) REFERENCES businesses(id)")


def downgrade() -> None:
    op.execute("ALTER TABLE doctors DROP CONSTRAINT IF EXISTS fk_doctors_business")
    op.execute("ALTER TABLE agents DROP CONSTRAINT IF EXISTS fk_agents_business")
    op.execute("ALTER TABLE appointment_events DROP CONSTRAINT IF EXISTS fk_appointment_events_appointment")
    op.execute("ALTER TABLE appointments DROP CONSTRAINT IF EXISTS fk_appointments_service")
    op.execute("ALTER TABLE appointments DROP CONSTRAINT IF EXISTS fk_appointments_doctor")
    op.execute("ALTER TABLE appointments DROP CONSTRAINT IF EXISTS fk_appointments_customer")
    op.execute("ALTER TABLE appointments DROP CONSTRAINT IF EXISTS fk_appointments_business")
    for t in reversed(TENANT_TABLES):
        op.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS fk_{t}_tenant")
