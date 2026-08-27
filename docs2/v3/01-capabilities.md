# 01 — Capabilities, Action Lifecycle, Trust, Resource Graph, Scheduler, Offering

## §7. Universal capability system (packs + kill switches + action contract)

A capability is a **versioned, typed, declared operation** — the sole bridge between the AI's proposal
and the domain. The registry stays **~30–50 atomic capabilities**, not thousands.

### Hierarchy: Namespace → Pack → Atomic

```text
Capability Namespace (booking, sales, support, money, comm, …)
  └─ Capability Pack (a named bundle, e.g. "Appointment Pack", "Sales Pack", "Support Pack")
       └─ Atomic Capability (the authorization + execution boundary)
```

```text
Appointment Pack:  booking.create · booking.cancel · booking.reschedule · resource.availability
Sales Pack:        lead.create · lead.qualify · quote.create
Support Pack:      ticket.create · ticket.update · ticket.resolve
```

- **Packs** are *organizational* (enablement, UI, onboarding, template defaults). They carry **no**
  execution logic and are **not** an authorization boundary.
- **Atomic capabilities** are the actual boundary: they hold the schema, permissions, preconditions,
  risk, idempotency, compensation, and the handler. A tenant/AIEmployee enables *packs*; the manifest
  still resolves to *atomic* capabilities.
- **Generic verbs over typed targets** keep the count low: `entity.create(schema_id=lead)`,
  `booking.create(resource_type=table)` — not `create_lead`/`book_table`.

### The action contract (full descriptor)

```yaml
id: booking.create
namespace: booking
pack: appointment
version: 3
input_schema: { … }            # JSON Schema — the AI fills this
output_schema: { … }           # canonical result — the AI reads this
permissions: [booking.write]
prerequisites: [person.identified]      # state that must already be established
preconditions: [working_hours_open, no_conflict]   # predicates over current state
postconditions: [booking_confirmed]      # guarantee after a successful commit
risk: MEDIUM
monetary_impact: { estimate: service.price }
reversibility: reversible
confirmation: { mode: REQUIRED, provider: customer }   # NEVER | OPTIONAL | REQUIRED × customer|employee|system
approval: { policy: tenant_default }
idempotency: { strategy: derived, key: tenant+resource+start_at }
timeout_ms: 3000
retry: { max: 0 }
compensation: booking.cancel
freshness: { external_state: 30s }       # max age of any external state it depends on
consistency: serializable                # read/write isolation expectation
concurrency: { lock: resource_window }   # what the optimistic/exclusion lock covers
transaction_class: ATOMIC                # ATOMIC | IDEMPOTENT_EXTERNAL | SAGA | HUMAN_COMMIT
execution_mode: SYNC                     # SYNC | ASYNC | HYBRID (timing/ack of effects)
visibility: AI                           # AI | HUMAN | SYSTEM | INTERNAL | HIDDEN
audit: full_input_output
provenance: { owner_team, changelog }
kill_switch: ENABLED                     # ENABLED | DEGRADED | DISABLED (see below)
```

**Definitions (removing ambiguity):**

- **prerequisite** = another capability/state that must *already* hold (e.g. `person.identified`) — a
  *dependency on prior steps*.
- **precondition** = a *domain predicate* over the *current* state (`working_hours_open`,
  `no_conflict`) — evaluated by the Decision Engine just before decision.
- **postcondition** = a guarantee that must hold *after* a successful commit (asserted, and used by the
  eval/simulation harness).
- **compensation** = the `undo` capability for saga flows (§43); absent for single-transaction actions.
- **freshness** = the max acceptable age of external state the action depends on (a stale calendar read
  forces re-sync before a write).
- **consistency** = the isolation/consistency expectation the execution must honor (serializable for
  money/booking).
- **concurrency** = what the execution locks on (e.g., `resource_window`) to serialize conflicting writes.
- **transaction_class** = how the action is committed (below).
- **execution_mode** = the timing/acknowledgement model of side effects: `SYNC` (effect must complete
  before the turn acknowledges), `ASYNC` (outbox/worker completes it; the turn acknowledges immediately),
  `HYBRID` (DB commit is sync, external effect is async but the turn waits for a receipt). The realtime
  lane defaults to `HYBRID` for bookings and `ASYNC` for messages.
