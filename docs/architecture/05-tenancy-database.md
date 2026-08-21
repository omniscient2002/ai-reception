# 12. Multi-Tenancy · 13. Database Design · 46. Database Schema

---

## 12. Multi-Tenancy

### 12.1 Model: shared schema + tenant_id + PostgreSQL RLS

Chosen over silo (DB-per-tenant) and bridge (schema-per-tenant) because: 1,000s of SMB
tenants make per-tenant DBs an ops nightmare; SMB data volumes don't need physical
isolation; RLS gives database-enforced isolation with one connection pool. Revisit
silo-DB only for a future enterprise/hospital tier with contractual isolation demands
(architecture supports it: tenant router can point a tenant at a dedicated DSN).

### 12.2 Tenant resolution — never trust input

| Entry point | Tenant comes from | Never from |
|---|---|---|
| Dashboard API | Verified JWT `tenant_ids[]` claim + `memberships` table check against path `tenant_id` | Request body, `X-Tenant-ID` header alone |
| Voice/telephony webhook | `phone_numbers` table: `provider_number → tenant_id` (+ assistant_id cross-check) | LLM args, webhook payload `tenant` fields |
| WhatsApp webhook | `integrations` table: WABA phone_number_id → tenant | Message content |
| Payment webhook | `subscriptions.provider_customer_id → tenant` | Amount/plan fields |
| Internal worker | Carried in signed job envelope, re-verified against DB | — |

Every resolved context is a `TenantContext(tenant_id, actor, permissions)` object created
once per request/job and passed down; nothing re-derives tenancy mid-flight.

### 12.3 Defense in depth (4 layers, each independently sufficient to stop a leak)

1. **Application authorization** — RBAC check per use case (`authz.require("appointment:read", ctx)`).
2. **Repository scoping** — every query built through tenant-scoped query helpers; raw SQL banned by lint + code review.
3. **PostgreSQL RLS** — `SET app.tenant_id` per transaction; policies on every tenant table (below). A bug in layers 1–2 still cannot read/write across tenants.
4. **DB roles** — `app_user` (RLS subject), `app_migrator` (DDL, bypass RLS), `app_readonly` (analytics, RLS subject), `app_replication`. App connects as `app_user` only.

```sql
-- Session GUC set by the UoW on every transaction:
--   SET LOCAL app.tenant_id = '<uuid>';  SET LOCAL app.actor_id = '<uuid>';

CREATE POLICY tenant_isolation ON appointments
  USING (tenant_id = current_setting('app.tenant_id')::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id')::uuid);
-- Applied to ALL tenant-scoped tables via a migration helper.
```

### 12.4 Tenant-aware everything else

- **Cache keys:** `{tenant}:{entity}:{id}`; flush per tenant on demand.
- **Queue jobs:** envelope carries `tenant_id`; workers re-resolve context; per-tenant
  concurrency caps prevent one tenant's bulk import starving others.
- **Logs/traces/metrics:** `tenant_id` on every record; alerts sliceable per tenant.
- **S3:** `s3://bucket/tenants/{tenant_id}/recordings/…` + bucket policy denying
  cross-prefix access from app role; per-tenant KMS data-key caching.
- **Rate limits:** per-tenant and per-IP separately.

### 12.5 Cross-tenant test strategy

Automated: for every endpoint/tool, an integration test creates tenants A & B, seeds B's
data, then attempts access as A (direct ID, UUID-guessing, idempotency-key replay,
webhook with forged mapping, RLS-off role check) — must fail with 403/REJECTED **and**
emit a `security_events` row. RLS verified by a test that runs queries with a *wrong*
`app.tenant_id` set.

---

## 13. Database Design

**PostgreSQL 16.** Rationale: exclusion constraints (anti-double-booking), RLS, JSONB for
provider payloads, mature PITR/read replicas. What stays OUT of Postgres: audio (S3),
full-text transcript search at scale (OpenSearch later — Postgres `tsvector` is fine to
start), high-volume time-series metrics (Prometheus). **No MongoDB/NoSQL** — there is no
workload here that justifies giving up transactions and constraints; "flexible schema"
needs are met by JSONB columns on otherwise relational tables.

