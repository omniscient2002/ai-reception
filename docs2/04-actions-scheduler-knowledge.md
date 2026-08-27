# 4. Action system, scheduling engine, knowledge

## §8. Universal action/tool system

Every action is a **capability instance** described by a mandatory descriptor:

```yaml
id: booking.book
target: resource:doctor/{id}
operation: book
parameters: { service_id, customer_id, start_at, duration }
prerequisites: [customer.identified, resource.available]
permissions: [booking.write]
risk: MEDIUM
reversibility: reversible      # reversible / partially / irreversible
confirmation: required         # customer must confirm before commit
approval: { policy: tenant_default, threshold: MEDIUM }
timeout_ms: 3000
retry: { max: 0 }              # do NOT auto-retry bookings
idempotency: { key: derived:tenant+resource+start_at }
audit: full_input_output
```

### Examples

| Action | risk | reversibility | confirmation | approval | idempotency |
|---|---|---|---|---|---|
| book appointment | MEDIUM | reversible | required | auto | resource+start |
| create lead | LOW | reversible | none | auto | dedupe on phone |
| send message | LOW | irreversible (sent) | none | auto (template gated) | message id |
| create order | MEDIUM | reversible | required | auto | order ref |
| issue refund | HIGH | irreversible | required | **human** | payment id |
| create support ticket | LOW | reversible | none | auto | external ref |
| create service job | MEDIUM | reversible | none | auto | job ref |

**Discovery:** the model doesn't "discover" tools by crawling — it receives a *compiled manifest*
(§3) with names, descriptions, JSON Schemas, plus few-shot examples from the tenant's template.
**The manifest is the only thing the model knows exists.** A model that can't see a tool can't call
it.

**Reversibility drives the approval tier** (irreversible + expensive → human) and the confirmation
requirement (irreversible → always double-confirm with the customer).

## §9. Resource + scheduling engine

This is the **crown jewel** — the most correctness-critical, hardest, most valuable piece. Get it
right once and every industry is free.

### Model

```text
ResourceType (doctor, chair, room, table, vehicle, technician, equipment…)
  ├─ capacity (e.g., table=seats, room=seats)
  └─ is_bookable, attributes (JSONB)

Resource (instance, per Location)
  ├─ availability_rules (working hours, breaks, holidays, leave, blackout, recurring patterns)
  ├─ external_calendar_ref (sync target, never authority)
  └─ serviceable_items (what this resource can deliver)

Booking (universal)
  ├─ resources: [resource_id, …]        # multi-resource
  ├─ window: tstzrange(start, end)
  ├─ status: HELD → CONFIRMED → CHECKED_IN → COMPLETED / CANCELLED / NO_SHOW
  ├─ buffer_before / buffer_after
  └─ conflict_rules
```

### Correctness layer (the "no double-booking" guarantee)

- **PostgreSQL exclusion constraint** per resource:
  `EXCLUDE USING gist (resource_id WITH =, window WITH &&)` — the DB *refuses* overlapping bookings
  even if the app has a bug.
- **Redis slot-holds** for the in-flight `HELD` state (reserved, not committed), with TTL, so two
  concurrent callers can't both hold the same slot.
- **One booking engine, every driver**: the AI, the dashboard, the widget, the workflow all call the
  same `booking.book()` — invariants live in exactly one place.

### Industry mapping (no code changes)

| Industry | Resource(s) | Capacity | Booking semantics |
|---|---|---|---|
| Dental | doctor + chair (multi-resource) | 1 | doctor & chair both free + buffer |
| Salon | stylist + chair | 1 | same pattern as dental |
| Restaurant | table | seats (e.g., 4) | party size ≤ capacity, turn-time buffer |
| Car rental | vehicle | 1 | multi-day window, prep/drop-off buffers |
| Home services | technician + time window | jobs/day | window = arrival window, travel buffer between jobs |

Multi-resource (doctor + chair) is just "a booking references N resources and must be free of
conflicts across *all* of them" — the exclusion constraint is per-resource, and `book()` checks all.
Time zones resolve to the Location's IANA zone at the DB layer (tenant-local day boundaries).

## §10. Business knowledge system (the "Business Brain")

### Ingestion

Structured data (hours, services, prices, staff, resources) → typed DB. Unstructured (websites,
PDFs, menus, price lists, policies, internal notes, FAQs, images) → extracted, chunked, embedded,
stored as `KnowledgeItem`s with `source_url`, `fetched_at`, `status`, `verified`.

### The routing decision — "where does the answer live?"

Most systems go wrong by RAG-ing everything. The rule:

| Question type | Source | Why |
|---|---|---|
| Live facts (availability, order status, balance, schedule) | **structured DB via deterministic capability** | authoritative + fresh; never RAG a database |
| Stable facts (price, hours, policy, address) | **Business Brain, curated structured fields first**, retrieval fallback | deterministic, citable, controllable |
| Free-text knowledge (FAQ, "does X cover Y", product details) | **retrieval** | the only genuinely unstructured case |
| "What did we discuss earlier" | **conversation/customer memory** | continuity, not world-knowledge |
| "What does my CRM say about them" | **external integration (sandboxed)** | live, tenant-scoped, real API |

**Retrieval is a fallback, not the spine.** Use **hybrid retrieval** — BM25 (keyword) fused with
vector (semantic), not vector-only; vector search is weak on names, codes, prices, and Hinglish
terms. **Every generated answer cites its source** and the system *prefers* the deterministic/
structured answer when available. **Do not vector-search for everything** — the deterministic API is
faster, cheaper, and can't hallucinate.
