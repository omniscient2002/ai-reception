# 54. Architecture Decision Records · 55. Production Readiness Checklist
# 56. Final Recommended Architecture + THE 20 MOST IMPORTANT ENGINEERING RULES

---

## 54. ADRs (summary form — one file per ADR in `docs/adr/` as they age)

### ADR-001: FastAPI (Python 3.12) as the application framework
- **Decision:** FastAPI + Pydantic v2 + SQLAlchemy 2 async + Alembic.
- **Alternatives:** Node/NestJS (strong, but team AI-ecosystem and data-science
  adjacency favor Python; two languages = double tooling); Django (heavier, async
  weaker); Go (fast, slower iteration for AI-heavy product).
- **Reasoning:** typed schemas double as LLM tool contracts and OpenAPI source; best
  LLM/STT/TTS SDK coverage; async handles webhook fan-in well.
- **Tradeoffs:** Python throughput ceiling → mitigated by stateless horizontal scaling
  and pushing heavy media to providers; GIL irrelevant (I/O-bound).
- **Exit:** module boundaries allow carving a latency-critical service into Go later
  without touching domain.

### ADR-002: PostgreSQL 16 as the only system of record
- **Alternatives:** MongoDB (loses exclusion constraints/RLS/transactions — rejected,
  no workload justifies it); CockroachDB (interesting at multi-region, operational
  cost now unjustified); MySQL (no comparable exclusion constraints + weaker JSON).
- **Reasoning:** `tstzrange` exclusion constraints *are* the anti-double-booking
  guarantee; RLS *is* tenant isolation backstop; JSONB covers flexible payloads.
- **Tradeoffs:** single-writer scaling ceiling → partitioning, replicas, eventual
  tenant-sharding path documented.
- **Exit:** data model is portable SQL; sharding by tenant is the scale exit, not a
  database swap.

### ADR-003: Redis (cache/coordination) + Postgres outbox, arq for jobs
- **Alternatives:** RabbitMQ (more ops), SQS (fine later; adds AWS-coupling but behind
  outbox pattern anyway), Celery (heavier than arq; arq is async-native and small).
- **Reasoning:** outbox removes dual-write; Redis covers holds/limits/queues in one
  small footprint; swap to SQS/Kafka requires zero consumer changes.
- **Tradeoffs:** Redis durability weaker than Kafka → outbox in Postgres is the
  durability layer; Redis loss degrades UX (holds) never correctness (DB constraints).
- **Exit:** dispatcher pattern makes broker replaceable (see `06`).

### ADR-004: Hexagonal architecture (ports & adapters), modular monolith
- **Alternatives:** microservices (rejected: distributed-systems tax on a tiny team,
  network failure modes between our own services, harder transactions); big-ball-of-mud
  monolith (rejected: no enforced boundaries).
- **Reasoning:** vendor replacement and testability are top product requirements;
  import-linter makes boundaries real, not aspirational.
- **Tradeoffs:** mapping boilerplate between ORM and domain; discipline overhead.
- **Exit:** any module can become a service behind its port when scaling demands.

### ADR-005: Provider adapters for every external capability
- **Reasoning:** the business *is* the abstraction layer; contract suites make adapters
  interchangeable; migration playbooks (`15`) rehearse switches.
- **Tradeoffs:** lowest-common-denominator interfaces can hide provider-specific
  superpowers → escape hatch: capability flags on ports, per-tenant provider flags.
- **Exit:** n/a — this *is* the exit strategy for everything else.

### ADR-006: Internal scheduling engine as canonical; external calendars as sync targets
- **Alternatives:** Google-Calendar-as-truth (rejected: API latency in the booking path,
  quota limits, no constraint enforcement, sync races become data corruption, vertical
  lock-in).
- **Reasoning:** booking correctness is a hard product promise; only our DB can enforce
  it transactionally.
- **Tradeoffs:** we must build reconciliation + conflict UX (worth it).
- **Exit:** ENFORCED/ADVISORY/IGNORE modes let tenants choose trust level.

### ADR-007: Event-driven side effects via transactional outbox
- **Reasoning:** booking must never fail because WhatsApp/Google is down; at-least-once
  + idempotent consumers is the only honest delivery semantic.
- **Tradeoffs:** eventual consistency visible to users (confirmation seconds later) →
  product copy sets expectation; dashboard shows pending states.
- **Exit:** broker swaps (`06`).

### ADR-008: Idempotency keys on every mutation + unique indexes
- **Reasoning:** retries exist at every layer (provider webhooks, LLM tool retries,
  client double-clicks); exactly-once is impossible, so we make at-least-once safe.
- **Tradeoffs:** storage of keys; API friction (clients must send keys) → documented,
  SDKs will auto-generate.

### ADR-009: PostgreSQL RLS + scoped sessions for tenant isolation
- **Alternatives:** app-only scoping (single point of failure — rejected); schema-per-
  tenant (migration fan-out pain); DB-per-tenant (ops explosion at 1,000 tenants).
- **Reasoning:** defense-in-depth; a missed `WHERE tenant_id` becomes a denied query,
  not a breach.
