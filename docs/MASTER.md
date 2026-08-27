# AI Voice Receptionist — Master Architecture & Phase Documentation

> Single source of truth for understanding the whole platform: what was built, in what order,
> every material decision and why, the security model, the trust boundaries, and the exact
> file map. Read this first; drill into `docs/architecture/*`, `docs/spine/*`, `docs2/*`, and
> `docs/CHANGELOG.md` for deeper rationale.
>
> Status: **Phases 1–8 complete and red-team passed.** Full suite **642 tests**, `ruff` clean,
> `mypy --strict` clean, mutation **60/60 detected** (0 survivors / 0 skips).

---

## 1. What this system is

An India-first, multi-tenant **AI voice receptionist** (dental clinics first). A caller phones
the clinic; an AI answers, understands intent, uses verified business knowledge and tools, and
produces *controlled* outcomes (answer a question, book an appointment, escalate to a human).

The core architectural doctrine, stated once and never violated:

> **The AI is never authoritative.** The model interprets, reasons, requests, and recommends.
> It never *independently establishes* success, authorization, identity, payment, delivery, or
> external state. Only validated server-side actions and authoritative external results may
> establish those facts.

Everything else follows from that one sentence.

---

## 2. Repository layout (three packages)

```
src/
  spine/          # THE WRITE PATH — deterministic booking + effect/outbox + webhook spine (frozen)
  frontoffice/    # THE MOUTH & EARS — conversation, intent, knowledge, tools, actions, config, quality
  receptionist/   # THE PROTOTYPE — the V2 live-voice harness (Exotel AgentStream, STT/LLM/TTS, tools)
```

- **`spine`** is a self-contained, AI-independent package that makes it *structurally
  impossible* to double-book, commit a stale decision, fabricate a confirmation, or cross a
  tenant boundary. Correctness comes from structure (one mutation door, pure decisions, DB
  constraints), not discipline.
- **`frontoffice`** is the receptionist engine: it interprets the caller, classifies intent,
  retrieves tenant knowledge, and turns *validated requests* into business actions — but every
  consequential write flows through the spine. It performs **no** authoritative side effects
  itself.
- **`receptionist`** is the reference voice harness (the prototype that predates the spine). It
  has its own STT/LLM/TTS/telephony/messaging adapters and tools. It is production-hardened but
  *separate* from the spine; the eventual strangler-fig step is to route its voice path through
  `frontoffice` → `spine`.

---

## 3. The complete data flow (end to end)

```
                    ┌──────────────────────────  frontoffice (mouth & ears)  ─────────────────────────┐
 Caller ──► Session ──► Caller identity ──► Knowledge ──► Intent classifier ──► ToolRequest            │
   (voice)   (RLS)      (verified ids only)   (tenant-scoped)  (confidence-gated)      │               │
                                                                                       ▼               │
                                                              ToolExecutor / ActionEngine               │
                                                              validate → authorize → policy            │
                                                              → idempotency key → handler              │
                                                                                       │               │
                    ┌──────────────────────────────  spine (the hand, frozen)  ────────────────────────┼──┐
                    │    Effect/Outbox → IntegrationConfig → EffectIntent → EffectState → adapter      │  │
                    │    (booking: Decision → Execution → Domain → Postgres → Outbox → Audit)          │  │
                    │                                  │                                               │  │
                    │                    External Provider (calendar / WhatsApp / SES / Razorpay)      │  │
                    │                                  │                                               │  │
                    │    Webhook: verify → inbox → dedupe → claim → normalize → correlate              │  │
                    │    → ownership → monotonic settle_external → mark processed                      │  │
                    └───────────────────────────────────────────────────────────────────────────────────┴──┘
                                                                                       │
                                       Authoritative ToolResult / DeliveryStatus       │
                                                                                       ▼
                                        Conversation state (fenced) → guarded reply → Caller
```

Key facts to internalize about this diagram:

1. **Only the spine mutates authoritative state.** The AI proposes (`Proposal`/`ToolRequest`);
   deterministic systems decide; the spine executes; the database re-encodes the rules as
   constraints.
2. **Every external effect** (calendar write, message, payment order) goes through the
   Effect/Outbox spine and is reconciled against *authoritative provider state* before success
   is reported.
3. **Success is only ever spoken from an authoritative result** — the "zero-fabrication gate".

---

