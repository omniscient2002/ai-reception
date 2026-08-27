# 1. Product definition, principles, capabilities, templates

## §1. Product definition — first-class vs generic vs derived

Three buckets. *First-class* = has its own invariants, lifecycle, and code. *Schema-driven entity* =
JSON-Schema-validated JSONB row, no per-type code. *Derived* = computed, not stored.

### First-class domain concepts (typed core, real invariants)

| Concept | Why it must be first-class |
|---|---|
| **Tenant** | account + billing + isolation boundary |
| **Location** | timezone, address, operating scope; schedules hang off it |
| **Person** | unified identity across channels (customer/staff/contact are *roles*, not tables) |
| **Resource** + **ResourceType** | the universal scheduling target (doctor, stylist, table, vehicle, technician) |
| **Booking** | the universal "thing occupying a time slot", with status state machine |
| **Conversation** + **Message/Call** | unified thread across channels |
| **Capability** (definition) + **ActionExecution** | the action system + its audit log |
| **AIEmployee** | the agent (identity, role, permissions, persona) |
| **Workflow** + **WorkflowInstance** | durable automation |
| **KnowledgeItem** | the Business Brain |
| **MemoryEntry** | the four scopes of memory |
| **PolicyRule** | risk/approval/consent rules |
| **Integration** | a connection to an external system |
| **EventOutbox** | durable event spine |
| **Payment** | money moves are too important to be a JSON row |

### Generic, schema-driven entities (zero per-type code)

Lead, Opportunity, Quote, Order, Ticket, Case, Job, Task, Invoice, Subscription,
Product/Service/Package/Membership, Article, Note — all the same thing: a typed, validated record
with a schema id and a lifecycle driven by *workflow*.

```text
Entity = (tenant_id, schema_id, external_refs, fields JSONB, stage, status, timestamps)
```

"Order" ≠ "Lead" ≠ "Ticket" differ only by schema + the workflow attached. This is **not** EAV —
it's a single typed-JSON column validated against a registered schema, plus a handful of indexed,
promoted columns (`stage`, `status`, `due_at`, `assigned_to`, `amount`, `reference`) so queries and
dashboards stay fast. You get an entity system *plus* universally-indexed columns; you do **not**
get a 10-table JOIN across `entity_attribute` rows.

### Represented differently (derived, not stored)

- **Appointments / Reservations** → a `Booking` with `booking_type` + a `resource` reference.
- **Waitlists** → a `Booking` in `status=WAITLISTED` (a query, not a table).
- **Calls/Messages** → subtypes of `Message` (channel + direction + media), under `Conversation`.
- **Subscriptions (customer-facing)** → an `Entity` type (distinct from platform billing).
- **Roles/Permissions** → RBAC, not entities.

**Why this matters:** the moment "appointment", "reservation", and "job" are three tables, you've
forked the scheduler. One `Resource` + `Booking` engine serves a dentist, a restaurant, and a
car-rental agency with the same code.

## §2. Core architectural principle — refined

> The AI proposes; deterministic systems decide. The LLM never mutates business state.

Correct as a *necessary* condition but incomplete. Full model: **"the LLM is a sensor and a mouth,
never a hand."**

```text
AI decision (structured tool_call + stated reason + confidence)
  → capability resolution (is this a real, enabled capability?)
  → identity/tenant resolution (server-derived — NEVER from the AI's input)
  → authorization (which AIEmployee, what permission, on whose behalf)
  → policy evaluation (risk tier, approval requirements, business rules)
  → idempotency check (dedupe by action key)
  → domain logic (state machine validates the *transition*, not just the call)
  → transaction (business state + outbox event committed atomically)
  → event
  → side effects (async, idempotent, retried)
```

Five improvements over the naive version:

1. **The LLM emits intents, not authority.** The model doesn't choose *whether* something is
   allowed — it only proposes a tool call. The capability registry is the authority.
2. **Reads are gated too.** Prompt injection can exfiltrate via reads as easily as writes. The LLM
   gets a *permission-scoped tool surface* for reads as well — no arbitrary URLs, no raw SQL, no
   "call any API" tool.
3. **Add a risk/approval tier** between "allowed" and "blocked" (§16). Not every action is binary —
   some need a human.
4. **State transitions, not just calls.** The domain state machine decides whether
   `CONFIRMED → CANCELLED` is legal. The AI can propose "cancel", but it can't cancel a completed
   appointment; the transition table rejects it. This makes correctness a *system* property, not a
   *prompt* property.
5. **Every action carries provenance for free.** The AI's `tool_call` is stored *with* the resulting
   `ActionExecution`, so you can replay "why did the system book this?" for evals and audits.

