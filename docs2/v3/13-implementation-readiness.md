# 13 — Implementation readiness (subsystem contracts)

For each major subsystem: responsibility, interface, inputs, outputs, invariants, dependencies,
persistence, error behavior, retry behavior, and the tests that prove it. This is the contract a coding
agent builds against — no architectural gap is left to invent.

## Decision Engine

- **Responsibility:** decide "should this action happen?", purely.
- **Interface:** `decide(situation, proposal, state_snapshot) -> Decision`.
- **Inputs:** `Situation`, `Proposal` (tool_call + reason + confidence), `StateSnapshot`.
- **Outputs:** `Decision` (disposition, capability, version, reasons[], risk, approvals_required,
  state_snapshot, validity.expires_at).
- **Invariants:** no mutation, no external I/O; first refusal fails closed; every stage appends a reason.
- **Dependencies:** `runtime/decision/*` stages; `capabilities/` (read); `domain/` predicates (read-only).
- **Persistence:** none (the `Decision` is persisted only after, by the caller).
- **Error behavior:** any exception → `DENIED` (fail closed) with a reason.
- **Retry:** none — it is deterministic; re-run only with a fresh `StateSnapshot`.
- **Tests:** unit — each stage pure (`(situation, proposal) → verdict`); a full decision path without
  DB/LLM; refusal short-circuits; stale-snapshot → void.

## Execution Engine

- **Responsibility:** execute an approved `Decision` safely, durably, at-least-once + idempotently.
- **Interface:** `claim(decision) -> ExecutionClaim` · `transition(claim, authoritative_state) ->
  Result` · `commit` · `dispatch_side_effects`.
- **Inputs:** `Decision`, authoritative current state, fencing token.
- **Outputs:** `ExecutionAttempt`, `ExecutionClaim` (shared `Lease`), `Result`, `SideEffectReceipt`
  (desired-vs-observed), terminal `ActionExecution` state.
- **Invariants:** decision immutability; optimistic-concurrency staleness rejection; only the lease
  holder mutates; idempotency per the capability's *own* key (no universal formula).
- **Dependencies:** `domain/` transitions, `application/uow.py`, outbox, `infrastructure/db`,
  `infrastructure/lease.py`.
- **Persistence:** `action_executions` (+ `execution_claims`, `side_effect_receipts`) — Postgres.
- **Error behavior:** stale → re-decide; lease loss → abort; crash → reaper re-claims; timeout →
  `TIMED_OUT` → reconciliation.
- **Retry:** idempotent external effects only, same key; never blind-retry mutations.
- **Tests:** concurrency — two workers fenced, one effect; crash-recovery via reaper; duplicate delivery
  → one effect (via `SideEffectReceipt` observed-match); stale decision rejected.

## Context Engine

- **Responsibility:** build exactly what the model may see, under budgets.
- **Interface:** `build(situation, ai_employee, channel, intent) -> LLMContext`.
- **Inputs:** `Situation`, `AIEmployee`, channel, intent.
- **Outputs:** `LLMContext` (facts, knowledge, memory, operational_state, capabilities, policies,
  recent_actions, provenance).
- **Invariants:** token/item budgets; every block provenance-tagged; permission-filtered; injection-isolated.
- **Dependencies:** `intelligence/`, `capabilities/`, `memory/`, `knowledge/` (all reads).
- **Persistence:** none (reads only; caches via Situation).
- **Error behavior:** budget exhausted → drop lowest-relevance blocks deterministically, never overflow.
- **Retry:** none (reads).
- **Tests:** budget never exceeded; unauthorized fact never injected; stale block dropped/flagged;
  injected content marked as data.

## Clarification Engine

- **Responsibility:** turn ambiguous intent into a minimal clarifying question (never a mutation).
- **Interface:** `clarify(intent, entities, missing_args, history) -> ClarificationOutcome`.
- **Inputs:** intent distribution, entities, capability argument requirements, clarification history.
- **Outputs:** `{question(s) | proceed | escalate}`.
- **Invariants:** no proposal emitted with unresolved REQUIRED args; loop capped by interaction budget.
- **Dependencies:** `capabilities/` (schemas), `intelligence/`.
- **Persistence:** none (history from conversation).
- **Error behavior:** repeated failure → escalate (budget).
- **Retry:** n/a.
- **Tests:** "I can't make tomorrow" → asks, never `booking.cancel`; combined questions; escalation on
  3rd failure.

