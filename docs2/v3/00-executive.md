# 00 — Executive: Decision/Execution, Situation, Context, Domain, Truth

## §1. Fundamental architectural thesis

> **The AI proposes; deterministic systems decide. The AI is a sensor and a mouth — never a hand.**

The AI has **zero authority** to mutate business state. It emits a *proposal* (a structured tool call
with a stated reason and a confidence), and the runtime decides whether — and how — that proposal
becomes reality. This is split into two engines (§2):

```text
PROPOSAL ──▶ DECISION ENGINE ("should this happen?") ──▶ EXECUTION ENGINE ("make it happen safely")
```

The full control lifecycle:

```text
AI proposal (tool_call + reason + confidence)
  ── DECISION ENGINE (pure, no mutation) ─────────────────────────────
  1. capability resolution   — real, enabled, versioned capability?
  2. identity resolution     — tenant/location/person/contact (SERVER-DERIVED)
  3. trust evaluation        — UNKNOWN/IDENTIFIED/VERIFIED/HIGH_RISK/HUMAN_ONLY
  4. authorization           — AIEmployee permission × channel?
  5. policy evaluation       — risk tier, approval, business policy (data)
  6. precondition validation — domain predicates over current state
  7. idempotency             — dedupe by action key
  8. decision                — AUTOMATIC | CONDITIONAL | HUMAN_APPROVAL | PROHIBITED
  ── EXECUTION ENGINE (requires authoritative state) ─────────────────
  9. execution claim         — lease ownership (fencing against concurrent workers)
 10. domain transition       — the state machine validates the *transition*
 11. commit                  — business state + outbox event, one transaction
 12. side effects            — async, idempotent, retried
 13. completion / compensation / reconciliation
  ── audit (throughout) ──────────────────────────────────────────────
 14. ActionExecution         — who, what, why, result, cost
```

**What is pure vs authoritative:**

- **Decision Engine** = pure functions of `(Situation, Proposal, authoritative read-snapshot)`. It
  performs **no mutation and no external I/O** — only reads of an authoritative state snapshot. Fully
  unit-testable, fully replayable, deterministic given the same snapshot.
- **Execution Engine** = the only place that touches authoritative state. It claims ownership of a
  `Decision`, performs the domain transition, and commits. It is **not** pure — it owns leases,
  transactions, and side-effect dispatch.

Splitting them is the fix for the V3 flaw where the "stateless Business Runtime" also performed the
mutation (stage 8–9). Decision and execution have different failure modes, different test strategies,
and different latency budgets — they must not be one object.

## §2. Decision Engine → Execution Engine

### The StateSnapshot

A `StateSnapshot` is an immutable, versioned view of the authoritative state the Decision Engine read
while deciding. It is **not** a second source of truth — it exists to make staleness detectable.

```text
StateSnapshot:
  captured_at, expires_at
  aggregate_versions: { booking_id → version, person_id → version, … }   # optimistic-lock versions
  resource_versions:  { resource_id → availability_version }
  policy_version
  external_freshness: { calendar_synced_at, crm_synced_at, … }          # max-age checks
```

### The Decision object

```text
Decision:
  id, tenant_id, trace_id
  disposition: AUTOMATIC | CONDITIONAL | HUMAN_APPROVAL | PROHIBITED
  capability, capability_version, namespace
  normalized_input, proposed_transition
  trust_level, risk, monetary_impact
  approvals_required: []
  reasons: [ {code, message} ]        # every stage appends; why is always reconstructable
  state_snapshot: StateSnapshot       # what the decision was based on
  validity: { expires_at }            # decision is valid only for a bounded window
```

