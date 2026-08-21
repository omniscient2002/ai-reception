# 52. MVP Scope · 53. Phased Roadmap

---

## 52. MVP Scope (dental clinics, India)

**In scope (exactly these 14):**

1. Answer inbound phone calls on the clinic's number (24×7)
2. English / Hindi / Hinglish conversation
3. Business FAQ (tenant-maintained, from our DB)
4. Business hours answers
5. Service info + prices (from our DB)
6. Availability checking (our scheduler)
7. Appointment booking (with anti-double-booking guarantees)
8. Cancellation (policy-window enforced)
9. Rescheduling
10. Human handoff (transfer + callback fallback)
11. WhatsApp confirmation (+ SMS fallback)
12. Dashboard: appointments, calls, customers, services/doctors/hours, basic agent config
13. Basic usage/billing (Razorpay subscription + minutes ledger)
14. Audit trail (calls, tool executions, appointment events, config changes)

**Deferred (explicitly NOT in MVP — and why):**

| Deferred | Why |
|---|---|
| Outbound campaigns/reminder calls | Regulatory surface + product focus; inbound first |
| Payments collection on call | Razorpay link flows need more security review; v2 |
| Medical-triage anything | Out of administrative scope by policy (see `10`) |
| Regional languages beyond hi/en | STT/TTS quality gates unmet; eval dataset first |
| Multi-location chains | Schema supports; UX and sync complexity deferred to Phase 3+ |
| Google Calendar sync | Actually Phase 2.5 — right after MVP pilots demand it |
| Microsoft Calendar, EMR integrations | No pilot demand yet |
| Group/family bookings, waitlists, equipment resources | Scheduling core designed for it; UI/policy later |
| Mode-B (LiveKit self-host) | Economics don't justify before ~scale phase |
| Public booking widget/page | Focus; but availability API is designed to allow it |
| Advanced analytics/CRM exports | Basic dashboards suffice for pilots |

---

## 53. Phased Roadmap

### PHASE 0 — Architecture decisions (1–2 wks)
- **Objectives:** ratify this spec; prove riskiest integrations.
- **Tasks:** stack & ADRs signed; repo scaffold with import-linter enforcing module
  rules; **spikes:** (a) Vapi webhook tool-calling round-trip latency from Mumbai,
  (b) Gemini Flash tool-calling with Hinglish prompts, (c) Postgres exclusion-constraint
  behavior under concurrent inserts, (d) Exotel number + SIP to Vapi.
- **Tests:** spike benchmarks recorded in ADR notes.
- **Acceptance:** latency spike ≤ budget; double-booking spike proves exactly-one;
  go/no-go per component with fallback chosen.
- **Risks:** Vapi tool-webhook latency too high → pre-build Mode-B thin slice.
- **NOT:** any production code, any UI.

### PHASE 1 — Single-tenant prototype (3–4 wks)
- **Objectives:** one clinic's calls answered end-to-end; happy-path booking.
- **Components:** domain (scheduling/appointments/customers), BookingService,
  conversation engine + state machine, Vapi adapter, Gemini adapter, tool router
  (book/check/hours/price/transfer), WhatsApp adapter, minimal Postgres schema,
  policy v1 hardcoded-per-tenant.
- **Dependencies:** Phase 0 spikes green; clinic pilot LOI; Vapi/Exotel/Deepgram/Meta
  accounts.
- **Tests:** unit (slot math, state machine), integration (book→outbox→WA),
  100-call concurrency test, 100-turn eval set.
- **Acceptance:** scripted call books a real appointment, WhatsApp arrives, concurrent
  test passes, hallucination gate on eval set.
- **Risks:** Hinglish ASR quality → keyterm tuning; scope creep into dashboard.
- **NOT:** multi-tenancy, RLS, billing, calendar sync, dashboards beyond a read-only
  appointment list.

