# 11 — Final diagram, repository, self-critique

## §47. Final architecture diagram

```text
                              CHANNELS
   Phone (Exotel) · WhatsApp · SMS · Email · Web chat · Web voice
                            │  (normalized)
                            ▼
              REALTIME / MESSAGE GATEWAY (VoiceTransport port)
                            │
                            ▼
              INTERACTION ──▶ SITUATION (derived view; never a source of truth)
                            │
                            ▼
                    CONTEXT ENGINE (budgeted: facts · knowledge · memory · capabilities · policy · provenance)
                            │
                            ▼
              CONVERSATION / AI RUNTIME ──▶ ROUTER (State/Fact · Deterministic · Fast · Strong · Human)
                            │                        │
                            │                        ▼
                            │              CLARIFICATION ENGINE (intent ≠ action)
                            │                        │
                            │                    PROPOSAL (tool_call + reason + confidence)
                            │                        │
                            ▼                        ▼
         ┌──────────────────────────────────────────────────────────────────┐
         │  BUSINESS RUNTIME                                                │
         │   DECISION ENGINE (pure)            EXECUTION ENGINE (authoritative) │
         │   CapabilityResolve → Identity      ExecutionClaim (Lease primitive) → │
         │   → Trust → Authorize → Policy      DomainTransition → Commit →        │
         │   → Preconditions → Idempotency     SideEffects (SideEffectReceipt)    │
         │   → Decision (+ StateSnapshot)      → Completion / Compensation        │
         └──────────────────────────────────────────────────────────────────┘
                             │
               ┌─────────────┼──────────────────────┐
               ▼             ▼                      ▼
         CAPABILITY       POLICY / TRUST          DOMAIN
         REGISTRY          / APPROVAL             (versioned state machines, scheduler /
         (+ visibility,    (+ SAFE MODE            resource graph, Offering,
           kill switches,    precedence)            BusinessObject, Payment)
           packs)
               │                                   │
               ▼                                   ▼
         DATABASE (Postgres + RLS + pgvector + outbox)   ──▶ EVENTS (outbox) ──▶ WORKFLOWS (leases) ──▶ side effects
               │                                            │
               ├──▶ WORKERS (arq) ──▶ INTEGRATIONS (sandboxed connector runtime)
               └──▶ ActionExecution (audit) ◀── MONITORING (synthetic, canary, evals)
                                                        └──▶ RECONCILIATION (SideEffectReceipt: desired-vs-observed)

   MODEL LAYER: STT (streaming) · small LLM (self-host target) · strong LLM (frontier) · TTS (streaming)
   MEMORY: session / customer / business / operational / relationship      KNOWLEDGE: curated + retrieval
   HUMAN LAYER: warm/cold transfer · takeover · approval · callback · reassignment
```

The model, voice, memory, knowledge, and human layers attach as *inputs/outputs*; the Decision Engine
and Execution Engine are the only path to a state change, and every change leaves an `ActionExecution`.

## §48. Repository structure (enforced boundaries)

```text
src/
  domain/               # PURE: resource graph, scheduler, state machines, offering, policy model
  application/          # use cases: booking, entity, workflow, approval, knowledge, memory; uow.py
  runtime/              # Business Runtime split:
  │   decision/         #   identity, trust, authorizer, policy, preconditions, idempotency, decision
  │   execution/        #   execution_claim (lease), transition, side_effects, side_effect_receipt, compensation, reconcile
  capabilities/         # registry.py (namespaces→packs→atomic), schemas.py, visibility.py, kill_switches.py, handlers/
  intelligence/         # router.py, context_engine.py, clarification.py, guard.py, speculation.py, intent.py, provider_health.py
  conversation/         # turn loop, prompt compiler, response guard
  infrastructure/       # lease.py (shared Lease primitive), http.py, db/, redis_client.py, rate_limit.py
  ports/                # Protocols + canonical DTOs (llm, stt, tts, voice, calendar, messaging, payments, storage, identity, repositories)
  adapters/             # the ONLY vendor SDKs: stt/, llm/, tts/, voice/, telephony/, calendar/, messaging/, payments/, storage/
  integrations/         # managed connectors + sandboxed connector runtime
  api/                  # FastAPI: ws /agentstream, /v1, webhooks
  workers/              # arq jobs: outbox dispatch, notifications, calendar_sync, metering, dsr, housekeeping, workflow, synthetic_monitor, reconcile
  composition.py        # the ONLY module wiring adapters → services
templates/              # industry templates (data): dental/, salon/, generic/…  (schemas, workflows, policies, evals)
evals/                  # datasets, scorers, runners, reports, compatibility_matrix
db/migrations/          # alembic
tests/                  # unit, db, integration, api, security, concurrency, synthetic-monitor
```