**One challenge to "determinism":** business *rules* evolve and are best tenant-editable. So:
**state = hard code + constraints (deterministic); policy = data (tenant-configurable).** Keep them
in different places so you can change policy without deploying.

## §3. Universal business capability model

### Capability representation

A capability is a **versioned, typed, declared operation** — a unit of "what the platform can do":

```yaml
id: booking.book_resource
namespace: booking
version: 3
input_schema: { … }        # JSON Schema — the AI fills this
output_schema: { … }       # canonical result — the AI reads this
risk: MEDIUM               # LOW/MEDIUM/HIGH/CRITICAL
side_effects: true
requires_approval: { … }   # conditional policy reference
permissions: [booking.write]
prerequisites: [customer.identify]
idempotency_key_strategy: derived
timeout_ms: 3000
retry_policy: { max: 0 }   # booking is NOT auto-retried
confirmation: true         # needs explicit customer confirmation before commit
```

The **registry is code** (typed handlers in `application/`), but the **manifest is data** that
tenants can enable/disable/configure. The capability *implementation* is a first-class,
independently-testable function — `book_resource(input) -> BookingResult`, with the same signature
whether invoked by the AI or the dashboard API. **One implementation, many drivers.**

### Lifecycle & versioning

- **Code-owned, schema-versioned.** `v1 → v2` is an explicit migration with a `deprecated_alias`.
- **Tenant pins versions.** Capability *behavior* is uniform across industries; what differs is
  *configuration* and *policy bindings*.
- **Authorization:** every capability carries required permissions; an `AIEmployee` has a permission
  set; the intersection determines what tools it sees *this call*.
- **Exposure to the AI:** a **compiled tool manifest** is built per-call from:
  (tenant-enabled capabilities) ∩ (AIEmployee permissions) ∩ (channel capabilities) ∩ (context budget).
  The model only ever sees the tools it's allowed to use *right now*. **Don't give the model a tool
  it can't use** — the single most effective anti-hallucination and anti-abuse lever.
- **Audit:** every execution writes an `ActionExecution` row (who, what capability+version, input,
  output, decision, risk, approvals, latency, outcome). This is the eval + audit + billing substrate.

### Preventing industry forks

Generic primitives are small and orthogonal:

```text
identity:   customer.identify, customer.create, customer.find
resource:   resource.list, resource.availability, booking.book, booking.reschedule,
            booking.cancel, booking.waitlist
entity:     entity.create, entity.update, entity.find, entity.transition_stage
knowledge:  knowledge.answer_faq, knowledge.search
comm:       message.send (per channel), call.make
money:      payment.request, payment.status, payment.refund
people:     human.escalate, task.create
integration: integration.call (sandboxed), workflow.trigger
```

A dentist "books an appointment" and a car-rental agency "creates a reservation" are both
`booking.book` with different `ResourceType`s and schema. Industry lives entirely in templates (§4).
If a new industry needs a genuinely new *operation*, add one capability — because the primitive
didn't exist, not because it's "dental".

## §4. Industry template system

**A template is a versioned, composable bundle of data. Zero code.**

```yaml
template: dental
version: 4
resources: [doctor, chair, operatory]       # operatory = alias of room
entity_schemas: [lead, patient_record, treatment_plan, insurance]
capabilities:
  enabled: [booking.book, booking.reschedule, booking.cancel, customer.create, knowledge.answer_faq]
  config: { booking.booking_type: appointment, default_buffer: 15m }
terminology: { appointment: "visit", service: "treatment", staff: "dentist" }   # i18n'd
knowledge: { seed_faqs: […], categories: [treatments, insurance, hygiene, billing] }
workflows: [missed_call, appointment_reminder, waitlist_fill, reactivation]
policies: { risk_overrides: { refund: HIGH }, escalation: { "billing dispute": human } }
persona: { tone: "warm-professional", languages: [en-IN, hi] }
eval_scenarios: [ … ]
onboarding: { questions: […], website_extractors: [services, doctors, hours, insurance] }
```

### Layering (merge order, later wins)

```text
platform core (capabilities, scheduler, engine)
  → template defaults (dental v4)
    → tenant overrides (Dr. Sharma's clinic)
      → AIEmployee overrides (this specific receptionist agent)
```

Templates are versioned packages (like a Helm chart / npm package): updates can be rolled out,
previewed, and reverted per tenant. **Critical invariant:** a template may only set *data* — entity
schemas, capability config, policy thresholds, terminology, knowledge, workflow definitions, persona,
evals. It may **never** define a new capability implementation or branch application logic. If your
template "needs code", you've found a missing generic capability — add it to the platform, not the
template.

### Template inventory (examples)

Dental · Medical administration · Salon · Restaurant · Hotel · Real estate · Home services ·
Automotive · Legal · Accounting · Education · Retail · Generic.
