# 10. Domain Architecture · 11. Scheduling Engine (incl. Anti-Double-Booking)

---

## 10. Domain Architecture

### 10.1 Modules (bounded contexts inside the modular monolith)

| Module | Aggregates | Invariants it alone enforces |
|---|---|---|
| `domain/tenancy` | Tenant, Business, Location, PhoneNumber, Membership | tenant active/suspended; number uniqueness |
| `domain/scheduling` | Doctor(Resource), Service, WorkingHours, Break, Holiday, Leave, Slot | duration/buffer rules; schedule validity windows |
| `domain/appointments` | Appointment, AppointmentEvent | no overlap (with DB), status transitions, cancellation window |
| `domain/customers` | Customer, CustomerNote | phone normalization/uniqueness per tenant |
| `domain/conversations` | Conversation, Call, CallEvent | call state machine legality |
| `domain/policy` | AgentPolicy, ToolPermission | published-version immutability |
| `domain/billing` | Subscription, UsageRecord, Invoice | plan limits; ledger immutability |
| `domain/integrations` | Integration, CalendarConnection, ExternalResourceMapping | one connection per provider per tenant |
| `domain/events` | DomainEvent, OutboxEvent | append-only |
| `domain/audit` | AuditLog, SecurityEvent | append-only, tenant-scoped |

Rules of the game:
- Domain objects are plain Pydantic/dataclasses. **No SQLAlchemy models in `domain/`** —
  ORM entities live in `infrastructure/db/`, mappers translate. (Tradeoff: some mapping
  boilerplate; payoff: domain testable in microseconds, zero infra coupling.)
- Domain raises typed `DomainError`s (`SlotConflict`, `OutsideWorkingHours`,
  `CancellationWindowExpired`…). Application layer maps them to `ToolResult`/`APIError`.
- Domain never calls ports directly; the **application layer** injects port
  implementations into use-case services (e.g., `BookingService(booking_repo, calendar_port)`).
- Repositories are ports too: `AppointmentRepository` defined in `ports/repositories.py`,
  implemented in `infrastructure/db/`.

### 10.2 Application layer services (use cases)

`BookingService.book/reschedule/cancel`, `AvailabilityService.search`,
`CallService.start/end`, `ToolExecutionService.execute`, `PolicyService.publish`,
`BillingService.record_usage`, `IntegrationService.connect_calendar`. Each public method:
loads context → authorizes → runs domain logic → **one DB transaction** → writes outbox
rows in the same transaction → returns DTO. No service calls another service's internals;
shared logic goes to domain.

---

## 11. Scheduling Engine

**Our scheduler is canonical.** Google/Microsoft calendars are downstream sync targets and
*optional conflict sources* — never the booking authority.

### 11.1 Concepts

- **Resource**: a bookable entity — doctor, chair, room. MVP: doctor. Model supports
  multi-resource booking later (`appointment_resources` join) without schema change.
- **Service**: `duration_min`, `buffer_before_min`, `buffer_after_min`, `price_paise`,
  `allow_online_booking`, `max_per_day`…
- **WorkingHours**: per resource, per location, weekday rules + effective date ranges.
- **Breaks/Holidays/Leave**: holidays at location level; leave at resource level with
  approval status. All are *blocking intervals* in slot computation.
- **Policies** (per tenant, versioned): min booking notice, max advance booking days,
  cancellation window (e.g., ≥ 4 h before), no-show rules, slot granularity (15 min),
  overbooking allowance (default 0).

### 11.2 Slot computation (pure function → trivially testable)

```python
def compute_slots(resource, service, day, tz, now, blocks, existing) -> list[Slot]:
    """Inputs: working-hours windows for `day`, service duration+buffers,
    blocking intervals (breaks/holidays/leave/external-busy), existing
    appointments (with buffers). Output: candidate start times.
    Pure: no I/O, no clock reads (now injected). Property-tested with hypothesis."""
    windows  = subtract(working_windows(day), blocks)
    occupied = [a.interval.expand(buffers) for a in existing]
    free     = subtract_all(windows, occupied)
    starts   = align(free, granularity=service.slot_granularity or policy.granularity)
    return [s for s in starts
            if s + service.duration in free
            and s >= now + policy.min_notice
            and s <= now + policy.max_advance]
```

Availability search runs this across days/resources, ranks (caller preference → earliest
→ load-balance across doctors), and returns 2–3 options.

### 11.3 Timezone handling (India-first, future-proof)

- **Store everything in UTC** (`timestamptz`). Display in the tenant's IANA zone
  (`Asia/Kolkata` default, stored per location — hotels chains may span zones later).
- Working hours stored as **wall-clock rules + IANA zone**, never as UTC offsets —
  survives DST if we ever operate outside India (India has no DST, but the model must
  not bake that in).
- Caller's "kal" resolution: engine resolves relative dates **server-side** against the
  clinic's zone at call time, injects concrete ISO dates into context — the LLM never
  does date math. Ambiguity ("this Saturday" said on Saturday) → policy: next Saturday,
  and the agent confirms explicitly ("is Saturday 23rd okay?").

### 11.4 Anti-double-booking — the core guarantee

Scenario: 100 concurrent calls target Dr. Mehta, tomorrow 10:00, 30-min cleaning.

**Layered defense (each layer assumes the ones above fail):**