**Dependency direction (lint-enforced):** `api/workers → application → domain ← ports;
runtime/decision → application/domain/ports (pure reads); runtime/execution → application/domain (writes);
intelligence → application/ports; infrastructure → ports (shared primitives, no domain logic);
adapters → ports only; composition → everything (wiring).` Domain imports nothing internal;
`runtime/decision` performs no mutation; `infrastructure/lease.py` is a shared concurrency primitive
used by both `runtime/execution` and `workflows`.

## §49. Self-critique — 15×6 problems, fixed

### V3 revision re-critique (findings from this audit pass)

| V3 weakness found | Fix |
|---|---|
| "Stateless Business Runtime" also mutated state (stage 8–9) — a contradiction | **Decision Engine (pure) / Execution Engine (authoritative) split** (§2) |
| Decision and execution had one failure mode + one object | separate `Decision / ExecutionClaim / Execution / Result / Compensation` with a lifecycle state machine (§8) |
| No guard between inferred intent and mutating action | **Clarification Engine** — intent never auto-produces a write (§12.1) |
| Context assembly was a stage, not an engine with budgets | **Context Engine** with token/item budgets + provenance + injection isolation (§2.5) |
| No concurrency semantics for irreversible external actions | **execution leases + fencing tokens** (§8) |
| Capability registry had no enable/degrade/disable lifecycle | **kill switches** ENABLED/DEGRADED/DISABLED at global/tenant/agent + safe recovery (§7.1) |
| No platform-wide degradation state | **Safe Mode** (§28.1) |
| Workflow duplicate-trigger behavior unspecified | **concurrency policy** (SINGLE_ACTIVE/COALESCE/LATEST_WINS/…) (§19) |
| "Redis holds" could read as the authority | explicit "**Redis is NOT the final authority**; Postgres is" + holds are DB rows (§10) |
| Latency stated as a single number | p50/p95/p99 targets, explicitly not guarantees (§14) |
| Voice "build everything day one" under-scoped the risk | own the **control loop**, rent the **media substrate**, migrate the rest (§16) |

### Architectural weaknesses → fixes

1. Business Runtime becoming a god-object → **stateless middleware chain of pure stages** (§2).
2. "Business Brain" ambiguity → **five truth categories + hierarchy** (§5–6).
3. Everything-as-JSON → **graduated A/B/C model + promotion rule** (§4).
4. Capability explosion → **generic verbs + namespaces + config-over-proliferation** (§7).
5. Over-engineered workflow → **Postgres + arq, internal-first, Temporal only later** (§19).
6. Premature K8s/microservices → **modular monolith + measured extraction triggers** (§40).
7. Eager self-hosting → **economic triggers per layer** (§15).
8. LLM in the router → **deterministic router** (§13).
9. Industry code forks → **template-as-data + "needs code = missing capability"** (§35).
10. Painful generic abstraction → **Level A stays typed; only Level B is schema-driven** (§4).
11. Agent framework on top of the LLM → **the platform *is* the runtime; no framework** (§12).
12. Trust conflated with auth → **separate trust state** (§9).
13. Flat booking model → **resource graph + Offering** (§10–11).
14. Speculative writes ambiguity → **explicit read-only + stale-validation** (§42).
15. No monitoring → **synthetic monitoring as P0** (§31).

### Product weaknesses → fixes

1. Trust gap → ActionExecution + audit trail everywhere (§8).
2. Hallucinated confirmations → permanent zero-fabrication gate (§32).
3. Accent/Indic language gaps → STT strategy + multilingual evals + human fallback (§32).
4. Onboarding friction → 10-minute flow + conflict checks (§34).
5. Template quality variance → schema governance + linting + simulation (§36–37).
6. Robotic latency → latency budget + overlap (§14).
7. "Booked wrong is worse than no answer" → one booking engine + DB constraints (§10).
8. Escalation dead-end → rich handoff packet + control handback (§20).
9. Per-minute cost → self-host small model + tiered routing (§13–15).
10. Churn on visible errors → synthetic monitor catches regressions before customers do (§31).
11. Multi-agent conflict → scoped authorization, no privilege inheritance (§24).
12. Channel silos → unified Conversation + Person (§21).
13. Integrations insecure → sandboxed connector runtime (§22).
14. No proof of quality → eval harness + canary (§32).
15. Dashboard as CRUD → "what needs attention" queue (§33).

### Scalability → fixes