### PHASE 2 — Production single-tenant (4–6 wks)
- **Objectives:** run the pilot clinic reliably, safely, observably.
- **Components:** outbox + workers, idempotency everywhere, full webhook security,
  audit logs, redaction pipeline, recordings + disclosure, handoff polish, degradation
  matrix implemented, Grafana dashboards + alerts, CI/CD to staging/prod, backups/PITR,
  runbooks, synthetic call monitor.
- **Tests:** security suite v1, chaos suite v1, restore drill, load 2× expected,
  eval set → 300 turns incl. injection.
- **Acceptance:** 2 weeks pilot with SLOs met (answer ≥ 99.5%, booking correctness
  100%, p95 turn ≤ 3 s); zero sev-1; DR drill passed.
- **Risks:** WhatsApp template approval delays (start early); recording consent wording
  (legal review booked in Phase 1).
- **NOT:** second tenant yet, billing automation, RLS (single tenant — but schema
  carries `tenant_id` everywhere from day 1).

### PHASE 3 — Multi-tenant SaaS (4–6 wks)
- **Objectives:** onboard clinics 2–10 self-serve-ish.
- **Components:** tenants/memberships/RBAC, RLS + DB roles, dashboard (appointments,
  calls, customers, services, hours, agent config), tenant onboarding flow (number
  provisioning runbook → automation), policy editor + versioning + publish,
  Razorpay subscriptions + usage ledger + limits, per-tenant rate limits/quotas.
- **Tests:** full cross-tenant attack suite gating CI, RLS tests, billing webhook
  idempotency, plan-limit enforcement.
- **Acceptance:** 5 clinics live concurrently; tenant isolation suite green; a tenant
  can change FAQ/hours and hear it live in ≤ 2 min; trial→paid conversion flow works
  with dunning.
- **Risks:** onboarding friction with Indian number provisioning (KYC) → white-glove
  initially; policy-editor foot-guns → publish preview + required test-call.
- **NOT:** self-serve number porting, multi-location UI, calendar sync beyond beta.

### PHASE 4 — Security hardening (3–4 wks, overlapping)
- **Objectives:** pass an external pentest; enterprise-ready posture.
- **Components:** WAF tuning, field-level encryption, break-glass support access,
  security_events analytics, secret-rotation automation, ASVS L2 self-assessment,
  DPA/subprocessor register, DSR workflows.
- **Tests:** external pentest + fixes, ASVS checklist, injection red-team on agent
  (dataset → 1,000 adversarial turns).
- **Acceptance:** pentest report with no open criticals/highs; DSR drill < SLA.
- **NOT:** certifications (SOC2/ISO — schedule when revenue justifies, typically
  after product-market fit; design keeps them attainable).

### PHASE 5 — Scalability (continuous from ~50 clinics)
- **Objectives:** 100→1,000 clinics without re-architecture.
- **Components:** autoscaling policies, read replica + analytics offload, table
  partitioning, SQS evaluation, performance budgets in CI, per-tenant noisy-neighbor
  controls.
- **Tests:** quarterly load at 10× current peak; chaos game-days.
- **Acceptance:** load test at target scale passes SLOs; cost/tenant within margin.

### PHASE 6 — Provider portability (triggered by economics or risk)
- **Objectives:** execute `15` migrations as justified: LiveKit shadow → canary;
  second LLM hot-live; Sarvam for regional languages; Plivo warm standby.
- **Acceptance:** contract suites green for ≥2 adapters per critical port; one full
  voice-stack failover drill with zero booking impact.

### PHASE 7 — Advanced agent platform
- **Objectives:** multi-vertical templates, outbound reminders, payments-on-call,
  waitlist auto-fill, CRM/EMR integrations, public booking page, agent analytics
  product.
- **Gates:** regional-language eval thresholds met per language before enabling;
  payments-on-call passes security review.
- **NOT (ever, without new ADR):** LLM-authoritative state, per-tenant custom code
  paths, vendor-console-managed prompts.
