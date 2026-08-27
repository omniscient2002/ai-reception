# ADR-006 — Data-integrity layer: foreign keys + tenant-local booking day

> Status: accepted.

## Context
Invariant #5: DB constraints are the correctness layer. The schema declared no
`ForeignKey`/relationships (by design, to keep RLS mappings explicit); orphaned rows were
undetectable, and the cross-tenant or one-per-day uniqueness depended on application code. The
one-per-day rule was asserted by a PostgreSQL expression index hardcoding
`AT TIME ZONE 'Asia/Kolkata'`, which is wrong for a multi-tenant schema whose `tenants.timezone`
varies per tenant.

## Problem
Two integrity gaps: (1) no referential integrity for `tenant_id` (and booking-core links), so
orphans were possible; (2) the "one appointment per day" guarantee used a single hardcoded timezone,
so tenants in a different timezone got wrong day boundaries.

## Decision
1. Add foreign keys in phases. Phase 1 (migration 0010) adds `tenant_id → tenants.id` FKs across
   every tenant-scoped table plus the booking-core links (`appointments.customer_id/doctor_id/
   service_id`, hours/holidays/doctors/services/agents). Cross-union polymorphic ids and
   `security_events` nullable-subject rows are deferred (needs app-level cleanup first).
2. Denormalize the tenant-local day: `appointments.appointment_day` (`DATE NOT NULL`), derived
   at booking from `Tenant.timezone`. The unique index `appointments_one_per_day` keys on
   `(tenant_id, customer_id, doctor_id, appointment_day) WHERE active`; migration 0011 backfills
   existing rows via `tenants.timezone` and then enforces `NOT NULL`.

## Alternatives Considered
- Per-tenant partial expression indexes: unmaintainable (one index per timezone) and still requires
  a tenant-varying expression Postgres can't parameterize.
- Compute the day in the index via a `timezone`-typed column: Postgres unique indexes can't read a
  late-bound tz per row.
- Application-only uniqueness (status quo): rejected — fixing it in the DB is the correctness layer
  (invariant #5).

## Why This Decision
A stored, app-computed `appointment_day` is the only way to keep the one-per-day guarantee in the
constraint while honoring a per-tenant timezone; FKs make orphaned rows structurally impossible
rather than a code-review convention.

## Consequences
- Every `Appointment` insert must now supply `appointment_day` (app-computed because it is
  tenant-local). FK enforcement means seeds/migrations order parent rows first; tests truncate
  tenant tables in dependency order (already the case).

## Risks
- FK phase 1 does not yet cover polymorphic/random ids or `security_events`; tracked as remaining
  follow-up. Bad legacy data would fail the FK migration — phase 1 targets tables verified clean in
  dev.

## Verification
- `tests/db/test_constraints.py`: tenant FK + booking-core FK violations raise; one-per-day uses
  the tenant timezone (a New-York tenant booking two UTC days that are one local day raises
  `IntegrityError` on the second).
- Migrations 0010/0011 have down revisions; `alembic upgrade head`/downgrade exercised in seeding.