1. Single Postgres ceiling → replicas + partitioning, ordered, measured (§40).
2. Voice concurrency → dedicated voice infra at the trigger point (§40).
3. Inference saturation → dedicated vLLM GPU when concurrency justifies (§15).
4. Queue saturation → message broker only when arq bottlenecks (§40).
5. Event volume → time-partitioned events/usage/messages (§26).
6. Retrieval cost → hybrid retrieval + deterministic-first (§18).
7. Tenant sprawl → shared schema + RLS, no per-tenant DBs (§26).
8. Template sprawl → schema registry + governance (§36).
9. ActionExecution volume → partitioned + archived (§26).
10. Redis hold contention → short TTL + Postgres-backed fallback (§41).
11. Multi-region demand → only for real latency/residency markets (§40).
12. Worker backpressure → outbox + dead-letter + replay (§27).
13. Cost per interaction → tiered routing + batching (§13–15).
14. Connection overhead → process-wide clients + keepalive (§14).
15. Embedding drift → versioned embeddings + re-index jobs (§18).

### Latency → fixes

1. Reasoning model in hot path → route to fast model for the 90% case (§13).
2. Serial STT→LLM→TTS → overlap + streaming (§14).
3. Cold tool calls → speculative reads (§42).
4. Per-call HTTP → process-wide client + HTTP/2 (§14).
5. No speculative availability → read-only speculation on partial intent (§12).
6. Full-reply TTS → sentence-chunked (§14).
7. No barge-in → owned voice loop (§16).
8. Cross-region models → regional compute (§14).
9. N+1 availability → batched scheduler queries (§10).
10. LLM in router → deterministic router (§13).
11. Context assembly slow → budgeted, whitelisted, cached (§12).
12. Cold model start → persistent KV cache + warmup (§14).
13. DB round trips → pooled connections + read-optimized indexes (§14).
14. Network tail → persistent connections + keepalive (§14).
15. Unbounded tool loop → per-call round cap (§12).

### Security → fixes (all in §28)

Prompt injection, malicious content, poisoned memory, cross-tenant, tool abuse, privilege escalation,
webhook replay/forgery, SSRF, malicious connectors, exfiltration, compromised integrations,
hallucinated actions, trust bypass, replay of actions, spec-write abuse — each mapped to its defense
location in §28.

### Unnecessary complexities → avoided

No K8s day one; no microservices day one; no separate vector DB; no custom ML platform; no agent
framework; no EAV; no per-tenant DBs; no Temporal day one; no in-house STT/TTS day one; no no-code
workflow UI before the engine; no arbitrary-URL tool; no "everything self-hosted" ideology; no
speculative writes; no global event ordering; no LLM in the router.

## §49.1 Phased self-critique (10×7, with phase + fix)

Each row: *risk → why it matters → fix → phase*. (Phase = where the fix is addressed; not where it
first bites.) Fixes are incorporated into the design above, not deferred.

### Architectural (10)

1. Decision/Execution boundary erodes → the correctness guarantee is the whole product → keep the two
   engines physically separate (`runtime/decision/` vs `runtime/execution/`), lint-enforced → MVP.
2. Situation becomes a second source of truth → stale reads cause wrong actions → enforce "derived
   view" via construction (no persistence table, only references) + versioned invalidation → MVP.
3. Capability registry grows past ~40 → unbounded audit surface → namespaces + generic verbs + a
   "new atomic requires platform approval" gate → V2.
4. Resource graph over-formalized → constrained-scheduling edge cases → keep graph as Postgres
   relations + a `Constraint` type, no graph DB → MVP.
5. Truth hierarchy leaks (memory used as fact) → fabricated answers → provenance tags enforced in code
   (Context Engine) → MVP.
6. Promotion rule ignored → Level B objects rot into ungoverned aggregates → schema-governance CI gate
   flags promotion candidates → V2.
7. StateSnapshot incomplete (missing a version) → stale write slips through → snapshot is generated by
   the UoW, not hand-assembled → MVP.
8. Clarification over-used → robotic UX → NEVER/OPTIONAL/REQUIRED confirmation + budget → MVP.
9. Safe Mode is a second code path → drift → Safe Mode is a capability-scope override, not new code → V2.
10. Templates accrete logic → vertical forks → template lint rejects logic; "needs code" = missing
    capability → V2.

### Product (10)

1. Businesses won't trust AI to act → trust loop is the product → audit trail + zero-fabrication →
   MVP.