- **Tradeoffs:** connection setup must set GUC per tx (UoW handles); some query plans
  need tenant-leading indexes (done by convention).
- **Exit:** dedicated-DSN routing supports future silo tier.

### ADR-010: Vapi initially for voice runtime
- **Alternatives:** LiveKit/Pipecat self-host day 1 (rejected: weeks of media-infra work
  before first customer); Twilio Voice + own loop (more build, worse economics in India).
- **Reasoning:** fastest path to a good voice loop with fallback chains built-in;
  all business logic stays ours so the wrappee-risk is contained.
- **Tradeoffs:** per-minute cost at scale; roadmap has the LiveKit exit scoped and
  shadow-tested (Phase 6).
- **Exit:** `VoiceProvider` port + Mode-B engine design; numbers are ours.

### ADR-011: Managed LLM (Gemini primary, OpenAI fallback) initially
- **Alternatives:** self-host now (GPU ops + Indic quality risk pre-validation);
  single provider (no failover — rejected).
- **Reasoning:** quality/latency/cost balance + zero ops; router gives resilience;
  eval harness keeps providers honest.
- **Tradeoffs:** data leaves our boundary → DPA + zero-retention flags + minimization.
- **Exit:** `VLLMAdapter` when the ledger proves the case.

### ADR-012: AWS `ap-south-1`, ECS Fargate, no Kubernetes initially
- **Alternatives:** EKS (rejected: cluster ops for a solo founder); GCP (equally fine;
  AWS chosen for ecosystem familiarity + Mumbai maturity); bare VPS (rejected: no
  managed failover/backup story).
- **Reasoning:** managed primitives (RDS failover, PITR, Secrets Manager, Fargate
  deploys) are the small-team reliability multiplier; India residency for latency+DPDP.
- **Tradeoffs:** Fargate unit cost > EC2 at scale → move to EC2/EKS when bill says so.
- **Exit:** containers + Terraform port cleanly; no AWS-specific code in app (S3/KMS
  behind ports).

### ADR-013: S3 + KMS for recordings/transcripts, signed URLs
- **Reasoning:** durable, encrypted, cheap, lifecycle-native; per-tenant prefixes +
  bucket policies align with isolation.
- **Tradeoffs:** playback latency fine for dashboard use.

### ADR-014: AWS Secrets Manager for all secrets
- **Reasoning:** rotation primitives, IAM scoping, audit (CloudTrail), no secrets in
  env files in prod.
- **Tradeoffs:** per-call latency → cached in-process with TTL; cost negligible.

### ADR-015: OpenTelemetry → Grafana Cloud
- **Alternatives:** Datadog (excellent, pricier); self-host LGTM (ops burden now).
- **Reasoning:** OTLP neutrality; correlated traces across webhook→outbox→worker is the
  debugging superpower for voice systems.
- **Exit:** swap exporter endpoint.

### ADR-016: Managed IdP (Cognito) behind IdentityProvider port
- **Reasoning:** "never build custom auth" is rule; MFA, rotation, JWKS solved.
- **Tradeoffs:** Cognito UX quirks; port keeps Clerk/Auth0 swap cheap.

---

## 55. Production Readiness Checklist (gate before Phase-3 public launch)

**Correctness:** ☐ 100-call concurrency test green ☐ idempotency storm green
☐ out-of-order/duplicate webhook suite green ☐ migration drill on prod snapshot
☐ restore drill ≤ RTO/RPO ☐ exactly-one-booking proof in CI.

**Security:** ☐ cross-tenant attack suite green ☐ RLS verified per table ☐ webhook
signature negative tests ☐ secrets-scan gate ☐ image-scan gate ☐ dependency-scan gate
☐ pentest criticals/highs closed ☐ break-glass audited ☐ rate limits live ☐ redaction
canary test ☐ CSP/security headers verified.

**Privacy:** ☐ recording disclosure live ☐ retention jobs running with receipts
☐ DSR export/erasure drill ☐ DPA + subprocessor register published ☐ consent fields
enforced.

**Reliability:** ☐ degradation matrix implemented & chaos-tested ☐ breakers verified
☐ health endpoints wired to ALB ☐ deploy-during-load test ☐ DLQ triage UI + replay
☐ reconciliation jobs scheduled.

**Observability:** ☐ all §32 metrics emitting ☐ SLO alerts routed to paging
☐ per-tenant dashboard ☐ cost/margin dashboard ☐ synthetic call monitor green
☐ trace from webhook→WhatsApp verified end-to-end.

**Ops:** ☐ runbooks (outage/rotation/DR/injection/porting) ☐ on-call rotation
☐ status page ☐ incident template ☐ quarterly DR drill scheduled.

**Business:** ☐ Razorpay live mode + webhook idempotency proof ☐ dunning flow tested
☐ invoices + GST correct ☐ plan limits enforced ☐ trial caps enforced.

---

## 56. Final Recommended Architecture (one-screen summary)