**Stale-decision rejection:** execution re-checks `state_snapshot.aggregate_versions` / `resource_versions`
against the *current* authoritative state (optimistic concurrency). If any version moved, or
`validity.expires_at` passed, or `external_freshness` exceeded its max-age, the decision is **void** —
the Execution Engine refuses and re-runs the Decision Engine against fresh state. **A stale decision can
never mutate newer state** (invariant #6).

### The Execution objects

```text
ExecutionAttempt — one worker's attempt to execute an approved Decision (a decision may have many)
ExecutionClaim    — a lease: (attempt_id, owner_worker, claimed_at, lease_until, fencing_token)
Execution         — the aggregate of attempts: (decision_id, state, heartbeat, final_result)
Result            — domain result + output + side-effect receipts
Compensation      — a compensating ActionExecution (new row, references the original)
```

**The Decision is immutable** once produced; execution is a *separate*, retryable lifecycle. An approved
decision may have **multiple attempts** (a worker crashed and a reaper re-claimed); attempts are
idempotent and fenced, so multiple attempts still yield **one** effect.

**Execution semantics (honest, not "exactly-once"):** at-least-once delivery + idempotent execution +
explicit execution ownership. No distributed system can literally guarantee exactly-once side effects;
we guarantee **exactly-once-in-effect** by making every execution idempotent and owning each execution
with a lease.

### Nature of each object (implementation-grade)

| Object | Pure? | Reads authoritative state? | Mutates? | Needs a transaction? | Retryable? | Replayable? |
|---|---|---|---|---|---|---|
| `Proposal` | ✅ | ❌ | ❌ | ❌ | — | ✅ |
| `Situation` | ✅ (derived view) | ✅ (read snapshot) | ❌ | ❌ | — | ✅ |
| `StateSnapshot` | ✅ | ✅ (read) | ❌ | ❌ | — | ✅ |
| `Decision` | ✅ (given snapshot) | via snapshot | ❌ | ❌ | ❌ (immutable) | ✅ |
| `ExecutionClaim` | ❌ | ✅ | ✅ (lease row) | ✅ | ✅ | — |
| `ExecutionAttempt` | ❌ | ✅ | ✅ | ✅ | ✅ (idempotent) | ✅ |
| `DomainTransition` | ❌ (state machine) | ✅ | ✅ | ✅ (with commit) | ❌ (once) | ✅ (sandbox) |
| `Result` | ✅ | — | ❌ (immutable) | written once | ❌ | ✅ |
| `Compensation` | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ |

Database-backed operations (claim, transition, commit) are **never** described as "pure"; only
`Proposal`, `Situation`, `StateSnapshot`, `Decision`, and `Result` are pure functions of their inputs.
`StateSnapshot` is *captured* by the Unit-of-Work (a single read), then treated as an immutable value;
"pure" refers to how it is *used* downstream, not how it is produced.

### Situation vs StateSnapshot (two views, two consumers)

| | `Situation` | `StateSnapshot` |
|---|---|---|
| Consumer | the AI + Context Engine (what the model may see) | Decision/Execution (what correctness needs) |
| Purpose | assemble context, route, clarify | guard writes against staleness |
| Content | intent, entities, trust, manifest, knowledge/memory refs | aggregate/resource/policy versions + external freshness |
| Scope | interaction-wide, refreshed per turn | per-decision, captured at decision time |

They are **not** the same object and are not merged: `Situation` is wide and cheap (for reading);
`StateSnapshot` is narrow and exact (for concurrency control). A `Situation` may *contain* a
`StateSnapshot` for the current turn, but the two serve different consumers and are versioned
independently.

### Boundaries (still no god-object)

- **Decision Engine owns:** sequencing the decision stages; producing a `Decision`. No state, no policy
  content, no trust rules — only orchestration of pure stages. First refusal fails closed.
- **Execution Engine owns:** claims, transactions, side-effect dispatch, compensation, reconciliation.
- **Neither owns:** policy *content* (data), domain *logic* (`domain/`), trust *rules*
  (`runtime/trust.py`).
- **Rule:** every decision stage is a pure function `(Situation, Proposal) → Verdict`; every execution
  step is an explicit, idempotent operation on authoritative state. This keeps both engines unit-testable
  without a DB or an LLM, and structurally incapable of becoming a god-object.

## §3. Situation model — rigorous contract

A first-class **derived view**, assembled at interaction start and refreshed per turn. It is never a
source of truth.

```text
Situation:
  tenant, location (→ timezone)
  person, contact_point, organization
  channel, ai_employee, conversation, current_turn
  intent (distribution), entities
  trust_level + evidence
  active_workflow, operational_state (derived)
  risk_level
  available_capabilities (manifest)
  relevant_facts, relevant_knowledge, relevant_memory
  interaction_budget (token/round/tool caps)
  assembled_at, source_versions
```

### What is persisted / ephemeral / cached / recomputed

| Field group | Persistence | Rationale |
|---|---|---|
| `tenant_id, conversation_id, person_id, ai_employee_id, workflow_instance_id, contact_point_id` | **persisted** (as references on Conversation/Message) | reconstruction key |
| `intent, entities, risk, trust evidence, relevant_* , manifest` | **ephemeral** (per turn) | recomputed each turn from authoritative state |
| whole Situation object | **cached** (Redis/in-memory, TTL = interaction lifetime) | latency only, never correctness |
| `operational_state` | **recomputed** (derived from domain + workflows) | never stored as truth |
| `source_versions` | **persisted** (each source's version/updated_at) | stale-invalidation |

### Refresh & invalidation

- Rebuilt each turn from authoritative state; the cache is a *hint*, dropped on any source-version bump.
- **Stale invalidation:** each component (facts, knowledge, memory, workflow) carries its
  `source_version`; the Situation records which versions it assembled. A consumer that will *write*
  re-checks the authoritative state anyway (§42) — the Situation never gates a write.
- **Versioning:** `situation.version = hash(source_versions)`. A change to any source invalidates the
  cached Situation for that interaction.

**Invariant: Situation is a view, never a second source of truth.** It cannot go stale relative to the
domain because writes always re-validate against the DB, not against the Situation.

### Interaction budget (first-class)

Every interaction carries a bounded budget, enforced by the Conversation/Runtime, so the AI can never
loop indefinitely:

```text
interaction_budget:
  max_turns
  max_duration
  max_model_cost_usd
  max_tool_calls
  max_failed_clarifications     # repeated ambiguity → stop asking, escalate
  max_high_risk_actions
  max_external_latency_ms       # cumulative external wait
```

**Graceful exhaustion:** when a budget is exhausted, the system *degrades*, never hangs: out of
clarification budget → escalate to human; out of tool budget → answer with what it has or escalate; out
of cost/duration → wrap up politely and (if appropriate) offer a callback. Exhaustion is a structured
event (`interaction_budget_exhausted {reason}`) fed to monitoring/evals.

## §2.5 Context Engine (first-class)

The Context Engine builds exactly what the model may see, from the Situation, under strict budgets.

```text
Context Engine(situation, ai_employee, channel, intent) → LLMContext:
  authoritative_facts    (whitelisted, fresh)
  relevant_knowledge     (retrieved + cited, budget-capped)
  permitted_memory       (permission-filtered, confidence-tagged, isolated section)
  operational_state      (derived, minimal)
  allowed_capabilities   (the compiled manifest — name + schema + few-shot)
  applicable_policies    (only what constrains this turn)
  recent_actions         (bounded, this conversation)
  provenance             (source + freshness for each block)
```

### How it enforces its own rules

- **Giant prompts** → hard token budget + per-block item caps (e.g., ≤ 8 knowledge items, ≤ 5 recent
  actions); truncation is deterministic (rank by relevance/recency), never "the model decides".
- **Redundant DB reads** → the Context Engine reads the Situation's already-fetched snapshot; it issues
  *zero* new reads on the hot path (speculative reads ran earlier, §42).
- **Irrelevant memory** → memory injection is filtered by permission + relevance score + confidence;
  `inferred` memory never enters unless it clears the tone-only bar.
- **Prompt injection** → every injected block (memory, knowledge, tool results) is delimited and marked
  *as data*; the system prompt is compiled and isolated; nothing injected is executed.
- **Stale data** → each block carries `observed_at`/`expires_at`; expired blocks are dropped or flagged,
  never silently used.
- **Unauthorized exposure** → every block is permission-filtered against the AIEmployee's data scope;
  a fact the agent can't read is never injected, so the model can't exfiltrate what it never saw.

**What stays OUTSIDE the model:** other tenants' data (RLS + permission filter), raw integration URLs/
credentials, full policy rule bodies (only the applicable subset is summarized), unverified memory, and
any fact beyond the agent's read scope.

## §4. Graduated domain model

Do **not** make everything a JSON entity. Three explicit levels:

### Level A — first-class typed concepts (real invariants, typed code)

`Tenant, Location, Person, Organization, Resource, ResourceType, Offering, Booking, Conversation,
Message, AIEmployee, Capability, ActionExecution, WorkflowInstance, Payment, Integration, EventOutbox`.
Typed tables, real FKs, constraints, dedicated state machines.

### Level B — schema-driven extensible business records

`Lead, Opportunity, Quote, Ticket, Case, Job, Order, Product, Membership, Subscription` … — a
validated-JSONB `BusinessObject` with a `schema_id` + promoted columns (`stage`, `status`, `due_at`,
`assigned_to`, `amount`, `reference`, `external_id`). Not EAV: one JSONB payload, one schema, no
attribute-join table.

### Level C — derived views/state (computed, never source of truth)

Operational state, analytics, summaries, attention queues, aggregated metrics — projections over A/B,
materialized only as caches.

### The promotion rule (rigorous)

Promote a Level B object to Level A when it develops a **combination** (≥2, or any single
high-severity one) of:

1. **Hard invariants** — needs a DB constraint (exclusion, unique, check).
2. **Complex transactions** — multi-aggregate atomic changes.
3. **Specialized indexing** — non-promoted-column query patterns that JSONB can't serve.
4. **High-volume querying** — hot-path reads by real columns.
5. **External sync semantics** — bidirectional sync with a calendar/CRM (needs an authority + conflict
   handling).
6. **Financial importance** — money/identity/regulatory weight.
7. **Concurrency requirements** — optimistic locking / versioning / row-level contention.
8. **Complex lifecycle** — a state machine with ≥N states and guarded transitions.

**Migration B → A:** add a typed table; copy + promote fields to columns; introduce constraints and a
state machine in `domain/`; write an Alembic data migration; dual-write/dual-read for one release, then
cut over. Demotion almost never happens. The rule is **mechanical and gated**, so "extensible object"
can't silently rot into an under-disciplined first-class aggregate.

## §5. Business truth categories (unchanged, still correct)

| Category | Examples | Storage | Authority |
|---|---|---|---|
| **Authoritative Facts** | hours, prices, appointments, order status, inventory, customer records | typed Postgres tables | highest (§6) |
| **Knowledge** | FAQs, manuals, policies-as-docs, PDFs, website, product info | `knowledge_items` + pgvector | curated, citable |
| **Policy** | cancellation/refund/approval/comms/escalation rules | `policy_rules` (data) | executable rule set |
| **Memory** | customer preferences, prior interactions, long-term context | `memory_entries` (typed/verified) | low (§17) |
| **Operational State** | pending callback, unresolved ticket, active workflow, awaiting approval | derived from domain + workflows | derived, never "remembered" |

Every category carries provenance `{source, timestamp, freshness, confidence, verification_state,
owner}`.

## §6. Truth hierarchy (authority ordering, formalized)

Machine-readable provenance level (every fact/knowledge/memory block carries exactly one):

```text
source_truth_level:
  AUTHORITATIVE    ← Postgres domain state (RLS + constraints)
  TRUSTED_EXTERNAL ← calendar / CRM / payment, re-validated before write-dependency
  CURATED          ← staff-authored business knowledge (cited)
  DERIVED          ← computed from authoritative state (operational state, aggregates)
  VERIFIED_MEMORY  ← extracted from committed, confirmed interactions
  INFERRED         ← model-guessed
  GENERATED        ← model output, transient, always guarded
```

This is the single machine-readable ordering used by the Context Engine (to tag blocks) and the
Execution Engine (to refuse arguments below the action's required level). It is not a second taxonomy —
it is the §5 categories expressed as a provenance enum.

| Level | Customer-facing claim | Tool argument | Policy | State transition | Financial action |
|---|---|---|---|---|---|
| `AUTHORITATIVE` | ✅ verbatim | ✅ | ✅ | ✅ (source) | ✅ |
| `TRUSTED_EXTERNAL` | ✅ re-validated | ✅ after freshness check | ✅ (data) | ⚠️ re-checked | ✅ re-validated |
| `CURATED` | ✅ cited | ❌ | ✅ (as data) | ❌ | ❌ |
| `DERIVED` | ✅ (computed) | ✅ if from AUTHORITATIVE | ❌ | ❌ | ❌ |
| `VERIFIED_MEMORY` | ⚠️ phrasing only | ❌ | ❌ | ❌ | ❌ |
| `INFERRED` | ❌ | ❌ | ❌ | ❌ | ❌ |
| `GENERATED` | ❌ until guarded | ❌ | ❌ | ❌ | ❌ |

**The upgrade rule:** the LLM must **never** upgrade lower-trust information into authority — a model
may *cite* `CURATED`, but it may not *decide* or *act* from `VERIFIED_MEMORY`/`INFERRED`/`GENERATED`. If a
fact is needed for a tool argument or a financial action, it must come from `AUTHORITATIVE`/
`TRUSTED_EXTERNAL` or a validated entity extraction. This rule is enforced in code (the Context Engine
tags each block with its `source_truth_level`; the Execution Engine refuses arguments whose provenance
is below the action's required level).