2. Hallucinated confirmation → brand-damaging → permanent gate + eval → MVP.
3. Accent/Indic language gaps → real calls fail → multilingual eval + human fallback → MVP.
4. Onboarding friction → churn → 10-minute flow + conflict checks → MVP.
5. "Booked wrong is worse than no answer" → one booking engine + DB constraints → MVP.
6. Escalation dead-end → rich handoff + clean handback → MVP.
7. Per-minute cost kills margin → self-host small model + tiered routing → SCALE.
8. Template quality variance → schema governance + simulation → V2.
9. Latency feels robotic → p50/p95 SLOs + overlap → MVP.
10. No proof of quality → eval + canary + synthetic monitor as selling point → MVP.

### Implementation (10)

1. Execution exactly-once wrongly claimed → double side effects → at-least-once + idempotency + lease
   → MVP.
2. Leases silently expire mid-commit → partial effects → fencing token + heartbeat + reaper → MVP.
3. Retry of mutation → double-charge → retry only idempotent externals → MVP.
4. Per-call DB/session churn → latency → pooled, process-wide clients → MVP.
5. Provider SDK leaked outside adapters → lock-in → lint-enforced adapter boundary → MVP.
6. Stale approval voiding forgotten → stale write → version check in Execution Engine → MVP.
7. Confirmation conflated with approval → friction or unsafe skip → three independent gates → MVP.
8. Workflow duplicate storms → repeated callbacks → concurrency policy (SINGLE_ACTIVE default) → V2.
9. Interaction budget missing → infinite loops → budget + graceful exhaustion → MVP.
10. No subsystem contracts → coding agent invents → §50 implementation readiness → MVP.

### Security (10)

1. Prompt injection → tool abuse → manifest as authorization surface + output guard → MVP.
2. Poisoned memory → memory never executed/never tool args → MVP.
3. Malicious template/schema → schema registry + lint + review gate → V2.
4. Confused deputy (agent abuses a connector) → per-action connector schemas + no raw URL → MVP.
5. Cross-agent privilege escalation → handoff transfers context not authority → V2.
6. SSRF via custom connector → host allowlist + egress proxy → MVP.
7. Webhook replay/forgery → HMAC + timestamp + dedupe → MVP.
8. Stale authorization (revoked but cached) → per-call manifest rebuild → MVP.
9. Provider compromise → least privilege, scoped keys, revocation, audit → MVP.
10. Data exfiltration via reads → read capabilities scoped + redaction → MVP.

### Latency (10)

1. Reasoning model hot path → route fast for 90% → MVP.
2. Serial STT→LLM→TTS → overlap + streaming → MVP.
3. Cold reads → speculative read-only → MVP.
4. Per-call HTTP → keepalive + HTTP/2 → MVP.
5. No barge-in → owned control loop → MVP.
6. Cross-region → regional compute → V2.
7. N+1 availability → batched scheduler queries → MVP.
8. Full-reply TTS → sentence-chunked → MVP.
9. Cold model → KV cache + warmup → SCALE.
10. Unbounded tool loop → round cap → MVP.

### Scaling (10)

1. Single Postgres ceiling → replicas + partitioning, measured triggers → SCALE.
2. Inference saturation → dedicated vLLM GPU on concurrency trigger → SCALE.
3. Queue saturation → broker only when arq bottlenecks → SCALE.
4. Voice media concurrency → dedicated voice infra on latency trigger → SCALE.
5. Event volume → time-partitioned append-only tables → SCALE.
6. Retrieval cost → hybrid + deterministic-first → V2.
7. Tenant sprawl → shared schema RLS (no per-tenant DB) → MVP.
8. Template sprawl → schema registry governance → V2.
9. Redis hold contention → short TTL + Postgres fallback → MVP.
10. Multi-region → only for a real latency/residency market → SCALE.

### Unnecessary complexities (10) — all deliberately avoided

1. Kubernetes before a measured trigger. 2. Microservices before service divergence. 3. Separate vector
DB. 4. A custom ML platform. 5. An "agent framework" on the LLM. 6. EAV / everything-JSON. 7. Per-tenant
DBs. 8. Temporal. 9. In-house STT/TTS day one. 10. No-code workflow UI before the internal engine proves
itself. (Phase: none — avoid always.)

## §49.2 Incorporate-fixes note

Every fix above is already reflected in the design: Decision/Execution split (§2), StateSnapshot (§2),
action lifecycle + leases (§8), confirmation semantics + transaction classes (§7), identity/trust
pipeline (§9), provider-health routing (§22), interaction budget (§3), WorkItem/lifecycle/goals
(§25), implementation contracts (§50), Safe Mode (§28.1), concurrency policy (§19). No fix in this list
is a future TODO.