- **Pooling:** PgBouncer (transaction mode) in front of RDS; app pool size = 2×CPU; workers separate small pool.
- **Migrations:** Alembic, expand-migrate-contract only (see `12`), tested in CI against prod-like snapshot.
- **Backups/DR:** RDS automated snapshots + **PITR (WAL)**, daily logical `pg_dump` to versioned S3 for table-level recovery, cross-region snapshot copy weekly. Restore drill monthly (automated in CI on schedule).
- **Replication:** Multi-AZ standby (sync) for failover; 1 read replica when dashboard analytics contends (lag-alerted; reads that must be fresh stay on primary).
- **Partitioning (only where justified):** `call_events`, `usage_records`, `outbox_events` (archived), `audit_logs` → **monthly range partitions** once > ~50M rows, via `pg_partman`. Everything else: plain tables.
- **Retention:** recordings per tenant setting (default 90 d) via S3 lifecycle; `call_events` hot 6 months → cold partitions detached to S3 (parquet) at 12 months; audit logs 7 years (healthcare-adjacent prudence); usage ledger forever (financial).

---

## 46. Database Schema (canonical DDL)

Conventions: `uuid` PKs default `gen_random_uuid()` (v7-style time-ordered via ULID at
app layer acceptable alternative); all timestamps `timestamptz` UTC; money as
`bigint` paise; every tenant table has `tenant_id NOT NULL REFERENCES tenants` + RLS
policy + composite indexes leading with `tenant_id`. Status columns are `text` with
`CHECK` constraints (easier evolution than PG enums).