- **visibility** = who may see/use this capability in a manifest: `AI` (offered to the model), `HUMAN`
  (dashboard/staff only), `SYSTEM` (workflows/internal only), `INTERNAL` (used by other capabilities,
  never exposed), `HIDDEN` (deprecated/disabled from all surfaces).
- **idempotency is capability-specific** — there is **no** universal key formula. Each capability declares
  its own `strategy` (`derived`, `client_key`, `natural_key`) and its own `key` expression (e.g.,
  booking = `tenant+resource+start_at`; message = `provider_message_id`; payment = `idempotency_header`).
  The Execution Engine applies *that* capability's key, never a global one.

### Confirmation semantics (decoupled from authorization/approval)

```text
confirmation:
  mode:     NEVER | OPTIONAL | REQUIRED
  provider: customer | employee | system   # WHO confirms (when mode != NEVER)
```

- **NEVER** — no confirmation step (create internal task, create lead, log a note).
- **OPTIONAL** — confirm only when risk/ambiguity warrants (low-risk, reversible).
- **REQUIRED** — must obtain explicit confirmation before the proposal becomes an execution
  (booking, order, message send).

**Confirmation ≠ authorization ≠ approval.** Authorization = *may this actor do this?* Approval = *does
policy require a human sign-off?* Confirmation = *has the customer/staff explicitly assented?* They are
three independent gates, evaluated in that order.

| Example | confirmation |
|---|---|
| create internal task / note | NEVER |
| create lead | NEVER |
| book appointment | REQUIRED (customer) |
| reschedule/cancel | REQUIRED (customer) |
| large refund | HUMAN_APPROVAL (approval) — confirmation irrelevant |
| sensitive destructive action | PROHIBITED / HUMAN |

### Transaction classes

| Class | Meaning | Example | Compensation? |
|---|---|---|---|
| `ATOMIC` | single Postgres transaction, no external effect | booking.create, entity.create | no |
| `IDEMPOTENT_EXTERNAL` | DB commit + idempotent external call (same idempotency key) | payment.authorize, message.send | no (idempotent) |
| `SAGA` | multi-external, compensatable sequence | reserve→authorize→book→notify | **yes** |
| `HUMAN_COMMIT` | human must finalize before the domain transition commits | large refund, data deletion | via approval |

`transaction_class` (consistency) and `execution_mode` (acknowledgement timing) are **orthogonal axes**.
The safe combinations are a closed set — a coding agent must not invent new ones:

| `transaction_class` × `execution_mode` | `SYNC` | `ASYNC` | `HYBRID` |
|---|---|---|---|
| `ATOMIC` | ✅ (realtime booking) | ✅ (batch job) | — |
| `IDEMPOTENT_EXTERNAL` | ✅ (payment check) | ✅ (message send) | ✅ (booking + notification) |
| `SAGA` | ❌ (too slow for a turn) | ✅ (default) | ⚠️ (only if caller can hold) |
| `HUMAN_COMMIT` | ❌ (human latency) | ✅ (default) | ❌ |

Only fields with operational value exist: `transaction_class` selects the execution path; `execution_mode`
selects when the turn learns the result; `concurrency` selects the lock; `compensation` exists only for
`SAGA`/`HUMAN_COMMIT`.

### Discovery, versions, enablement, filtering, deprecation

- **Discovery:** the model receives a **compiled manifest** — the atomic capabilities it may use *in
  this Situation*, with names, schemas, and few-shot examples from the template.
- **Versions:** additive schema change → minor; breaking → major with `deprecated_alias`. Tenants pin
  versions; a capability's handler is code-owned and schema-versioned.
- **Enablement:** the manifest = `tenant ∩ employee ∩ channel ∩ Situation ∩ kill_switch != DISABLED`.
- **Channel filter:** voice can `booking.create`; email can only *link* to a booking.
- **Policy overlays:** policy attaches approvals, raises/lowers risk, or adds preconditions without
  changing the implementation.
