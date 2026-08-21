# 32. Observability · 33. Reliability · 34. Disaster Recovery

---

## 32. Observability

**Stack:** OpenTelemetry SDK in api/worker → OTLP → Grafana Cloud (Prometheus metrics,
Loki logs, Tempo traces) + Sentry for exception aggregation. Vendor-neutral: swapping
backends = env var change.

### 32.1 Correlation model

Every unit of work carries: `trace_id` (OTel), `tenant_id`, `call_id`,
`conversation_id`, `tool_execution_id`, `appointment_id`, `event_id`, `idempotency_key`.
Propagation: webhook intake creates the root span; IDs flow into DB rows
(`tool_executions`, `outbox_events.payload.trace_id`) so async work **joins the same
trace** — a booking can be followed from "caller said kal" → tool call → DB commit →
WhatsApp delivery in one trace view.

### 32.2 Structured logs (JSON, sampled smartly)

Fields: `ts, level, service, env, tenant_id, trace_id, call_id, actor, event, latency_ms,
result, error_code, provider`. Denylist + regex scrubber before emit (no secrets, no
transcript bodies — `10`). Levels: INFO for business events (booking created), WARN for
rejections/conflicts, ERROR for failures with `error_code` taxonomy.

### 32.3 Metrics catalog (RED + business + cost)

| Metric | Type | Alert threshold (initial) |
|---|---|---|
| `call_answer_rate`, `call_success_rate`, `call_failure_rate` | gauge/ratio | success < 95% over 15 min → page |
| `call_duration_seconds` | histogram | p95 > 8 min → investigate (possible loop/abuse) |
| Turn latency: `speech_to_response_ms` p50/p95/p99 | histogram | p95 > 3000 → page (voice quality is the product) |
| `stt_latency_ms`, `llm_first_token_ms`, `tts_first_byte_ms` | histogram per provider | p95 breach by 50% for 10 min → warn |
| `tool_latency_ms`, `tool_error_rate` (by tool, by code) | hist/ratio | error > 5% or p95 > 1500 ms → page |
| `booking_success_total`, `booking_conflict_total` (ratio) | counters | conflict ratio > 20% sustained → UX/availability review |
| `handoff_rate`, `fallback_rate`, `clarification_rate` | ratios | handoff > 25% → agent quality regression alert |
| `calendar_sync_lag_seconds`, `calendar_conflict_total` | gauge/counter | lag > 15 min → warn |
| `webhook_failures_total{provider,code}` | counter | sig failures > 10/min → security page |
| `queue_depth`, `queue_oldest_age_seconds`, `dlq_total` | gauges | oldest > 120 s (notifications) / 15 min (calendar) → page |
| `provider_failures_total{provider,class}`, breaker state | counter/gauge | breaker open → page + status banner |
| `cost_per_call_paise`, `cost_per_tenant_daily`, `llm_tokens_daily` | derived | tenant margin < 0 for 7 d; tenant tokens > budget → throttle |
| `usage_minutes_tenant`, `invoice_amount`, `payment_failures` | business gauges | dunning pipeline alerts |
| DB: connections, slow queries, replication lag; Redis: memory, evictions | infra | standard RDS/Redis alarms |

### 32.4 Tracing spans per tool call

`webhook` → `verify_signature` → `resolve_tenant` → `authorize_tool` → `validate_schema`
→ `domain_operation` → `db_tx` → `outbox_write`. Each span carries result attributes;
DB spans via SQLAlchemy OTel instrumentation (no query literals with PII in attributes —
parameterized values only).

### 32.5 Dashboards & incident detection

- **Live ops board:** active calls, turn-latency heatmap, provider health, queue depth.
- **Business board:** bookings/hour, conflict ratio, handoff rate, cost/margin.
- **Per-tenant board:** their calls, bookings, failures, usage vs plan.
- **SLOs:** booking correctness 100% (any wrong-slot commit = SEV-1); call answer
  success ≥ 99.5%; turn p95 ≤ 3 s; tool success ≥ 99% excluding logical rejections.
  Error budget drives release freeze decisions.

---

## 33. Reliability

