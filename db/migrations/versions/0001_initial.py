"""initial

Revision ID: 0001
Revises: 
Create Date: 2026-08-19 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")

    sql = """
CREATE TABLE tenants (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  vertical text NOT NULL DEFAULT 'dental',
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('trial','active','suspended')),
  timezone text NOT NULL DEFAULT 'Asia/Kolkata',
  settings jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE businesses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  name text NOT NULL,
  address jsonb,
  phone_e164 text,
  timezone text NOT NULL DEFAULT 'Asia/Kolkata',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX businesses_tenant_idx ON businesses(tenant_id);

CREATE TABLE phone_numbers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid REFERENCES businesses(id),
  provider text NOT NULL,
  number_e164 text NOT NULL,
  voice_assistant_ref text,
  status text NOT NULL DEFAULT 'active',
  UNIQUE (provider, number_e164)
);

CREATE TABLE agents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid NOT NULL REFERENCES businesses(id),
  name text NOT NULL,
  persona text NOT NULL DEFAULT 'friendly receptionist',
  languages text[] NOT NULL DEFAULT '{en-IN,hi}',
  handoff_number_e164 text,
  status text NOT NULL DEFAULT 'active'
);
CREATE INDEX agents_tenant_idx ON agents(tenant_id);

CREATE TABLE customers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  full_name text NOT NULL,
  phone_e164 text NOT NULL,
  language_preference text NOT NULL DEFAULT 'en-IN',
  notes text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, phone_e164)
);

CREATE TABLE doctors (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid NOT NULL REFERENCES businesses(id),
  full_name text NOT NULL,
  specialty text,
  status text NOT NULL DEFAULT 'active'
);
CREATE INDEX doctors_tenant_idx ON doctors(tenant_id);

CREATE TABLE services (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  name text NOT NULL,
  duration_min int NOT NULL CHECK (duration_min BETWEEN 5 AND 480),
  buffer_before_min int NOT NULL DEFAULT 0,
  buffer_after_min int NOT NULL DEFAULT 0,
  price_paise bigint CHECK (price_paise >= 0),
  active boolean NOT NULL DEFAULT true,
  UNIQUE (tenant_id, name)
);

CREATE TABLE business_hours (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid REFERENCES businesses(id),
  doctor_id uuid REFERENCES doctors(id),
  weekday smallint NOT NULL CHECK (weekday BETWEEN 0 AND 6),
  start_time time NOT NULL,
  end_time time NOT NULL,
  kind text NOT NULL DEFAULT 'work' CHECK (kind IN ('work','break')),
  CHECK (end_time > start_time)
);
CREATE INDEX business_hours_lookup ON business_hours(tenant_id, doctor_id, weekday);

CREATE TABLE holidays (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid REFERENCES businesses(id),
  doctor_id uuid REFERENCES doctors(id),
  date date NOT NULL,
  name text,
  kind text NOT NULL DEFAULT 'holiday' CHECK (kind IN ('holiday','leave','blocked'))
);
CREATE INDEX holidays_lookup ON holidays(tenant_id, doctor_id, date);

CREATE TABLE appointments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid NOT NULL REFERENCES businesses(id),
  customer_id uuid NOT NULL REFERENCES customers(id),
  doctor_id uuid NOT NULL REFERENCES doctors(id),
  service_id uuid NOT NULL REFERENCES services(id),
  slot tstzrange NOT NULL,
  start_at timestamptz NOT NULL,
  end_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'CONFIRMED'
    CHECK (status IN ('CONFIRMED','RESCHEDULED','CANCELLED','COMPLETED','NO_SHOW')),
  active boolean GENERATED ALWAYS AS (status = 'CONFIRMED') STORED,
  superseded_by uuid REFERENCES appointments(id),
  cancellation_reason text,
  confirmation_code text NOT NULL,
  source text NOT NULL DEFAULT 'ai_call',
  booked_via_call_id uuid,
  notes text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT no_double_booking EXCLUDE USING gist
    (tenant_id WITH =, doctor_id WITH =, slot WITH &&) WHERE (active)
);
CREATE UNIQUE INDEX appointments_one_per_day ON appointments(
  tenant_id, customer_id, doctor_id, ((start_at AT TIME ZONE 'Asia/Kolkata')::date))
  WHERE active;
CREATE INDEX appointments_doctor_time ON appointments(tenant_id, doctor_id, start_at)
  WHERE active;
CREATE INDEX appointments_customer ON appointments(tenant_id, customer_id) WHERE active;

CREATE TABLE appointment_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  appointment_id uuid NOT NULL REFERENCES appointments(id),
  type text NOT NULL,
  actor text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX appointment_events_appt ON appointment_events(appointment_id);

CREATE TABLE conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  agent_id uuid NOT NULL REFERENCES agents(id),
  customer_id uuid REFERENCES customers(id),
  channel text NOT NULL DEFAULT 'phone',
  state text NOT NULL DEFAULT 'CALL_STARTED',
  collected_details jsonb NOT NULL DEFAULT '{}',
  started_at timestamptz NOT NULL DEFAULT now(),
  ended_at timestamptz
);

