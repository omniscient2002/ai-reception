# 06 — Business model, database, events, speculation, compensation

## §25. Universal business model (core relationships)

```text
Tenant ──owns──▶ Location
Tenant ──owns──▶ Person (roles: customer / staff / contact)
Tenant ──owns──▶ Organization (B2B counterparty)
Tenant ──owns──▶ ResourceType / Resource ──edge──▶ Resource (graph)
Tenant ──owns──▶ Offering (requires Resources, has price/duration)
Tenant ──owns──▶ BusinessObject (schema-driven: lead, order, ticket, job, …)
Tenant ──owns──▶ AIEmployee ──uses──▶ Capability (via permissions)
Tenant ──owns──▶ Integration · PolicyRule · KnowledgeItem · MemoryEntry
Tenant ──owns──▶ Conversation ──contains──▶ Message (channel, direction)
Person ──books──▶ Booking (consumes Resource(s), references Offering, has window)
Booking ──may-be──▶ Payment
AIEmployee/Workflow/Human ──decides──▶ ActionExecution (audit)
ActionExecution ──may-trigger──▶ WorkflowInstance ──produces──▶ side effects
Everything ──emits──▶ EventOutbox
```

Key relationships: `Offering requires Resource` (graph edge), `Booking consumes Resource(s) + Offering
+ window`, `ActionExecution links AIEmployee → Capability → transition → side effects`, `Conversation
stitches Messages across channels under one Person`.

### §25.1 WorkItem (shared contract, not a new aggregate)

Tickets, cases, jobs, tasks, follow-ups, and lead-workflow steps all share a *shape*, not a table. They
remain **Level B business objects** (each with its own `schema_id`), but every work-item schema declares
a common **promoted-column contract**:

```text
status · priority · owner (person/agent/team) · customer · due_at · activity (last N events) · stage
```

This gives the dashboard, the attention queue, and the workflow engine a *uniform* way to find "what
needs attention" (`due_at` overdue, `priority` high, `owner` unassigned) **without** replacing the
specialized business object. A `Job` for home services and a `Ticket` for support differ in their JSONB
payload, but share the work-item columns so operations tooling is written once.

### §25.2 Customer relationship lifecycle (derived, separate from identity)

A `Person` has identity; a `Person ↔ Tenant` relationship has a **lifecycle**, derived from activity
(never a hand-maintained field, never a source of truth):

```text
UNKNOWN → LEAD → PROSPECT → CUSTOMER → (ACTIVE | AT_RISK | INACTIVE) → REACTIVATED
```

- **Separate from identity/trust** — it's a sales/retention *lens*, not an authorization input.
- **Derived** from events (first contact → LEAD; qualified → PROSPECT; first booking/order → CUSTOMER;
  no activity N days → INACTIVE; reactivated by a new event → REACTIVATED).
- **Powers** retention automation (AT_RISK → win-back workflow), prioritization (PROSPECT vs INACTIVE in
  the attention queue), and reporting — but **never** safety/policy.

### §25.3 BusinessGoal (deliberately NOT first-class in MVP/V2)

A `BusinessGoal` ("increase bookings", "reduce missed-call loss") is **not** a first-class aggregate. It
is a **derived metric + an optional workflow label**:

- The *measurement* (KPI) is a query over events/actions (bookings/day, missed-call conversion).
- The *pursuit* (a goal-driven workflow or agent objective) is a `Workflow`/`AIEmployee` configuration,
  not a new domain object.