## Router

- **Responsibility:** deterministic path selection (State/Fact · Deterministic · Fast · Strong · Human).
- **Interface:** `route(situation, intent, confidence, risk, trust, health) -> Route`.
- **Inputs:** intent distribution, entity confidence, trust, risk, action candidate, workflow, channel,
  budgets, capability health, provider health.
- **Outputs:** `Route {path, model, manifest, speculative_results?}`.
- **Invariants:** deterministic (same inputs → same path); no LLM in the router; <30 ms.
- **Dependencies:** `intelligence/`, `capabilities/`, health signals.
- **Persistence:** none.
- **Error behavior:** unknown → `Strong`, then `Human` if unhealthy.
- **Retry:** n/a.
- **Tests:** golden input→path table; provider-health deprioritization; determinism (repeated runs).

## Capability registry

- **Responsibility:** namespace → pack → atomic registry; manifest compilation; health/kill-switches/visibility.
- **Interface:** `resolve(id, version)`, `compile_manifest(tenant, employee, channel, situation)`.
- **Inputs:** tenant/employee/channel scope, health state, visibility, policies.
- **Outputs:** atomic capability descriptors (with `visibility`) + compiled manifest (visibility-filtered).
- **Invariants:** atomic = the authorization/execution boundary; ~40 atomics, never thousands;
  `DISABLED` overrides `ENABLED`; scope precedence global > tenant > employee; `HIDDEN`/`INTERNAL`
  capabilities never reach a manifest.
- **Dependencies:** `capabilities/`, `runtime/policy`.
- **Persistence:** capability versions + health/kill-switch state in Postgres.
- **Error behavior:** unknown id/version → refuse (fail closed).
- **Retry:** n/a.
- **Tests:** manifest excludes what the caller can't use; precedence; staged recovery (DISABLED →
  DEGRADED → ENABLED).

## Scheduler / Resource graph

- **Responsibility:** availability + conflict-free booking over the resource graph.
- **Interface:** `availability(offering, resources, window)`, `book(...)`, `reschedule`, `cancel`.
- **Inputs:** Offering, Resources, window, constraints, buffers/travel.
- **Outputs:** slots, `Booking` (HELD/CONFIRMED/…), conflict alternatives.
- **Invariants:** Postgres exclusion constraint (no overlap); idempotent by key; Redis never the
  authority; stale speculative reads rejected at commit.
- **Dependencies:** `domain/`, `infrastructure/db`, Redis (holds only).
- **Persistence:** `resources`, `resource_edges`, `bookings`, `constraints` — Postgres.
- **Error behavior:** conflict → return alternatives; stale → re-check → reject.
- **Retry:** none (booking not auto-retried).
- **Tests:** 100-concurrent single-winner; multi-resource conflict; stale-speculative rejection;
  timezone correctness.

## Workflow engine

- **Responsibility:** durable, lightweight workflow execution.
- **Interface:** `trigger(event)`, `step(instance)`, `schedule_wake(instance, reason, at)`.
- **Inputs:** events, workflow definition, step history.
- **Outputs:** step effects (tool/AI/message/call/task), wake jobs.
- **Invariants:** durable timers; execution lease; idempotent steps; deterministic replay; concurrency
  policy (SINGLE_ACTIVE default).
- **Dependencies:** outbox, `application/`, `domain/`, workers.
- **Persistence:** `workflow_instances` + step history (Postgres).
- **Error behavior:** step failure → bounded retry → dead-letter; crash → replay.
- **Retry:** per-step exponential backoff.
- **Tests:** durable-timer survives restart; duplicate trigger coalesced; replay determinism; no
  automation storm.

## Outbox / events / workers

- **Responsibility:** at-least-once, ordered-per-aggregate event delivery.
- **Interface:** `publish(event)` (in-tx), `poll`, `consume`, `replay`, `dead_letter`.
- **Inputs:** domain events.
- **Outputs:** dispatched side effects, `processed_events` dedupe.
- **Invariants:** state + outbox atomic; idempotent consumers; per-aggregate order; no global exactly-once.
- **Dependencies:** Postgres, Redis, arq workers.
- **Persistence:** `outbox_events`, `processed_events`, dead-letter table.
- **Error behavior:** failure → retry → dead-letter → reconciliation.
- **Retry:** bounded, backoff, idempotent.
- **Tests:** crash between commit and dispatch → still delivered once; replay idempotent; ordering.