CREATE TABLE calls (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  conversation_id uuid NOT NULL REFERENCES conversations(id),
  agent_id uuid NOT NULL REFERENCES agents(id),
  provider text NOT NULL DEFAULT 'vapi',
  provider_call_id text NOT NULL,
  direction text NOT NULL DEFAULT 'inbound',
  caller_phone_e164 text,
  status text NOT NULL DEFAULT 'RINGING'
    CHECK (status IN ('RINGING','ACTIVE','TRANSFERRING','ENDING','ENDED','FAILED')),
  outcome text,
  transcript_text text,
  summary text,
  policy_date_ist date,
  started_at timestamptz, ended_at timestamptz,
  duration_seconds int,
  UNIQUE (provider, provider_call_id)
);
CREATE INDEX calls_tenant_time_idx ON calls(tenant_id, started_at DESC);
CREATE INDEX calls_conversation ON calls(conversation_id);

CREATE TABLE call_events (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id uuid NOT NULL,
  call_id uuid NOT NULL REFERENCES calls(id),
  seq int NOT NULL,
  provider_event_id text,
  type text NOT NULL,
  payload jsonb NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (call_id, seq)
);

CREATE TABLE tool_executions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  call_id uuid NOT NULL REFERENCES calls(id),
  conversation_id uuid NOT NULL,
  tool_name text NOT NULL,
  args jsonb NOT NULL,
  idempotency_key text NOT NULL,
  status text NOT NULL,
  result jsonb,
  error_code text,
  latency_ms int,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key)
);

CREATE TABLE outbox_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  type text NOT NULL,
  payload jsonb NOT NULL,
  dedupe_key text NOT NULL,
  status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','DISPATCHED','DONE','FAILED')),
  attempts int NOT NULL DEFAULT 0,
  next_retry_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  dispatched_at timestamptz
);
CREATE UNIQUE INDEX outbox_dedupe ON outbox_events(tenant_id, dedupe_key);
CREATE INDEX outbox_pending ON outbox_events(id) WHERE status = 'PENDING';

CREATE TABLE processed_events (
  consumer text NOT NULL,
  dedupe_key text NOT NULL,
  processed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (consumer, dedupe_key)
);

CREATE TABLE messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  customer_id uuid REFERENCES customers(id),
  channel text NOT NULL,
  direction text NOT NULL DEFAULT 'outbound',
  template text, body text,
  provider_message_id text,
  related_appointment_id uuid REFERENCES appointments(id),
  status text NOT NULL DEFAULT 'QUEUED'
    CHECK (status IN ('QUEUED','SENT','DELIVERED','FAILED','DLQ')),
  idempotency_key text NOT NULL,
  sent_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key)
);
CREATE UNIQUE INDEX messages_provider_dedupe
  ON messages(tenant_id, channel, provider_message_id)
  WHERE provider_message_id IS NOT NULL;

CREATE TABLE usage_records (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id uuid NOT NULL,
  kind text NOT NULL,
  quantity numeric NOT NULL,
  call_id uuid,
  provider text,
  recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX usage_tenant_time ON usage_records(tenant_id, recorded_at);

CREATE TABLE webhook_inbox (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider text NOT NULL,
  headers jsonb NOT NULL,
  raw_body text NOT NULL,
  verified boolean NOT NULL,
  received_at timestamptz NOT NULL DEFAULT now()
);
    """
    for stmt in sql.split(';'):
        stmt = stmt.strip()
        if stmt:
            op.execute(stmt)

def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS webhook_inbox CASCADE;")
    op.execute("DROP TABLE IF EXISTS usage_records CASCADE;")
    op.execute("DROP TABLE IF EXISTS messages CASCADE;")
    op.execute("DROP TABLE IF EXISTS processed_events CASCADE;")
    op.execute("DROP TABLE IF EXISTS outbox_events CASCADE;")
    op.execute("DROP TABLE IF EXISTS tool_executions CASCADE;")
    op.execute("DROP TABLE IF EXISTS call_events CASCADE;")
    op.execute("DROP TABLE IF EXISTS calls CASCADE;")
    op.execute("DROP TABLE IF EXISTS conversations CASCADE;")
    op.execute("DROP TABLE IF EXISTS appointment_events CASCADE;")
    op.execute("DROP TABLE IF EXISTS appointments CASCADE;")
    op.execute("DROP TABLE IF EXISTS holidays CASCADE;")
    op.execute("DROP TABLE IF EXISTS business_hours CASCADE;")
    op.execute("DROP TABLE IF EXISTS services CASCADE;")
    op.execute("DROP TABLE IF EXISTS doctors CASCADE;")
    op.execute("DROP TABLE IF EXISTS customers CASCADE;")
    op.execute("DROP TABLE IF EXISTS agents CASCADE;")
    op.execute("DROP TABLE IF EXISTS phone_numbers CASCADE;")
    op.execute("DROP TABLE IF EXISTS businesses CASCADE;")
    op.execute("DROP TABLE IF EXISTS tenants CASCADE;")