```sql
-- ============ TENANCY & IDENTITY ============
CREATE TABLE tenants (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  vertical text NOT NULL DEFAULT 'dental',        -- dental|diagnostics|salon|auto|hotel|coaching
  status text NOT NULL DEFAULT 'trial' CHECK (status IN ('trial','active','suspended','closed')),
  timezone text NOT NULL DEFAULT 'Asia/Kolkata',
  settings jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE businesses (                        -- a tenant may have N locations
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  name text NOT NULL,
  address jsonb, phone_e164 text, email text,
  timezone text NOT NULL DEFAULT 'Asia/Kolkata',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX businesses_tenant_idx ON businesses(tenant_id);

CREATE TABLE users (                             -- dashboard users (global, not tenant rows)
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  idp_subject text NOT NULL UNIQUE,              -- Cognito sub — we never store passwords
  email citext NOT NULL UNIQUE,
  full_name text NOT NULL,
  status text NOT NULL DEFAULT 'active',
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE roles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL UNIQUE,                     -- owner|admin|staff|viewer
  permissions jsonb NOT NULL                     -- ["appointment:write","customer:read",...]
);

CREATE TABLE memberships (                       -- user ↔ tenant with role
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  user_id uuid NOT NULL REFERENCES users(id),
  role_id uuid NOT NULL REFERENCES roles(id),
  status text NOT NULL DEFAULT 'active',
  UNIQUE (tenant_id, user_id)
);

CREATE TABLE phone_numbers (                     -- THE trusted tenant resolver for calls
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid REFERENCES businesses(id),
  provider text NOT NULL,                        -- exotel|plivo|twilio
  number_e164 text NOT NULL,
  provider_sid text,                             -- provider's resource id
  voice_assistant_ref text,                      -- opaque assistant id we issued to Vapi
  status text NOT NULL DEFAULT 'active',
  UNIQUE (provider, number_e164)
);

CREATE TABLE agents (                            -- agent config per business
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid NOT NULL REFERENCES businesses(id),
  name text NOT NULL, persona text,
  languages text[] NOT NULL DEFAULT '{en-IN,hi}',
  active_policy_version int,
  handoff_number_e164 text,
  status text NOT NULL DEFAULT 'active'
);

-- ============ CONVERSATIONS & CALLS ============
CREATE TABLE conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  agent_id uuid NOT NULL REFERENCES agents(id),
  customer_id uuid,                              -- FK added after customers table
  channel text NOT NULL DEFAULT 'phone',
  state text NOT NULL DEFAULT 'CALL_STARTED',
  collected_details jsonb NOT NULL DEFAULT '{}', -- structured memory (name, prefs)
  policy_version int NOT NULL,
  started_at timestamptz NOT NULL DEFAULT now(),
  ended_at timestamptz
);
CREATE INDEX conversations_tenant_idx ON conversations(tenant_id, started_at DESC);

CREATE TABLE calls (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  conversation_id uuid NOT NULL REFERENCES conversations(id),
  provider text NOT NULL,                        -- vapi|livekit
  provider_call_id text NOT NULL,
  direction text NOT NULL DEFAULT 'inbound',
  caller_phone_e164 text,
  status text NOT NULL DEFAULT 'RINGING'
    CHECK (status IN ('RINGING','ACTIVE','TRANSFERRING','ENDING','ENDED','FAILED')),
  outcome text,                                  -- booked|cancelled|info|handoff|abandoned
  recording_s3_key text, transcript_s3_key text,
  recording_consent boolean NOT NULL DEFAULT false,
  policy_version int,
  started_at timestamptz, ended_at timestamptz,
  duration_seconds int, cost_estimate_paise bigint,
  UNIQUE (provider, provider_call_id)            -- webhook dedupe at DB level
);
CREATE INDEX calls_tenant_time_idx ON calls(tenant_id, started_at DESC);

CREATE TABLE call_events (                       -- append-only, immutable event log per call
  id bigint GENERATED ALWAYS AS IDENTITY,
  tenant_id uuid NOT NULL,
  call_id uuid NOT NULL REFERENCES calls(id),
  seq int NOT NULL,                              -- per-call ordering we assign
  provider_event_id text,                        -- for dedupe: UNIQUE below
  type text NOT NULL,                            -- call.started|speech.final|tool.call|...
  payload jsonb NOT NULL,                        -- normalized provider payload (redacted)
  late_arrival boolean NOT NULL DEFAULT false,
  received_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (call_id, seq)
) PARTITION BY RANGE (received_at);              -- monthly partitions via pg_partman
CREATE UNIQUE INDEX call_events_dedupe ON call_events(tenant_id, provider_event_id)
  WHERE provider_event_id IS NOT NULL;

-- ============ CRM ============
CREATE TABLE customers (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  full_name text NOT NULL,
  phone_e164 text NOT NULL,                      -- normalized at app layer
  email citext, notes text,
  language_preference text DEFAULT 'en-IN',
  reliability_score smallint,                    -- no-show driven
  consent jsonb NOT NULL DEFAULT '{}',           -- {recording: ts, whatsapp: ts, ...}
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, phone_e164)
);
ALTER TABLE conversations
  ADD CONSTRAINT conversations_customer_fk
  FOREIGN KEY (customer_id) REFERENCES customers(id);

-- ============ SCHEDULING ============
CREATE TABLE doctors (                           -- generic "resources"; name kept vertical-friendly
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid NOT NULL REFERENCES businesses(id),
  full_name text NOT NULL, specialty text,
  external_calendar_ref text,                    -- mapping to provider calendar id
  status text NOT NULL DEFAULT 'active'
);

CREATE TABLE services (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  name text NOT NULL,                            -- "Dental Cleaning"
  duration_min int NOT NULL CHECK (duration_min BETWEEN 5 AND 480),
  buffer_before_min int NOT NULL DEFAULT 0,
  buffer_after_min int NOT NULL DEFAULT 0,
  price_paise bigint CHECK (price_paise >= 0),
  slot_granularity_min int NOT NULL DEFAULT 15,
  active boolean NOT NULL DEFAULT true,
  UNIQUE (tenant_id, name)
);

CREATE TABLE business_hours (                    -- wall-clock rules, IANA zone on business
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid REFERENCES businesses(id),    -- null → tenant-wide default
  doctor_id uuid REFERENCES doctors(id),         -- null → business-level
  weekday smallint NOT NULL CHECK (weekday BETWEEN 0 AND 6),
  start_time time NOT NULL, end_time time NOT NULL,
  effective_from date, effective_to date,
  kind text NOT NULL DEFAULT 'work' CHECK (kind IN ('work','break')),
  CHECK (end_time > start_time)
);

CREATE TABLE holidays (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid REFERENCES businesses(id),
  doctor_id uuid REFERENCES doctors(id),         -- set → individual leave
  date date NOT NULL, name text,
  kind text NOT NULL DEFAULT 'holiday' CHECK (kind IN ('holiday','leave','blocked')),
  UNIQUE (tenant_id, COALESCE(business_id,'00000000-0000-0000-0000-000000000000'::uuid),
          COALESCE(doctor_id,'00000000-0000-0000-0000-000000000000'::uuid), date)
);

CREATE TABLE appointments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  business_id uuid NOT NULL REFERENCES businesses(id),
  customer_id uuid NOT NULL REFERENCES customers(id),
  doctor_id uuid NOT NULL REFERENCES doctors(id),
  service_id uuid NOT NULL REFERENCES services(id),
  slot tstzrange NOT NULL,                       -- [start, end+buffer_after)
  start_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'CONFIRMED'
    CHECK (status IN ('PENDING_HOLD','CONFIRMED','RESCHEDULED','CANCELLED','COMPLETED','NO_SHOW')),
  active boolean GENERATED ALWAYS AS (status IN ('PENDING_HOLD','CONFIRMED')) STORED,
  superseded_by uuid REFERENCES appointments(id),
  cancellation_reason text,
  confirmation_code text NOT NULL,               -- short human-friendly code
  source text NOT NULL DEFAULT 'ai_call',        -- ai_call|dashboard|walkin
  booked_via_call_id uuid,
  notes text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT no_double_booking EXCLUDE USING gist
    (tenant_id WITH =, doctor_id WITH =, slot WITH &&) WHERE (active)
);
CREATE UNIQUE INDEX appointments_one_per_day
  ON appointments(tenant_id, customer_id, doctor_id, ((start_at AT TIME ZONE 'Asia/Kolkata')::date))
  WHERE active;
CREATE INDEX appointments_doctor_time ON appointments(tenant_id, doctor_id, start_at)
  WHERE active;
CREATE INDEX appointments_customer ON appointments(tenant_id, customer_id) WHERE active;

CREATE TABLE appointment_events (                -- append-only lifecycle
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL, appointment_id uuid NOT NULL REFERENCES appointments(id),
  type text NOT NULL,                            -- booked|rescheduled|cancelled|completed|no_show
  actor text NOT NULL,                           -- ai_agent|user:{id}|system
  payload jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ============ INTEGRATIONS ============
CREATE TABLE integrations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  kind text NOT NULL,                            -- google_calendar|whatsapp|razorpay|...
  status text NOT NULL DEFAULT 'pending',        -- pending|active|error|revoked
  secret_ref text,                               -- Secrets Manager path — never raw tokens
  config jsonb NOT NULL DEFAULT '{}',
  UNIQUE (tenant_id, kind)
);

CREATE TABLE calendar_connections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  integration_id uuid NOT NULL REFERENCES integrations(id),
  doctor_id uuid REFERENCES doctors(id),
  provider text NOT NULL,                        -- google|microsoft
  external_calendar_id text NOT NULL,
  conflict_mode text NOT NULL DEFAULT 'ADVISORY' CHECK (conflict_mode IN ('ENFORCED','ADVISORY','IGNORE')),
  sync_token text, last_synced_at timestamptz,
  status text NOT NULL DEFAULT 'active'
);

CREATE TABLE external_resource_mappings (        -- our id ↔ provider id, any provider
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  entity_type text NOT NULL,                     -- appointment|customer|calendar_event
  entity_id uuid NOT NULL,
  provider text NOT NULL, external_id text NOT NULL,
  UNIQUE (tenant_id, entity_type, entity_id, provider)
);

CREATE TABLE calendar_syncs (                    -- per-appointment sync state
  appointment_id uuid PRIMARY KEY REFERENCES appointments(id),
  tenant_id uuid NOT NULL,
  status text NOT NULL DEFAULT 'PENDING'
    CHECK (status IN ('PENDING','SYNCED','CONFLICT','FAILED_RETRYING','DLQ')),
  external_event_id text, last_error text, attempts int NOT NULL DEFAULT 0,
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- ============ TOOLS / AGENT GOVERNANCE ============
CREATE TABLE agent_policies (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL, agent_id uuid NOT NULL REFERENCES agents(id),
  version int NOT NULL,
  payload jsonb NOT NULL,                        -- compiled canonical policy
  payload_hash text NOT NULL,
  published_by uuid, published_at timestamptz,
  UNIQUE (agent_id, version)
);

CREATE TABLE tool_executions (                   -- every tool call: authz+result+audit
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  call_id uuid NOT NULL REFERENCES calls(id),
  conversation_id uuid NOT NULL,
  tool_name text NOT NULL,
  args jsonb NOT NULL,                           -- validated args (redacted)
  idempotency_key text NOT NULL,
  status text NOT NULL,                          -- success|rejected|conflict|validation_error|unavailable
  result jsonb, error_code text,
  latency_ms int, state_at_call text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, idempotency_key)            -- THE idempotency guarantee
);

-- ============ EVENTS / OUTBOX ============
CREATE TABLE domain_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  aggregate_type text NOT NULL, aggregate_id uuid NOT NULL,
  type text NOT NULL,                            -- AppointmentBooked@v1
  version int NOT NULL DEFAULT 1,
  payload jsonb NOT NULL,
  occurred_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE outbox_events (                     -- transactional outbox
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  type text NOT NULL, payload jsonb NOT NULL,
  dedupe_key text NOT NULL,                      -- consumer idempotency
  status text NOT NULL DEFAULT 'PENDING'
    CHECK (status IN ('PENDING','DISPATCHED','DONE','FAILED')),
  attempts int NOT NULL DEFAULT 0,
  next_retry_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  dispatched_at timestamptz
);
CREATE UNIQUE INDEX outbox_dedupe ON outbox_events(tenant_id, dedupe_key);
CREATE INDEX outbox_pending ON outbox_events(id) WHERE status = 'PENDING';

CREATE TABLE processed_events (                  -- consumer-side idempotency
  consumer text NOT NULL, dedupe_key text NOT NULL,
  processed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (consumer, dedupe_key)
);

-- ============ MESSAGING ============
CREATE TABLE messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  customer_id uuid REFERENCES customers(id),
  channel text NOT NULL,                         -- whatsapp|sms|email
  direction text NOT NULL DEFAULT 'outbound',
  template text, body text,
  provider_message_id text,
  related_appointment_id uuid REFERENCES appointments(id),
  status text NOT NULL DEFAULT 'QUEUED'
    CHECK (status IN ('QUEUED','SENT','DELIVERED','READ','FAILED','DLQ')),
  idempotency_key text NOT NULL,
  sent_at timestamptz,
  UNIQUE (tenant_id, idempotency_key)
);
CREATE UNIQUE INDEX messages_provider_dedupe ON messages(tenant_id, channel, provider_message_id)
  WHERE provider_message_id IS NOT NULL;

-- ============ BILLING ============
CREATE TABLE subscriptions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  plan text NOT NULL,                            -- trial|starter|growth|scale
  status text NOT NULL DEFAULT 'trialing'
    CHECK (status IN ('trialing','active','past_due','cancelled','expired')),
  provider text NOT NULL DEFAULT 'razorpay',
  provider_customer_id text, provider_subscription_id text,
  included_minutes int NOT NULL DEFAULT 0,
  current_period_start timestamptz, current_period_end timestamptz,
  UNIQUE (provider, provider_subscription_id)
);

CREATE TABLE usage_records (                     -- immutable usage ledger (append-only)
  id bigint GENERATED ALWAYS AS IDENTITY,
  tenant_id uuid NOT NULL,
  kind text NOT NULL,                            -- call_minute|stt_sec|llm_tokens|tts_char|whatsapp_msg|sms_msg
  quantity numeric NOT NULL,
  unit_cost_paise bigint,                        -- provider cost snapshot at write time
  billable_cost_paise bigint,                    -- our price snapshot
  call_id uuid, provider text,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id)
) PARTITION BY RANGE (recorded_at);

CREATE TABLE invoices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL,
  provider_invoice_id text, razorpay_payment_id text,
  period_start timestamptz NOT NULL, period_end timestamptz NOT NULL,
  amount_paise bigint NOT NULL, gst_paise bigint NOT NULL DEFAULT 0,
  status text NOT NULL DEFAULT 'draft'
    CHECK (status IN ('draft','issued','paid','failed','refunded')),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ============ AUDIT & SECURITY ============
CREATE TABLE audit_logs (                        -- who did what, when, from where
  id bigint GENERATED ALWAYS AS IDENTITY,
  tenant_id uuid NOT NULL,
  actor text NOT NULL,                           -- user:{id}|ai_agent|system|webhook:{provider}
  action text NOT NULL,                          -- appointment.create|policy.publish|...
  entity_type text, entity_id uuid,
  before jsonb, after jsonb,                     -- redacted diffs
  ip inet, user_agent text,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, id)
) PARTITION BY RANGE (created_at);

CREATE TABLE security_events (                   -- auth failures, injection attempts, RLS denials…
  id bigint GENERATED ALWAYS AS IDENTITY,
  tenant_id uuid,                                -- nullable: pre-tenant-resolution events
  kind text NOT NULL, severity text NOT NULL,
  detail jsonb NOT NULL DEFAULT '{}',
  source_ip inet,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id)
);
CREATE INDEX security_events_time ON security_events(created_at DESC);
```

**Index strategy summary:** every FK indexed; every tenant table's leading index column
`tenant_id`; partial indexes on `active`/`status` hot subsets; `tstzrange` GiST via the
exclusion constraint. No `SELECT *` anywhere; migrations add indexes `CONCURRENTLY`.