## 4. Dependency direction & layering (lint-enforced)

```
application ──► domain      (domain imports NOTHING internal)
runtime/decision ──► capabilities, domain     (pure — no I/O)
runtime/execution ──► domain, ports           (the ONLY writer)
infra ──► ports, domain                        (SQLAlchemy/asyncpg live here)
adapters ──► ports only + vendor HTTP          (vendor SDKs import only inside adapters)
composition.py ──► wires adapters → services   (nothing else knows the wiring)
```

- **`domain`** is pure value objects + rules (Booking state machine, Effect types, Delivery
  state machine, etc.). Unit-testable with zero DB/network.
- **`ports`** are `Protocol` interfaces only. Providers are swappable behind them.
- **`infra`** is persistence + RLS + deterministic implementations (dispatcher, reconciler,
  classifiers, executors, repositories).
- **`application`** is orchestration (BookingService, ConversationService, ActionEngine…).
- The same discipline is mirrored in `frontoffice`: `domain` imports nothing internal;
  `application → domain, ports`; `infra → ports, domain`; tools/actions are adapters.

---

## 5. Cross-cutting invariants (non-negotiable)

These are the "20 rules" that every phase respects. A mutation test exists for nearly every one.

1. AI/proposal input can never directly mutate state.
2. Only the Execution Engine (spine) writes authoritative state.
3. Postgres is the only authority (RLS + exclusion + unique + version constraints); Redis never is.
4. No double-booking (DB-enforced, not app-enforced).
5. No stale decision can commit (snapshot expiry + version check + DB re-check).
6. Duplicate delivery → exactly one effect (at-least-once + idempotent + fencing).
7. No fabricated "confirmed"/"delivered"/"paid" — `ACCEPTED ≠ SUCCEEDED`, `SENT ≠ DELIVERED`,
   `ORDER CREATED ≠ PAYMENT SUCCESS`.
8. UNKNOWN is never blindly retried; reconciliation is the only resolver; lease expiry ≠
   "effect didn't happen".
9. State + outbox + audit commit atomically.
10. One execution owner at a time (DB-backed lease + fencing token).
11. Cross-tenant access is impossible (RLS, independent of app filtering).
12. Idempotency-key reuse with a *different* payload is rejected.
13. Credentials never in domain objects / results / errors / logs.
14. Tenant/account identity is always server-derived (JWT claims / phone-number mapping / webhook
    signature) — never from caller/payload input.
15. Vendor SDKs import only inside `adapters/`.
16. Caller speech, model output, tenant config, and provider payloads are untrusted input.
17. Every external call: timeout + retry budget + circuit breaker + degraded mode.
18. Provider/account is resolved from the authenticated integration — never from a webhook body.
19. Realtime tool webhooks never call external providers inline.
20. The model may request; it may never authorize, confirm, or establish facts.

---

## 6. Phase-by-phase history

### Phase 0 — Prototype (`receptionist`)
The pre-spine live-voice prototype: FastAPI + Exotel AgentStream WebSocket, STT (Deepgram/
Sarvam) → LLM (aihubmix/Gemini) → tools → TTS (Sarvam/ElevenLabs), Postgres RLS, Redis, outbox.
It works (books appointments end-to-end) and was later hardened (below), but its conversation
engine is *AI-driven* — which is exactly what the spine exists to replace.

### Phase 1 — Foundation (`spine` core)
**Why:** the prototype let the LLM drive state transitions. The spine makes correctness
structural.

- **Booking spine** — `Proposal → Decision (pure) → Execution (authoritative) → Domain →
  Postgres → Outbox → Audit → guarded reply`. `Booking` is an immutable value object; the only
  path to `CONFIRMED` is `confirm(code)` (seeding "never confirmed without a code"). The DB
  re-encodes the no-double-booking rule (`EXCLUDE (resource_id =, window &&)` on `HELD`/
  `CONFIRMED`) and `(tenant_id, idempotency_key)` uniqueness. Idempotency wins over exclusion
  and version checks (a replay returns the existing effect).
- **Tenant model / RBAC / isolation** — server-derived `AuthenticatedIdentity` (identity only)
  → `ActorContext` (permissions + trust) via `AuthorizationService`; Postgres RLS (FORCE) with a
  dedicated app role; append-only audit via a DB trigger; `SnapshotProvider` captures
  authoritative availability server-side.