**Rationale:** a first-class "goal" that can steer an agent is a subtle safety hazard — an agent
optimizing "more bookings" could pressure, over-claim, or bypass policy. Goals are therefore
**measured, never authoritative**: they inform *reports* and *operator dashboards*, and any
goal-seeking behavior is expressed as an ordinary workflow that goes through the same Decision →
Execution gate as everything else. **Goals never bypass safety/policy** (invariant #9/#10). Promote to a
real concept only if a concrete, safe use case (e.g., A/B experiment targeting) demands it at Scale.

## §26. Database design

- **Shared schema + RLS**, one cluster. `tenant_id` on every tenant table; RLS
  `tenant_id = current_setting('app.tenant_id')`. Not per-tenant DBs, not per-tenant schemas.
- **Tenant-aware indexes:** composite `(tenant_id, …)` leading, matching the RLS predicate for
  index-only scans.
- **Typed relational where invariants matter** (Level A): `tenants, locations, persons, resources,
  resource_types, resource_edges, offerings, bookings, conversations, messages, ai_employees,
  capabilities_config, action_executions, workflows, integrations, outbox_events, payments, usage`.
- **JSONB only where appropriate** (Level B): `business_objects(schema_id, fields JSONB, promoted
  columns…)` — validated against a schema, not a free-for-all.
- **pgvector** on the same cluster for `knowledge_items` embeddings (no separate vector DB).
- **Partitioning** (time) only for large append-only tables: `events`, `usage_records`, `messages`,
  `action_executions`. Hot tables (bookings, resources, offerings, persons) stay unpartitioned.
- **Exclusion/unique constraints** are the correctness layer (booking overlap, payment idempotency,
  external-id mappings unique per system).

**Do not:** giant EAV, everything-as-JSON, per-tenant DBs by default.

## §27. Event architecture

- **Postgres transactional outbox** is the single source of truth for events. State + outbox row commit
  atomically.
- **Redis** for hot-path pub/sub, slot-holds, rate limits, caching.
- **Workers** (arq) consume events idempotently (`processed_events` dedupe + `idempotency_key`).
- **Ordering per aggregate** (per booking/conversation/tenant), not global — avoids a
  distributed-consensus problem.
- **Retry / dead-letter / replay:** failed events marked `FAILED`, replayable by id; dead-letter table
  for exhausted retries.
- **Reconciliation is ONE subsystem, not several.** A single reconciler drives off `SideEffectReceipt`
  (§8) and covers *every* external effect — payment, calendar, message, connector — uniformly. It finds
  `DISPATCHED`/`OBSERVED_MISMATCH` rows, re-checks observed provider state, and either confirms
  (`OBSERVED_MATCH`), retries idempotently, or raises a human-reconcilable mismatch. Per-provider
  adapters supply only a `read_observed()` capability; the reconciliation loop is generic.
- **Workflows consume events** by durable subscription (`WHEN EventType` → instance), not ad-hoc polls.

## §42. Security-correct speculative execution

**Allowed (read-only):** speculative availability reads, speculative knowledge retrieval, speculative
entity lookup, speculative context/memory assembly.

**Forbidden (mutating):** speculative booking, refund, cancellation, message send, financial mutation.

**Stale-result validation:** every speculative *read* is a hint, never a commitment. Before the write
path runs, the Business Runtime re-validates against authoritative domain state (the scheduler's
exclusion constraint + slot-hold re-checks the actual availability at commit). A stale slot is rejected
by the DB constraint, not by trusting the earlier read. **The database is the final authority; the
speculative read only shortens perceived latency.**

## §43. Action compensation (sagas, only where needed)

Used **only** for long-running, multi-external flows where a single DB transaction can't cover the
external side effects:

```text
reserve → payment authorization → booking → notification
              (compensate ↑ on later failure)
```

- Each step is a compensatable action with a defined `undo` (authorization → void; booking → cancel;
  notification → supersede).
- The saga coordinator tracks step state (via `ActionExecution` + outbox); on failure it executes
  compensations in reverse order.
- **Do not use compensation where an ordinary transaction suffices** — single-aggregate domain state is
  always a DB transaction, never a saga.

## §44. Business-wide event model (canonical)

`CustomerCreated, LeadCreated, BookingCreated, BookingCancelled, OrderCreated, PaymentReceived,
TicketCreated, CallStarted, CallEnded, WorkflowStarted, WorkflowCompleted, ApprovalRequested,
ApprovalCompleted, HumanHandoff, MessageSent` — plus `*Updated` variants where consumers need deltas.

- **Versioned** (schema version on the event envelope), **replayable** (idempotent consumers), with
  `correlation_id`/`trace_id` linking the whole causal chain.
- Events are *facts* (immutable), never commands; consumers derive state from them.
