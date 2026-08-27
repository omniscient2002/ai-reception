# ADR-005 — Outbox delivery lifecycle (PENDING → DISPATCHED → DONE/FAILED)

> Status: accepted.

## Context
Invariant #6: state + outbox in one transaction; side effects async + idempotent. The outbox
(`outbox_events`) was written in the same transaction as the state change, but the delivery side
never moved rows to a terminal state: `DONE` was never written, `FAILED` didn't exist, and
redelivery after a crash was undefined. On redelivery a duplicate could run unless the handler is
idempotent; failed jobs disappeared silently.

## Problem
Without a terminal state and a retry/backoff schedule, the outbox either re-sends forever (no
claim) or drops failures silently (no dead-letter), and completed rows grow without bound.

## Decision
1. Row lifecycle `PENDING → DISPATCHED →` (`DONE` | `FAILED`). A claimed row is `DISPATCHED`
   with `attempts` incremented and `next_retry_at` scheduled by exponential backoff
   `min(2^attempts · 30s, 3600s)`.
2. `fetch_pending` selects `PENDING` plus retryable `DISPATCHED` rows whose
   `next_retry_at <= now`; delivery is claimed before the external send so a crash re-detects it.
3. After `MAX_DELIVERY_ATTEMPTS`, the row becomes `FAILED` (observable dead-letter) and an
   `outbox_failed` log is emitted — failures are never silently dropped.
4. Housekeeping deletes terminal `DONE`/`FAILED` rows after a window, plus stale `DISPATCHED`
   rows and aged `ProcessedEvent` rows, bounding table growth.

## Alternatives Considered
- At-least-once with no terminal state: rejected — unbounded growth and ambiguous redelivery.
- A separate `DEAD`/`DEAD_LETTER` status: rejected for the prototype; `FAILED` + structured
  log is the dead-letter signal, and the schema CHECK enumerates `PENDING/DISPATCHED/DONE/FAILED`
  only.

## Why This Decision
A claimed `DISPATCHED` state gives crash-safe redelivery; backoff bounds retry pressure; a
terminal `FAILED` preserves the failure for operators instead of dropping it; housekeeping keeps
the table flat.

## Consequences
- Redelivery is at-least-once, so handlers must stay idempotent (idempotency keys / dedupe). `DONE`
  rows are retained for the housekeeping window, then removed.

## Risks
- `DISPATCHED` rows left by a hard crash wait out their `next_retry_at` before retry — mitigated
  by the stale-`DISPATCHED` housekeeping reclaim.

## Verification
- `tests/unit/test_outbox.py`: `fetch_pending` returns PENDING + due DISPATCHED only;
  `mark_dispatched` increments attempts + schedules backoff; terminal transitions + `FAILED` log;
  housekeeping removes DONE/FAILED + stale DISPATCHED.
- Storage-layer integration test (outbox + domain in one transaction).