- **AI scaffolding** — deterministic 5-path `router` (State/Fact → Deterministic → Fast model →
  Strong model → Human), `ConversationAgent` (LLM → `Proposal`), `normalize` (JSON → typed args).
- **Key decisions:** pure-domain-first (rules testable without DB/AI); DB as an independent
  correctness layer; one mutation door (repository); server-derived identity + snapshot (a
  caller can't forge permissions/trust/availability).

### Phase 2 — Effect / provider spine
**Why:** internal state must be *correct*, but every *external* effect (calendar write, message,
payment order) is unreliable and must be exactly-once-in-effect.

- **Effect machinery** — `Dispatcher` (materialize event → effects, claim+fence, handle,
  classify retryable/non-retryable/ambiguous, settle), `Reconciler` (bounded reconcile →
  escalate), `Reaper` (lease expiry → reconcile, **never** blind retry). `EffectState` is the
  mutable projection; `EffectAttempt` is append-only history. `OutboxEvent → IntegrationConfig →
  EffectIntent → EffectState → adapter`.
- **Provider adapters** — each behind `SideEffectHandler`/`EffectObserver`, declared by an
  operation-scoped `ProviderCapabilities`:

  | Provider | Effect | Idempotency | Reconciliation | async acceptance |
  |---|---|---|---|---|
  | Google Calendar | `calendar.sync` | PARTIAL (client event id) | STRONG (fetch by id, effectKey+resourceId match) | no |
  | WhatsApp | `whatsapp.send` | NONE | NONE (push-only) | yes |
  | SES | `email.send` | NONE | PARTIAL (`GetMessageInsights`) | yes |
  | Razorpay | `payment.request` | PARTIAL (`receipt`) | STRONG (fetch by id **or** receipt) | yes |

- **Circuit breaker** — scoped `provider:tenant:account:operation`, in-memory. OPEN → fail fast
  as "not sent" (retryable), never UNKNOWN.
- **Credential boundary** — `CredentialResolver.resolve(ProviderAccountRef)`; credentials never
  in payloads/results/errors/logs.
- **Integration-config materialization** — `spine_integration_configs` (RLS, unique
  `(tenant_id, provider)`) is the *server-derived* authority for the account an effect binds
  to. `EffectIntent.derive` no longer reads an `account_id` from the payload. Missing/revoked/
  cross-tenant config → terminal `FAILED`, never dispatched.
- **Audit fixes found & fixed here:** Razorpay receipt collision (identical amounts collided —
  now keyed on `effect_id`); 429 rate-limit misclassified as terminal (now retryable).

### Phase 3 — Webhook resolution (async external events)
`ACCEPTED → PENDING_EXTERNAL → terminal` via a verified push path.

- **Durable inbox** — `spine_webhook_inbox`, unique `(provider, account_id, event_id)` (provider
  event ids are *not* assumed globally unique). Flow: `verify → persist → dedupe → claim →
  normalize → correlate → ownership-check → monotonic settle_external → mark processed`.
- **Verification** — raw-body HMAC (`X-Hub-Signature-256` for WhatsApp, `X-Razorpay-Signature`
  for Razorpay). Account resolved from the *authenticated* integration whose secret verifies —
  never from the body.
- **`settle_external`** — monotonic: fires only while `PENDING_EXTERNAL`, so
  `FAILED→SUCCESS` / `SUCCESS→FAILED` / `DRIFT→SUCCESS` are impossible.
- **Provider semantics** — WhatsApp `delivered/read→SUCCESS`, `failed→FAILED`; Razorpay
  `payment.captured→SUCCESS` *only after* amount+currency+order+effectKey re-verify,
  `payment.failed→FAILED`, refunds read-only. SES keeps the pull path (no SNS).
- **Audit fixes found & fixed here:** Razorpay currency case-mismatch (false DRIFT), Razorpay
  malformed `event` field (DB crash), WhatsApp non-string `status` (unhashable crash), WhatsApp
  missing `phone_number_id` (ambiguous account resolution).

### Phase 4 — AI receptionist engine (`frontoffice`)
The conversation engine. The model is treated as untrusted throughout.

- **Conversation session** — durable, RLS-scoped; append-only observability events.
- **State machine** — explicit states
  (`INITIALIZING→GREETING→IDENTIFYING→UNDERSTANDING_INTENT→COLLECTING_INFORMATION→
  EXECUTING_ACTION→CONFIRMING_RESULT→{TRANSFERRING,ESCALATING}→{COMPLETED,FAILED}`) with a closed
  transition table; illegal transitions rejected.
- **Intent engine** — deterministic keyword classifier with confidence gating (strong
  action-verbs outweigh generic ones; low/zero confidence never executes a consequential action).
- **Business knowledge** — tenant-scoped; **missing knowledge escalates, never invented.**
- **Strict tool boundary** — `ToolSpec`/`ToolRequest`/`ToolResult` + executor
  (validate → authorize → scope → timeout → classify). Unclassified handler exceptions → `UNKNOWN`.
- **Caller identity** — resolves only from *verified* identifiers (phone); weak identifiers
  (name/email) → `AMBIGUOUS`; shared phone → `MULTIPLE`; never silently selects a customer.
- **Escalation** — persisted reason (low confidence, repeated misunderstanding, sensitive,
  caller request, policy, tool failure).
- **Memory** — scoped facts with provenance (user-provided / verified-business / tool-result /
  model-assumption); model assumptions are never treated as verified.
- **Hallucination gate** — replies are built only from authoritative results; a confirmation
  code is spoken only if the result produced one.
- **Audit fixes found & fixed here:** cross-tenant session access, uncontained illegal
  transition, two-turn booking continuation.

### Phase 5 — Business action engine + turn fencing
- **Action contracts** — `ActionStatus` (REQUESTED/PENDING/SUCCEEDED/FAILED/UNKNOWN/ESCALATED,
  never collapsed), `ActionRequest`/`ActionResult`/`ActionSpec`,
  `derive_action_idempotency_key` (deterministic, tenant+action+args-scoped).
- **ActionEngine** — schema → authorization → business-policy → idempotency key → authoritative
  handler. Unknown/unauthorized/invalid → `FAILED`; policy violation → `ESCALATED`; unclassified
  handler exception → `UNKNOWN`. The model saying "I am authorized" has zero effect.
- **Action catalog** — calendar (availability/book/reschedule/cancel/lookup), customer
  (lookup/create/update), lead (create/update/callback), messaging (`message.send`), payment
  (`payment.request`/`status`) + policy validators (`appointment_bookable` business hours,
  `quiet_hours`).
- **Turn fencing** — `ConversationSession.version` bumps on every transition;
  `save_optimistic` does a compare-and-set (`WHERE version = :expected`). A concurrent turn is
  rejected, never silently overwriting newer memory/state. This addresses the Phase 4 red-team
  limitation and is separate from the spine's effect idempotency.
- **Audit fixes found & fixed here:** malformed handler result → `UNKNOWN`; inverted/out-of-hours
  window validation.

### Phase 6 — Communications / delivery layer
- **`DeliveryStatus`** — REQUESTED/ACCEPTED/SENT/DELIVERED/READ/FAILED/UNKNOWN.
- **Monotonic `DeliveryState`** — **accepted ≠ sent ≠ delivered** unless a provider guarantees
  equivalence; regressions rejected (`DELIVERED→SENT`, `DELIVERED→FAILED`, `READ→*`); `UNKNOWN`
  resolves only via reconciliation; `confirmed` is true *only* for DELIVERED/READ.
- **Provider normalization** — WhatsApp/SES/SMS status → canonical `DeliveryStatus` (provider
  semantics never leak into the domain).

### Phase 7 — Business configuration
- **`BusinessConfiguration`** — profile, services, hours, greeting, allowed actions, escalation
  notes — with `validate()` (invalid hours/services/actions rejected).
- **`ConfigurationService`** — draft → validate → publish, with optimistic-concurrency versioning.
  An invalid config is never saved or published; a stale/concurrent edit is rejected by CAS;
  only a `PUBLISHED` config is active. Knowledge stays **DATA** (never executable instructions).
- **RLS** on `fo_business_configs`.

### Phase 8 — Quality studio
- **`Scenario`/`Trace`/`ScenarioResult`**; **`ConversationSimulator`** runs a scripted
  conversation against a tenant and captures the **observable authoritative trace** (tool
  results, escalation, events) — never the model's self-report.
- **Assertions** — no fabricated success, escalation presence/absence, tool-called, no
  cross-tenant activity.
- **`RegressionRunner`** — runs a suite and gates deployment: a critical-security failure
  (fabricated success / cross-tenant) blocks approval.
- **Audit fix found & fixed here:** the simulator didn't capture events, so the cross-tenant
  assertion couldn't observe a live regression — added `ConversationRepository.list_events`.

---

## 7. Database / schema inventory

**`spine`** (Postgres, RLS `spine_app_user`, `create_all` in test conftest):

| Table | Purpose | Key constraint |
|---|---|---|
| `spine_bookings` | booking aggregate | exclusion `(resource_id =, window &&)`, unique `(tenant_id, idempotency_key)` |
| `spine_outbox_events` | transactional outbox | — |
| `spine_action_executions` | append-only audit (DB trigger) | — |
| `spine_execution_claims` | execution leases | `decision_key` PK |
| `spine_aggregate_versions` | optimistic-concurrency counters | `aggregate_key` PK |
| `spine_effect_state` | mutable effect projection | `effect_key` PK |
| `spine_effect_attempts` | append-only effect history | — |
| `spine_integration_configs` | tenant-owned account binding | unique `(tenant_id, provider)` |
| `spine_webhook_inbox` | durable webhook inbox | unique `(provider, account_id, event_id)` |

**`frontoffice`** (Postgres, RLS `fo_app_user`):

| Table | Purpose |
|---|---|
| `fo_conversations` | conversation session (state, memory JSONB, `version` CAS) |
| `fo_conversation_events` | append-only observability |
| `fo_knowledge` | tenant-scoped knowledge (unique `(tenant,kind,key)`) |
| `fo_callers` | known callers (phone not unique → MULTIPLE possible) |
| `fo_business_configs` | config (version, status DRAFT/PUBLISHED, payload JSONB) |

---

## 8. Trust boundaries (where untrusted input is stopped)

1. **Ingress / authentication** — API/JWT, phone-number mapping, and webhook signatures. Identity
   is server-derived.
2. **Tenant/account resolution** — `IntegrationConfig` (spine) / session tenant check
   (frontoffice), never from payloads.
3. **Model output** — `Proposal`/`ToolRequest` are *requests*, validated against typed schemas
   and authorization before any action.
4. **Provider payloads** — normalized at the adapter edge; only canonical types cross ports.
5. **Knowledge / customer data** — treated as DATA; never parsed as instructions.
6. **Conversation state** — legal-transition table + version CAS; stale writes rejected.
7. **Effect state** — claim/settle fencing; UNKNOWN → reconcile, never blind retry.

Everything fails closed: a missing/ambiguous/forged signal produces `REJECTED / AMBIGUOUS /
UNKNOWN / ESCALATE`, never `SUCCESS`.

---

## 9. Status models (do not collapse)

- **Effect:** `ACCEPTED / SUCCEEDED / FAILED / UNKNOWN` → state
  `PENDING / DISPATCHED / DONE / FAILED / REQUIRES_RECONCILIATION / ESCALATED / PENDING_EXTERNAL`.
- **Action:** `REQUESTED / PENDING / SUCCEEDED / FAILED / UNKNOWN / ESCALATED`.
- **Delivery:** `REQUESTED / ACCEPTED / SENT / DELIVERED / READ / FAILED / UNKNOWN`.
- **Conversation:** the 11-state machine above.
- **Reconciliation verdict:** `MATCH / FAILED / MISSING / DRIFT / UNKNOWN`.
- **Error classification (effects):** `Retryable` (definitely not sent) / `NonRetryable`
  (definitively failed) / `Ambiguous` (may have happened → UNKNOWN).

The invariants `ACCEPTED ≠ SUCCEEDED`, `SENT ≠ DELIVERED`, and `ORDER CREATED ≠ PAYMENT SUCCESS`
are enforced structurally and mutation-tested.

---

## 10. Testing & mutation strategy

- **Layers:** unit (pure domain, no I/O) · spine DB (testcontainers Postgres + RLS role) ·
  frontoffice DB (same) · integration (receptionist) · API · security · concurrency ·
  adversarial · mutation.
- **Mutation harness** (`/tmp/opencode/mutation_test.py`, not in-repo): for each invariant,
  apply a hostile edit, run the test that should catch it, restore. **60/60 detected, 0
  survivors, 0 skips.** Mutations span tenant checks, RLS, authorization, idempotency, fencing,
  webhook verification, correlation, monotonic settle, monetary facts, fabricated-success,
  delivery regression, config validation/publish, and evaluator assertions.
- **Concurrency** proven by 100/1000-way single-winner booking, 20-way dispatch fencing, 10/20-way
  webhook dedupe, and CAS turn fencing.
- **Crash/recovery** proven by lease-expiry reapers (spine + webhook inbox), idempotent
  settlement, and append-only audit.

---

## 11. Known limitations & deferred work (accepted)

1. **End-to-end composition is the remaining integration step.** Each layer is independently
   fail-closed and fully tested; the *wiring* of `frontoffice` tool/action handlers to concrete
   `spine` adapters (`BookingService`, effect dispatcher, messaging providers) is the deferred
   "strangler-fig" completion. Until then, handlers are injected demonstration adapters.
2. **Resource bounds** (webhook payload size, per-session turn cap, retry caps) are endpoint/
   ops-level concerns, not enforced inside the libraries.
3. **SES push (SNS)** not implemented — SES uses the pull `GetMessageInsights` path.
4. **Razorpay refunds** are read-only (no refund mutation/webhook); subscription/billing ledger
   events are out of the spine's scope.
5. **Circuit breaker** is in-memory (per-process), linear backoff.
6. **Multi-location config** deferred (one config per tenant); quiet-hours uses a simplified
   local clock (no per-tenant timezone resolution).
7. **Deterministic keyword intent classifier** — a model can later override with *higher*
   structured confidence, never free-form authority.
8. Turn fencing **rejects** (does not auto-retry) a racing turn; the caller re-speaks.

---

## 12. File map (where to look)

**Spine — write path:**
- `domain/{booking,effects,errors,events,idempotency,time,webhooks,aggregate,audit,execution}.py`
- `runtime/decision/{engine,decision,snapshot,context,authorization,preconditions,proposal}.py`
- `runtime/execution/{engine,claim}.py`
- `application/booking.py` — `BookingService` (identity → idempotency → snapshot → decide →
  execute → guarded reply; `authoritative_confirmation` is the zero-fabrication gate)
- `infra/{dispatcher,reconcile,effects_repo,integrations,webhook_repo,webhook_processor,claims,
  repositories,snapshot,rls,models,http,db}.py`
- `adapters/effects/{google_calendar,whatsapp,ses,razorpay,router}.py`
- `intelligence/{router,agent,normalize}.py`
- `ports/{effects,credentials,integrations,webhooks,llm,repositories,snapshot}.py`

**Frontoffice — mouth & ears:**
- `domain/{session,intent,caller,memory,knowledge,tool,action,delivery,config,quality,escalation,
  turn,errors}.py`
- `application/{conversation,configuration,providers,quality}.py`
- `infra/{models,repositories,rls,intent_classifier,tool_executor,action_engine,config_repo}.py`
- `actions/__init__.py` (action catalog + policies) · `tools/__init__.py` (tool catalog)
- `ports/__init__.py`

**Tests:**
- `tests/spine/` (DB) · `tests/frontoffice/` (DB) · `tests/unit/test_frontoffice_*.py`,
  `tests/unit/test_{calendar,whatsapp,ses,razorpay}_*.py`, `tests/unit/test_effects.py`,
  `tests/unit/test_booking*`, `tests/unit/test_decision*`, `tests/unit/test_execution*`,
  `tests/security/`, `tests/concurrency/`, `tests/db/`, `tests/integration/`, `tests/api/`.

**Docs:**
- This file → `docs/ARCHITECTURE.md`/`docs/README.md` · `docs/CHANGELOG.md` (dated record) ·
  `docs/spine/{README,HANDOFF}.md` (build log + continuation handoff) ·
  `docs/architecture/*` (18 design docs) · `docs/architecture/decisions/ADR-*` (ADRs) ·
  `docs2/*` (the v3 design this implementation realizes).

---

## 13. Final status

**Phases 1–8 — COMPLETE AND FULL RED TEAM PASSED.**

- Full suite: **642 passed** · `ruff` clean · `mypy --strict` clean (92 files).
- Mutation: **60/60 detected** (0 survivors / 0 skips).
- No cross-tenant path, no unauthorized-action path, no fabricated-success path, no duplicate
  consequential effect, no invalid-config-activation path, no evaluation blind spot.