- **Feature flags:** per-capability flags gate rollouts (on/off per tenant cohort).
- **Kill switches:** see below.
- **Deprecation:** hidden from new tenants, kept for pinned tenants, force-migrated on a schedule.

**The model receives only capabilities it can actually use right now.** This is the single strongest
anti-hallucination and anti-abuse lever.

### §7.1 Capability kill switches

Every atomic capability supports, at **global**, **tenant**, and **AIEmployee** scope:

```text
ENABLED   — normal
DEGRADED  — allowed but rate-limited / lower-risk mode / verbose logging / reduced authority
DISABLED  — not offered to the model; direct calls rejected (fail closed)
```

- **Auto-disable:** synthetic monitoring (§31) can flip a capability to `DISABLED` on a critical
  regression (zero-fabrication breach, unsafe action, tool failure storm).
- **Safe recovery:** `DISABLED → DEGRADED` (canary tenant, monitor green for N windows) → `ENABLED`.
  A capability is never auto-re-enabled straight to `ENABLED`; it must pass DEGRADED first. Re-enable is
  logged as an audited event.
- **Scope precedence:** global `DISABLED` overrides tenant `ENABLED`; an AIEmployee can only *reduce*
  (never *elevate*) its tenant's state.

## §8. Action lifecycle (refined state machine)

`ActionExecution` is the universal control/audit object. Its lifecycle replaces the single
"outcome" field with an explicit state machine:

```text
PROPOSED → NORMALIZED → DECIDED → APPROVED(?) → [CLAIMED → TRANSITIONED → COMMITTED
          → SIDE_EFFECTS → COMPLETED]        (the bracketed part = one ExecutionAttempt; may repeat)
          (any failure path → DENIED | FAILED | COMPENSATED | TIMED_OUT)
```

The `Decision` is immutable; the *execution* is a retryable sub-lifecycle. A single decision may drive
multiple `ExecutionAttempt`s (worker crash → reaper re-claims); attempts are fenced + idempotent, so
multiple attempts yield one effect.

| State | Meaning | Who advances it |
|---|---|---|
| `PROPOSED` | raw tool_call recorded (model + reason + confidence) | AI runtime |
| `NORMALIZED` | schema-validated, canonicalized, entities resolved | Execution Engine (normalizer) |
| `DECIDED` | Decision produced (disposition + reasons) | Decision Engine |
| `APPROVED` | human/auto approval satisfied (if required) | Approval sub-system |
| `CLAIMED` | an ExecutionClaim (lease) acquired; fencing token issued | Execution Engine |
| `TRANSITIONED` | domain transition validated (before→after snapshot) | domain |
| `COMMITTED` | state + outbox committed in one transaction | Execution Engine (UoW) |
| `SIDE_EFFECTS` | external effects dispatched (idempotent, retried) | workers |
| `COMPLETED` | all receipts confirmed | workers/reconciler |
| `DENIED / FAILED / COMPENSATED / TIMED_OUT` | terminal (non-success) | respective stage |

### Handling the hard cases

- **Duplicate proposals:** `idempotency_key` on `NORMALIZED` — a duplicate resolves to the existing
  `ActionExecution`, never re-executes.
- **Concurrent execution:** an `ExecutionClaim` is a **lease** with `owner_worker` + `lease_until` +
  `fencing_token`. Only the lease holder may transition/commit; a competing worker whose lease is
  fenced aborts. **This is what prevents two workers from performing the same irreversible external
  action.**
- **Shared lease primitive:** the `Lease { owner, lease_until, fencing_token }` is one primitive
  (`infrastructure/lease.py`) used by *both* the Execution Engine (action claims) and the workflow
  engine (workflow-instance claims, §19) — not two bespoke implementations.
- **Worker crash:** the lease expires (TTL); a reaper detects `CLAIMED` rows past `lease_until` and
  re-claims (only if `TRANSITIONED`/`COMMITTED` not reached, guarded by the fencing token).
- **Timeout:** `timeout_ms` bounds the whole action; expiry → `TIMED_OUT` → reconciliation.
- **Provider retry:** retries happen only on idempotent external operations, with the *same*
  idempotency key, so a retry is a no-op at the provider if the first attempt actually landed.
