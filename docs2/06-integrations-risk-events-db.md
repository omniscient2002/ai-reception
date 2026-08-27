# 6. Integrations, approval/risk, events, database

## §15. Integrations

- **Managed connectors** (Google/MS calendar, Shopify, WooCommerce, Razorpay, Zoho/Freshworks,
  WhatsApp, Gmail/Outlook) implement a common `IntegrationProvider` port, each with OAuth, credential
  storage (encrypted), token refresh, and webhook verification.
- **Custom connector mechanism — safe by construction:** the LLM **never** sees raw URLs or "call
  this HTTP endpoint" freedom. A custom integration is declared as a set of **sandboxed actions**:

```yaml
integration: my_crm
auth: api_key | oauth
actions:
  find_customer: { method: GET, url: "https://api.acme.com/customers", params: {phone: "{phone}"},
                   input_schema: …, output_schema: … }
  create_lead:   { method: POST, url: "https://api.acme.com/leads", body: "{...}" }
```

The connector runtime enforces: **host allowlist** (no arbitrary hosts → kills SSRF), **method
allowlist**, **schema-validated input/output**, **no secrets to the model**, **timeouts + circuit
breakers**, **rate limits**, **audit of every call**, **egress through a proxy**. The AI only sees
`find_customer`/`create_lead` as *named capabilities* with schemas — it has no idea a URL exists.
This is the only safe way to let businesses plug in arbitrary systems.

## §16. Approval + risk engine

**Risk tier** is a property of each action (§8), modifiable by tenant policy. The engine evaluates:
*tier × monetary impact × reversibility × tenant threshold* → one of four dispositions:

| Disposition | When | Example |
|---|---|---|
| **Automatic** | LOW/MEDIUM within tenant threshold | FAQ, book appointment |
| **Conditional** | depends on policy predicate (amount > ₹X, off-hours, first-time customer) | send quote |
| **Human approval** | HIGH, or predicate hit, or irreversible | refund, cancel paid order |
| **Prohibited** | CRITICAL / tenant-blocked | financial transfer, delete data |

Tenants configure thresholds as **data** (no deploy): "auto-approve refunds < ₹500", "require
approval for orders > ₹10,000", "prohibit data deletion entirely". Approvals flow through the HITL
approval queue (§13). This is what turns "AI can act" into "AI can act *within business-approved
boundaries*" — the thing that makes a business actually trust it.

## §17. Event architecture

**One source of truth for events: PostgreSQL transactional outbox.** Everything else is downstream.

| Concern | Where | Why |
|---|---|---|
| Source of truth / ordering | **Postgres** | business state + outbox row commit atomically; ACID; replayable |
| Hot-path pub/sub, holds, rate limits, caching | **Redis** | microsecond latency for slot-holds and live fan-out |
| Worker queue / retry / backoff | **arq (Redis-backed) or Postgres queue** | async jobs after ACK |
| Dead-letter / replay | **outbox status + dead-letter table** | failed jobs marked `FAILED`, replayable by id |
| Webhook ingress | **`webhook_inbox` table** | ACK fast, verify signature, dedupe, replay |

Flow: `application` commits state + `outbox_event` → dispatcher publishes to Redis → workers consume
idempotently (`processed_events` dedupe, `idempotency_key`) → side effects (WhatsApp, calendar,
email). **Idempotency is mandatory at every boundary** (webhook handler, dispatcher, worker,
integration call), because at-least-once delivery is a given. Ordering is preserved *per-aggregate*
(per booking/conversation), not globally — that's all you need, and it's what avoids a
distributed-consensus nightmare.

## §18. Database architecture (multi-tenant)

- **Shared schema + Row-Level Security**, not per-tenant databases and *not* separate schemas. One
  Postgres cluster with `tenant_id` on every tenant table and RLS `tenant_id =
  current_setting('app.tenant_id')`. Simplest ops, smallest team burden, still enforces isolation at
  the DB (the query itself can't leak another tenant's rows).
- **Indexes lead with `tenant_id`** (composite `(tenant_id, …)`), matching the RLS predicate for
  index-only scans.
- **Partition by time** the large, append-only tables (events, usage, messages, audit) so they can be
  pruned/archived; keep hot tables (bookings, resources, entities) unpartitioned.
- **JSONB with discipline:** extensible entity fields are JSONB validated against a schema (not
  free-for-all, not EAV). Promoted columns (`stage`, `status`, `amount`, `due_at`, `assigned_to`)
  stay as real columns for indexing/dashboard speed.
- **Event storage** = outbox + partitioned event table. **Audit** = append-only `action_executions` +
  `audit_log`, never updated, optionally into cold storage. **Recordings metadata** in DB; audio bytes
  in S3. **Knowledge metadata** in DB; embeddings in pgvector (same cluster, no extra service).
  **Workflow state** = a `workflow_instances` table + step history JSONB. **External ID mappings** =
  `(tenant_id, external_system, external_id) → internal_id` table, unique per system (idempotency +
  dedupe + replay all key off this).

### Don't do

Don't blindly use EAV ("everything is JSON"). Don't do per-tenant databases. Don't put embeddings in
a separate vector DB when pgvector on the same cluster is sufficient.
