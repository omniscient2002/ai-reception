---
name: database-engineering
description: Inspect and safely evolve schema, migrations, indexes, constraints, transactions, and data lifecycle with rollback and migration-safety analysis
whenToUse: For any schema, migration, query-pattern, or data-retention change
---

# Database Engineering

## Purpose
Keep Postgres the single source of truth while making migrations safe, backward-compatible, and
reversible.

## When to use
- New models/migrations, index changes, query changes, or data lifecycle decisions.

## Required inspection
- `db/migrations/versions/*` (revisions 0001–0009+) and `src/receptionist/infrastructure/db/models.py`.
- `src/receptionist/infrastructure/db/{engine,repositories,mappers}.py`.
- RLS setup (`app_user` role, `tenant_id` GUC) and the exclusion/unique constraints.

## Procedure
1. For every change: migration safety, backward compatibility, rollback, performance, concurrency,
  data integrity, privacy.
2. Keep `tenant_id`-leading indexes and RLS on every tenant table.
3. Add referential integrity deliberately; note the schema currently has no foreign keys (a
  documented P1), so new FKs must be introduced with a backfill plan.

## AI Reception-specific considerations
- The correctness layer is DB constraints: `no_double_booking` exclusion +
  `appointments_one_per_day` unique index.
- The one-per-day index hardcodes `Asia/Kolkata`; prefer tenant timezone before extending it.
- Destructive migrations (drop/truncate/irreversible) need explicit approval.

## Expected outputs
- Migration (up/down), model diff, and a migration-safety analysis.

## Failure handling
- Never run a destructive migration without explicit approval; always have a rollback path.

## Rules
- Alembic down-revisions required; no hand-edited DB state.

## Evidence requirements
- Migrations applied and verified (`make migrate`, tests) with results reported.