- **Stale approval / stale decision:** domain aggregates carry a `state_machine_version`; the
  `StateSnapshot` records the aggregate/resource versions the decision was based on. Execution re-checks
  those versions (and `Decision.validity.expires_at`) against current authoritative state before mutating.
  If state moved or the decision expired, it is **voided** and the Decision Engine re-runs against fresh
  state — a stale decision never mutates newer state.
- **Human approval:** `APPROVED` is reached only via the approval queue (§23); approvals expire.
- **Compensation:** a `COMPENSATED` terminal state is a *new* ActionExecution that references the
  original (immutability preserved).
- **Reconciliation:** a background job periodically compares `COMMITTED`/`SIDE_EFFECTS` rows against
  provider state (payment/calendar) and heals drift (see "Side effects & reconciliation" below).

### Side effects & reconciliation (SideEffectReceipt + desired-vs-observed)

Every external side effect records both what was *desired* and what the provider *observed*, so drift is
detectable and healable:

```text
SideEffectReceipt:
  side_effect_id, action_execution_id
  desired:  { capability, target, canonical_input, idempotency_key }
  observed: { provider_status, provider_id, observed_at, error }   # what the provider actually did
  state:    PENDING | DISPATCHED | OBSERVED_MATCH | OBSERVED_MISMATCH | FAILED
```

- **Dispatch** writes `desired` and goes to `DISPATCHED`; the provider's response (or a later lookup)
  fills `observed`.
- **Reconciliation** (periodic) finds `DISPATCHED`/`OBSERVED_MISMATCH` rows and either confirms
  (`OBSERVED_MATCH`), retries idempotently, or raises a human-reconcilable `OBSERVED_MISMATCH`.
- **Desired-vs-observed** is the mechanism behind "at-least-once delivery + idempotent effects": a
  duplicate delivery that already landed shows up as `OBSERVED_MATCH`, not a second effect.

### Replayability & auditability (unchanged, still true)

- Append-only; `NORMALIZED + capability_version + transition` is a deterministic function of state →
  re-runnable in a sandbox. Substrate for evals + forensics. Linked by `trace_id`; also the billing
  substrate.

## §9. Identity → Authentication → Trust → Authorization

These are four **separate** layers, each depending only on the previous one:

```text
contact point (phone / email / WhatsApp / web session / CRM id / org id)
  → candidate identities (matching rules; may be several)
  → evidence (OTP, prior verified interaction, staff-confirmed record, session JWT)
  → identity resolution (one Person or Organization)
  → authentication (verified by evidence — "who you are")
  → trust state (how much we can safely act for you — below)
  → authorization (what THIS actor, in THIS channel, may do)
```

**Trust state:**

```text
UNKNOWN · IDENTIFIED · VERIFIED · HIGH_RISK · HUMAN_ONLY
```

Trust is a **scoped, expiring, reason-bearing** assertion, not a global flag:

```text
trust: { level, evidence: [{type, source, observed_at}], scope, expires_at,
         reason, downgrade_rules: [...], elevation_rules: [...] }
```

- **Downgrade** is immediate and loud (fraud signal / dispute / repeated abuse → `HIGH_RISK`/`HUMAN_ONLY`);
  **elevation** is slow and evidence-gated (OTP, second factor).
- **Scope:** trust is scoped to this business/relationship, not a platform-global attribute.

| Trust | Personal info | Booking changes | Financial ops | Account changes |
|---|---|---|---|---|
| UNKNOWN | minimal | none (create lead only) | none | none |
| IDENTIFIED | basic | book/cancel own | none | none |
| VERIFIED | full | book/cancel/reschedule | conditional (approval) | with approval |
| HIGH_RISK | none extra | none | prohibited | prohibited |
| HUMAN_ONLY | — | — | — | everything → human |

**Phone number alone is insufficient for sensitive actions.** Trust is evidence-based (OTP, verified
prior interactions, staff-confirmed record, payment-method presence); `VERIFIED` requires a real second
factor.

## §10. Resource graph + scheduler