## Identity / trust resolver

- **Responsibility:** contact point → identity → trust (scoped, expiring, reason-bearing).
- **Interface:** `resolve(contact_point, evidence) -> (person|org, trust)`.
- **Inputs:** contact point, evidence (OTP/JWT/prior-interaction/CRM id).
- **Outputs:** identity + trust assertion.
- **Invariants:** phone alone never grants sensitive access; downgrade immediate, elevation evidence-gated.
- **Dependencies:** `runtime/decision/identity.py`, `runtime/decision/trust.py`.
- **Persistence:** `persons`, `trust_assertions` (scoped, expiring).
- **Error behavior:** unresolved → `UNKNOWN`; disputed → `HIGH_RISK`.
- **Retry:** n/a.
- **Tests:** phone → IDENTIFIED not VERIFIED; downgrade on dispute; trust scoping; expiry.

## Memory

- **Responsibility:** session/customer/business/operational/relationship memory.
- **Interface:** `write(scope, typed_fact, confidence, provenance)`, `read(scope, person, filters)`.
- **Inputs:** validated extraction (typed fields, not prose).
- **Outputs:** confidence-tagged, provenance-bearing memory.
- **Invariants:** memory may shape tone/retrieval, never tool args/policy/transitions/financial actions;
  verified vs inferred; erasable.
- **Dependencies:** `application/memory`, `infrastructure/db`.
- **Persistence:** `memory_entries` (RLS-scoped).
- **Error behavior:** malformed → reject; unverified → store as `inferred`.
- **Retry:** n/a.
- **Tests:** poisoning inert (never executed, never tool args); erasure; confidence gating.

## Knowledge

- **Responsibility:** structured facts + unstructured knowledge with provenance/freshness.
- **Interface:** `ingest(source)`, `route(question) -> {facts|db|retrieval|memory|integration}`, `retrieve(query)`.
- **Inputs:** sources (web/PDF/FAQ/…), question.
- **Outputs:** cited, fresh knowledge; routing decision.
- **Invariants:** never RAG a database; hybrid BM25+vector; every answer cited; stale flagged.
- **Dependencies:** `application/knowledge`, pgvector, adapters.
- **Persistence:** `knowledge_items` + embeddings (Postgres/pgvector).
- **Error behavior:** stale → flag/refresh; low-confidence → deterministic fallback.
- **Retry:** ingestion retry with backoff.
- **Tests:** routing correctness; citation presence; freshness enforcement.

## Integrations (connector runtime)

- **Responsibility:** sandboxed external calls (managed + custom).
- **Interface:** `invoke(integration_action, args, schema)`.
- **Inputs:** named action + schema-validated args.
- **Outputs:** schema-validated result.
- **Invariants:** host/method allowlist; no raw URL/SQL; credential isolation; egress proxy; audit.
- **Dependencies:** `integrations/`, `infrastructure/http`, ports.
- **Persistence:** `integrations`, `webhook_inbox`, audit.
- **Error behavior:** timeout/5xx → circuit breaker → degraded → human.
- **Retry:** idempotent actions only, bounded.
- **Tests:** SSRF blocked; schema violation rejected; circuit opens on errors; audit written.

## Synthetic monitor / eval

- **Responsibility:** continuous proof of correctness + regression capture.
- **Interface:** `run_scenario(tenant_shadow, scenario) -> report`; `on_regression -> disable(capability)`.
- **Inputs:** scenario set, shadow tenant config.
- **Outputs:** pass/fail + metrics; kill-switch actions.
- **Invariants:** synthetic never touches real customer state; critical regression → scoped disable →
  alert → fallback → re-evaluate → staged re-enable.
- **Dependencies:** full runtime, `evals/`.
- **Persistence:** `synthetic_runs`, `eval_reports`.
- **Error behavior:** failure → escalate alert, disable capability.
- **Retry:** re-run before declaring a regression.
- **Tests:** a seeded regression is detected and disabled; no real-state mutation; every prod failure
  becomes a regression case.
