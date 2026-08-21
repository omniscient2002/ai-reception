# 14. Event-Driven Architecture · 15. Queue/Worker Design

---

## 14. Event-Driven Architecture

### 14.1 Rule: the booking transaction never waits for side effects

`AppointmentBooked` is committed with the appointment row **in the same transaction** as
an `outbox_events` row. Everything downstream — WhatsApp confirmation, calendar sync,
analytics, CRM sync, usage metering — consumes asynchronously. Side-effect failure can
never roll back, delay, or corrupt the booking.

```mermaid
flowchart LR
    subgraph TX["One DB transaction"]
        A[INSERT appointment] --> B[INSERT appointment_events]
        B --> C[INSERT outbox_events<br/>AppointmentBooked@v1]
    end
    C -->|COMMIT| D[Outbox dispatcher<br/>poll / LISTEN-NOTIFY]
    D --> Q[(arq queue in Redis)]
    Q --> W1[whatsapp_worker<br/>idempotent]
    Q --> W2[calendar_sync_worker<br/>idempotent]
    Q --> W3[billing_meter_worker]
    Q --> W4[analytics_rollup_worker]
    W1 -.fail 5x.-> DLQ[(Dead-letter<br/>+ alert)]
    W2 -.conflict.-> REC[reconciliation<br/>dashboard flag]
```

### 14.2 Event envelope (canonical, versioned)

```json
{
  "id": "018f...-uuid",
  "type": "AppointmentBooked",
  "version": 1,
  "tenant_id": "t-uuid",
  "aggregate": {"type": "appointment", "id": "a-uuid"},
  "occurred_at": "2026-08-19T10:00:00Z",
  "dedupe_key": "appointment:a-uuid:booked:1",
  "payload": {
    "appointment_id": "a-uuid", "customer_id": "c-uuid",
    "doctor_id": "d-uuid", "service_id": "s-uuid",
    "start_at": "2026-08-20T04:30:00Z", "confirmation_code": "DM-4F2K",
    "caller_phone_e164": "+91...", "source": "ai_call"
  }
}
```

- **Versioning:** type carries `@v1`; payload changes bump version; consumers register
  handlers per version (old events replayable). Never rename/remove fields — add only.
- **Catalog:** `domain/events/catalog.py` — single file listing every event, its schema
  (Pydantic), its producers and consumers. Reviewed in PR like an API contract.

### 14.3 Outbox pattern (implementation)

- **Write:** same tx as business mutation. `dedupe_key` unique per tenant prevents
  duplicate publishes from retried use-cases.
- **Dispatch:** worker process runs dispatcher loop:
  `SELECT … WHERE status='PENDING' AND (next_retry_at IS NULL OR next_retry_at <= now())
  ORDER BY id LIMIT 200 FOR UPDATE SKIP LOCKED` → mark `DISPATCHED` → enqueue arq jobs →
  mark `DONE` on enqueue-ack. `LISTEN/NOTIFY` on insert for low latency; polling (2 s)
  as safety net (notifications can be lost on crash; the poller is the correctness path).
- **Why not "write to Redis queue directly":** dual-write problem — crash between DB
  commit and queue publish loses events; outbox makes the DB the only commit point.

### 14.4 Idempotent consumers (non-negotiable)

Every consumer first does `INSERT INTO processed_events(consumer, dedupe_key) … ON
CONFLICT DO NOTHING` inside its work transaction; if no row inserted → already handled →
ack and skip. External side effects get their own natural idempotency:
- WhatsApp: `messages.idempotency_key` → check before send; provider message id recorded
  on success (status webhooks update delivery state idempotently via unique index).
- Calendar: create-event guarded by `external_resource_mappings` lookup — if mapping
  exists, update instead of create.
- Billing: `usage_records` dedupe via `(tenant_id, kind, call_id, recorded_at bucket)`.

---

## 15. Queue/Worker Design

### 15.1 Choice (ADR summary)

**Now:** Redis + **arq** (async, tiny, cron + retry built-in) fed by the Postgres outbox.
**Later (throughput/tenancy-isolation needs):** SQS (managed, per-queue tenant classes)
or Kafka (only if we ever need stream replay at high volume). The outbox + canonical
envelope means the broker is swappable without consumer changes.

### 15.2 Queues (separate, so failure classes don't block each other)

| Queue | Jobs | Concurrency | Timeout | Retry policy |
|---|---|---|---|---|
| `q:notifications` | whatsapp/sms/email send | 32 | 30 s | 5×, backoff `min(2^n,300)s + full jitter`, then DLQ |
| `q:calendar` | sync create/update/delete | 16 | 60 s | 8× over 6 h (provider outages are long), then DLQ |
| `q:billing` | usage metering, invoice gen | 8 | 120 s | 10×; financial — alert early, never DLQ silently (pager) |
| `q:maintenance` | reconciliation, retention sweeps, slot-hold GC | 4 | 10 min | 3× |
| `q:webhooks-in` | slow inbound webhook side-effects | 16 | 30 s | 5× |

### 15.3 Retry semantics

- Formula: `delay = min(base * 2^attempt, cap) * uniform(0.5, 1.5)`; base 2 s (notifications),
  60 s (calendar). Jitter prevents thundering-herd against a recovering provider.
- **Retryable:** network errors, 429 (honor `Retry-After`), 5xx, timeouts.
- **Not retryable (→ DLQ immediately):** 4xx validation, auth failure (alert — likely
  revoked credential), schema mismatch (deploy bug).
- **Poison messages:** after final attempt → `dead_letter_jobs` table with payload,
  error, stack hash; alert + dashboard triage UI; one-click replay (re-enters outbox
  dispatcher). Replays are safe because consumers are idempotent.
- **Per-provider circuit breaker:** Redis counter on failures/provider; open 60 s after
  20 consecutive failures → jobs requeue with delay instead of hammering (backpressure),
  dashboard shows provider-degraded banner.

### 15.4 Backpressure & isolation

Queue depth + oldest-job-age metrics with alerts (§11 observability). Per-tenant
concurrency cap (semaphore key per tenant) so one tenant's bulk campaign can't starve
clinic confirmations. Workers autoscale on `queue_depth / target_latency` (§12).

### 15.5 Failure recovery

| Failure | Behavior |
|---|---|
| Worker crash mid-job | arq job lease expires → job re-queued; consumer idempotency makes re-execution safe |
| Redis down | Dispatcher buffers `DISPATCHED` rows; poller retries; outbox keeps growing safely in Postgres (alert at lag > 60 s) |
| Postgres failover | RDS Multi-AZ promotes standby; workers reconnect with backoff; `SKIP LOCKED` prevents double-dispatch during reconnect window |
| Duplicate/out-of-order webhook | Dedupe unique indexes; events carry provider timestamps; consumers upsert status monotonically (`DELIVERED` never overwritten by `SENT`) — ordering enforced by status-rank map |
| Deployment during processing | SIGTERM → stop dequeuing, finish in-flight ≤ 25 s, ack/NACK rest; ECS drains |
| Corrupted event payload | Schema validation on consume; invalid → DLQ with `schema_error` (no crash loop) |