### The graph

```text
Location ──contains──▶ Room ──contains──▶ Equipment
Doctor   ──works_at──▶ Location
Offering ──requires──▶ Doctor · Chair          (multi-resource requirement)
Studio Session ──requires──▶ Photographer · Studio · Equipment
Home Service  ──requires──▶ Technician · ServiceArea · TimeWindow
Table    ──has_capacity──▶ seats
```

Model: `ResourceType` (person/room/table/vehicle/equipment/facility/location, with capacity) →
`Resource` (instance, availability rules, external calendar ref) → `ResourceEdge` (the graph) →
`Booking` (window `tstzrange`, status machine, buffers/travel, offering_id).

### First-class constraints

`Constraint` = a typed rule attached to a Resource/Offering: **capacity** (seats, parallel jobs),
**requires** (resource dependency), **contains** (nesting), **exclusivity** (can't overlap with type X),
**buffer** (before/after), **travel** (inter-job transit), **prerequisite** (must have Y first).
Constraint evaluation is a deterministic pass over the graph, before and at commit.

### The generic scheduler (detail)

- **Availability:** working hours (per resource/location, per day-of-week) · breaks · holidays · leave ·
  blackout windows · recurring rules (RRULE-style, bounded) · time zones (Location IANA).
- **Buffers/travel:** `buffer_before`/`buffer_after` per offering; `travel_time` between jobs for
  mobile resources.
- **Capacities:** a table seats 4, a technician has `jobs_per_day`.
- **Dependencies/multi-resource:** a booking references N resources; *all* must be free; the graph
  resolves `Offering requires Doctor` to a *specific* doctor.
- **External calendars:** read-only sync targets; the internal scheduler is **always** the authority.
- **Slot holds:** a `HELD` booking is a real DB row (not just a Redis key), so a hold is durable;
  Redis provides only the fast, TTL'd *lock* on the slot.
- **Waitlists:** a `Booking` in `WAITLISTED` status — a query, not a table.

### Correctness requirements (non-negotiable)

1. **DB-enforced overlap prevention** — exclusion constraint `EXCLUDE USING gist (resource_id WITH =,
   window WITH &&)`; the DB refuses overlap even if the app is buggy.
2. **Idempotent booking** — `idempotency_key` on `(tenant, resource, start_at)`; a duplicate
   `booking.create` returns the existing booking, never a second one.
3. **Stale speculative rejection** — a speculative availability read (§42) is a *hint*; the commit
   re-checks the constraint, so a stale slot is rejected at the DB.
4. **Transaction-safe commit** — booking + hold release + outbox event in one transaction.
5. **Redis is NOT the final authority** — Redis holds are a latency optimization; Postgres is the
   single source of truth. A lost Redis key degrades to a slower Postgres-backed check, never to a
   double-booking.

### Industry mapping (no code change)

Dental = doctor+chair (multi-resource); Salon = stylist+chair; Restaurant = table (capacity=seats) +
turn buffer; Car rental = vehicle + prep/drop-off buffers; Home services = technician + arrival window +
travel buffer.

## §11. Offering model

`Offering` = *what a business provides* — the schedulable, priceable atom.

```yaml
Offering:
  id, tenant_id, type: service | product | package | consultation | subscription | rental | reservation
  name, description, price, currency (or price_schedule)
  duration_minutes (or window)
  required_resources / optional_resources
  capacity (parallel seats / group size)
  prerequisites (customer requirements)
  location_restrictions
  lead_time, buffer_before, buffer_after
  workflow (reminder, follow-up)
  policies (cancellation, no-show, refund)
```

**Interactions:**

- **Resource graph** — `Offering requires ResourceType` → resolved to a *specific* Resource via the
  graph at booking time.
- **Scheduling** — Offering + Resource + window = `Booking`; the scheduler checks required resources
  against availability + constraints.
- **Orders/Payments/Quotes** — a `Quote`/`Order` (Level B) references an Offering; `Payment` references
  the Booking/Order; price comes from the Offering, not the model.
- **Workflows** — an Offering's `workflow` attaches lifecycle automation (reminder, no-show, follow-up).