1. **Redis slot-hold (advisory, UX layer).** `check_availability` issues
   `SET hold:{tenant}:{doctor}:{start} {token} NX EX 120`. 99 callers get "slot
   tentatively taken" and are offered alternatives immediately. *This is optimization,
   not correctness.*
2. **PostgreSQL exclusion constraint (correctness layer).** The real guarantee:

```sql
CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE appointments
  ADD COLUMN slot tstzrange NOT NULL,           -- [start, end+buffer_after)
  ADD COLUMN active boolean GENERATED ALWAYS AS
    (status IN ('PENDING_HOLD','CONFIRMED')) STORED;

ALTER TABLE appointments
  ADD CONSTRAINT no_double_booking EXCLUDE USING gist (
    tenant_id WITH =,
    doctor_id WITH =,
    slot WITH &&
  ) WHERE (active);
```

   Two concurrent inserts for overlapping ranges on the same doctor → exactly one
   commits; the other gets `23P01 exclusion_violation` → mapped to `SlotConflict` →
   `ToolResult(CONFLICT, alternatives=[...])`. **Works even if Redis is down, even if
   the app has bugs, even under READ COMMITTED.** No "check then insert" race possible.
3. **Transaction shape (READ COMMITTED + constraint, not SERIALIZABLE).** Booking tx:

```sql
BEGIN;
  -- validate references tenant-scoped (service, doctor, customer upsert)
  INSERT INTO appointments (...) VALUES (...);         -- may raise 23P01
  INSERT INTO appointment_events (...);
  INSERT INTO outbox_events (type='AppointmentBooked', ...);
COMMIT;
```

   Rationale: SERIALIZABLE would also work but costs predicate-lock retries under load;
   the exclusion constraint gives the same guarantee for *this specific invariant* with
   better throughput and a precise error. We use SERIALIZABLE only for ledger-adjacent
   billing ops where phantom reads matter.
4. **Advisory locks where constraint can't express the rule.** E.g., "max 6 appointments
   per doctor per day": `SELECT pg_advisory_xact_lock(hashtext(tenant||doctor||day))`
   then count check inside the tx. Deterministic lock key → no deadlocks (lock ordering:
   always advisory → rows).
5. **Idempotency (retry layer).** `book_appointment` idempotency key =
   `hash(call_id, tool_name, doctor_id, start_at)` with unique index on
   `tool_executions(tenant_id, idempotency_key)`. Provider retries, double webhooks, and
   LLM duplicate emissions return the **original committed result** — never a second row.
6. **Customer-level duplicate guard (business rule).** Unique partial index:
   `UNIQUE(tenant_id, customer_id, doctor_id, date(start_at)) WHERE active` —
   same patient can't hold two active slots with the same doctor on one day (toggleable
   per tenant policy).

**Concurrency test that proves it:** `13-testing` §load: 100 parallel booking requests,
same slot → assert exactly 1 `CONFIRMED`, 99 `CONFLICT`, 0 duplicates in DB, 0 hung txs.

### 11.5 Reschedule & cancel

- **Reschedule** = transactionally: mark old `RESCHEDULED` → insert new (steps above) →
  outbox `AppointmentRescheduled`. Exclusion constraint protects the new slot; old slot
  frees only after commit (its row stays `active=false` only via status flip — actually
  `RESCHEDULED` ∉ active set, so freed at commit).
- **Cancel** enforces policy window (`now ≤ start_at − cancellation_window`) else
  `CancellationWindowExpired` → agent explains policy, offers human transfer. Refund
  logic (if prepaid later) hooks via domain event, never inline.
- **No-show** marked by staff (dashboard) or scheduled job post-appointment; feeds
  customer reliability score → tenant policy may require phone confirmation for repeat
  no-showers.

### 11.6 External calendar conflict policy

Each `calendar_connections` row has `conflict_mode`:

| Mode | Meaning | When external busy blocks a booking |
|---|---|---|
| `ENFORCED` (default for doctors who live in Google Calendar) | External busy events are fetched (cached 5 min, refreshed by webhooks) and included as `blocks` in `compute_slots` | Yes — prevents booking over doctor's personal commitments |
| `ADVISORY` | Booking proceeds; conflict flagged to dashboard | Never blocks; reconciler lists collisions |
| `IGNORE` (default when calendar is purely a sink) | We only push events out | Never |

**Sync races handled:** external event created *after* our booking lands → Google webhook
→ `calendar_syncs.status=CONFLICT` → reconciliation job + dashboard alert + optional
auto-suggest new slot to staff. Our booking stays authoritative; the *human* decides —
auto-cancelling a patient because a calendar changed is a business decision the tenant
configures (default: never auto-cancel).

**Reconciliation:** nightly job diffs our `CONFIRMED` appointments vs provider events for
drift (missing/duplicated/mismatched times), repairs automatically where safe, reports
otherwise. Sync state per appointment: `PENDING → SYNCED | CONFLICT | FAILED_RETRYING → DLQ`.

### 11.7 What the scheduler deliberately does NOT do (MVP)

Group appointments/classes, waitlists with auto-fill, equipment/room multi-resource
transactions, recurring appointments, smart no-show prediction. All are designed-for
(schema won't block them) but not built (see `16-mvp-roadmap.md`).