```
India PSTN caller
  → Exotel (number owned/mapped by us; fallback audio route)
  → Vapi (Mode A; LiveKit-ready Mode B designed)
      ├─ Deepgram STT (Sarvam for hi/regional tenants)
      ├─ Gemini 2.5 Flash (OpenAI hot fallback; vLLM exit)
      └─ Sarvam Bulbul / ElevenLabs Flash TTS (Cartesia exit)
  → signed webhooks → ALB/WAF → FastAPI api service (Fargate, Multi-AZ)
      → Conversation Engine (our state machine + policy compiler)
      → Tool Router (authn→tenant-resolve→authz→schema→rules→limits→idempotency→tx→audit)
      → Application services → Domain core
      → PostgreSQL 16 (RLS, exclusion constraints, outbox; Multi-AZ + PITR)
      → Redis (holds, limits, arq)
      → outbox dispatcher → workers (arq) → WhatsApp Cloud API / SMS / Google Calendar /
        Razorpay metering / analytics — all idempotent, DLQ'd, circuit-broken
      → S3+KMS recordings/transcripts (redacted), Secrets Manager, OTel→Grafana+Sentry
Dashboard SPA (S3+CloudFront) → same api service → same domain services.
Billing: Razorpay subscriptions; usage ledger double-entry cost/price per row.
```

Build order: Phase 0→3 exactly as `16-mvp-roadmap.md`. Change nothing in the domain
when changing any provider. Measure everything; let the ledger and the eval harness —
not opinions — drive provider decisions.

---

## THE 20 MOST IMPORTANT ENGINEERING RULES

1. **The database is the only source of business truth.** Not the LLM, not Vapi, not
   Google Calendar, not the frontend. Ever.
2. **The LLM never writes state.** It emits typed tool requests; the Tool Router —
   with authentication, tenant resolution, authorization, schema validation, business
   rules, rate limits, idempotency, and a transaction — decides. No exceptions, no
   "temporary" shortcuts.
3. **Never confirm without a commit.** The agent may say "confirmed" only after a
   successful, committed domain transaction returned `status=success`. Fabricated
   success is a sev-1 bug class.
4. **Tenant identity is always server-derived** — from verified JWT claims or the
   `phone_numbers`/integration mapping. A `tenant_id` from request bodies, headers,
   LLM output, or webhook payloads is attack input, not identity.
5. **RLS stays on. Always.** Application scoping is layer one; PostgreSQL Row Level
   Security is the non-negotiable backstop. No app role ever gets `BYPASSRLS`.
6. **Every state-changing operation is idempotent.** Unique constraints and idempotency
   keys are the mechanism; application checks are only UX. Retries — from providers,
   the LLM, or users — must be safe by construction.
7. **Anti-double-booking is enforced by the database.** The `tstzrange` exclusion
   constraint is the guarantee; slot-holds and availability checks are optimizations.
   "Check then insert" without the constraint is a race condition, not a feature.
8. **One transaction for state + outbox.** Business mutation and its domain events
   commit together. Side effects (WhatsApp, calendar, analytics) are always async,
   always idempotent, never inline in the call path.
9. **No provider types past the adapter boundary.** Canonical models only. If a vendor
   SDK is imported outside `adapters/`, CI fails. Provider consoles never hold
   business config — prompts, tools, and policies are compiled from our DB.
10. **Caller speech and model output are untrusted input.** Fenced in prompts, validated
    in tools, filtered on output. Tenant-supplied configuration is untrusted too.
11. **Timeouts, retry budgets, and circuit breakers on every external call.** Unbounded
    retries and unbounded waits are outages waiting to happen. Every dependency has a
    documented degraded-mode behavior.
12. **Never block the realtime lane.** Tool webhooks finish inside their latency budget
    using only local DB/Redis. Anything slow goes through the outbox.
13. **UTC storage, wall-clock rules, server-side date resolution.** The model never
    does date math; "kal" is resolved by the engine in the clinic's IANA timezone.
14. **No secrets in code, prompts, frontend, or logs.** Secrets Manager only, referenced
    by path. Log redaction is tested with canary secrets in CI.
15. **Redact before you log; minimize before you store.** Transcript bodies and
    recordings never touch application logs. Collect the least data that runs the
    reception desk.
16. **Verify every webhook: raw-body signature, timestamp window, dedupe key, strict
    schema.** Then ACK fast and process asynchronously from our own inbox.
17. **Expand-only migrations during traffic.** Backward-compatible schema changes only;
    destructive changes ship a full release later. Bad migrations are the most common
    self-inflicted outage.
18. **Dashboard and agent share one domain service.** No parallel business logic in
    workers, routes, or scripts. If two paths can book, they must converge on the same
    invariants.
19. **Measure cost and quality per call, per tenant, per provider.** Usage ledger with
    dual cost/price snapshots and the eval harness drive provider decisions — not
    marketing pages, not vibes.
20. **Design every component for its own failure and replacement.** Providers will
    outage, deprecate, and price-change. If swapping a provider requires touching
    domain or application code, the architecture has been violated — fix the boundary
    before proceeding.