### 33.1 Design targets

| Target | Value | Mechanism |
|---|---|---|
| **RPO** (business data) | ≤ 5 min | RDS WAL PITR; outbox in same DB; S3 versioning |
| **RTO** (service restore) | ≤ 60 min | Multi-AZ auto-failover (DB ~2 min); stateless services redeploy ≤ 15 min; runbook |
| In-flight call tolerance | graceful | calls survive our deploys (state in DB); provider outage mid-call degrades to fallback audio — never corrupts committed state |

### 33.2 Failure-mode engineering

| Pattern | Where | Setting |
|---|---|---|
| Timeout | every outbound call | connect 1 s, total per provider (LLM 4 s hedged, calendar 10 s, WhatsApp 15 s); **global webhook budget 1.5 s** for tool lane |
| Retry budget | per request context | max 1 inline retry (idempotent ops only); everything else to async retry |
| Circuit breaker | per provider per worker | opens at 20 consecutive failures, half-open probe every 30 s |
| Bulkhead | queues separated; per-tenant job semaphores; DB pools split api/worker | one tenant or provider can't starve others |
| Backpressure | dispatcher slows when queue age rises; ALB 503 + Retry-After on overload | fail fast beats cascading slowness |
| Graceful degradation | matrix below | |
| Health | `/health/live` (process up), `/health/ready` (DB+Redis ping, 500 ms timeout) | ALB routes only to ready; k8s-style probes without k8s |

### 33.3 Graceful degradation matrix

| Dependency down | System behavior |
|---|---|
| Redis | Slot holds skipped (DB constraint still guarantees correctness); rate limits fail-closed on auth endpoints, fail-open+alert elsewhere; outbox poller continues (DB-only mode) |
| Calendar provider | Bookings proceed (mode≠ENFORCED) or use 5-min-stale busy cache (ENFORCED, flagged); sync retries in background |
| WhatsApp | Booking commits; confirmation retries → SMS fallback after 2 failures → dashboard "pending" badge |
| LLM (Mode A) | Vapi-level fallback model; Mode B router → fallback provider → safe script + handoff if both down |
| STT/TTS | Provider fallback chain; else apology + callback capture |
| Razorpay | Billing reads stale-but-safe; payments retried by provider; no impact on calls |
| Postgres primary | Multi-AZ failover (~60–120 s write outage): tool lane returns `UNAVAILABLE` → agent says "system is a bit slow, let me note this" → callback task; dashboard read-replica serves reads |
| Whole voice provider | Telephony fallback route (apology + voicemail → callback); **zero bookings lost** because none can be created — availability resumes with provider |

### 33.4 Deployment & migration safety

Rolling deploys with 30 s draining; expand-only migrations during traffic (additive
columns/tables; drops renames only after a full release of non-use); migration runner
acquires `pg_advisory_lock` (single migration at a time); failed migration → automatic
rollback of the deploy (old code still schema-compatible by the expand-only rule).

---

## 34. Disaster Recovery

| Scenario | Plan | Test cadence |
|---|---|---|
| AZ loss | Multi-AZ RDS failover; ECS across 3 AZs; S3/Redis Multi-AZ | quarterly game-day |
| Region loss (`ap-south-1`) | Phase 1 (accept risk, documented): cross-region snapshot copy weekly → cold restore RTO ~24 h. Phase 2 (≥500 clinics): warm standby in `ap-south-2`, async replica, DNS failover runbook | annual restore drill (automated in CI: restore snapshot → run migration check → smoke suite → tear down) |
| Data corruption (bad deploy) | PITR to pre-deploy timestamp; table-level restore from daily logical dump | monthly automated restore test |
| Accidental deletion (tenant data) | Soft-delete patterns on destructive dashboard ops (30-day trash) + PITR | per release checklist |
| Credential compromise | rotation runbooks ≤ 1 h per provider | quarterly drill |
| Provider bankruptcy/lockout | adapter + port design means migration plan executes (`15`); number porting runbook per provider | reviewed quarterly |

Every DR plan names an owner, a runbook link, and its last-tested date in the ops wiki.
