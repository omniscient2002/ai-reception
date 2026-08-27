# Spine — Build Log, Decisions & War Stories

This documents the **implementation phase** of the V3 spine (`src/spine/`): what was built, in
what order, why each decision was made, and every real bug found and fixed along the way. The
design rationale lives in `docs2/v3/`; this file is the *engineering record* of turning that
design into tested code.

> The spine is the single, narrow write path of the platform:
> `Proposal → Decision (pure) → Execution (authoritative) → Domain → Postgres → Outbox → Audit → guarded reply`.
> The AI proposes; deterministic systems decide. The AI is a sensor and a mouth, never a hand.

---

## 1. What the spine is (in one paragraph)

A self-contained, AI-independent Python package that makes it *impossible* to double-book, to
commit a stale decision, to fabricate a "confirmed", or to cross a tenant boundary — even under
hostile timing, crashes, replay, malformed input, and direct SQL attack. Correctness comes from
**structure** (one mutation door, pure decision, DB constraints), not from discipline.

## 2. Why a separate package (the strangler-fig decision)

The repo already had a working voice prototype (`src/receptionist/`). Rather than throw it away
or bolt V3 onto its V2-shaped engine, the spine was built as an **isolated sibling package**
(`src/spine/`) on branch `feat/spine`:

- The prototype keeps running as the reference voice harness.
- The spine's dependency boundaries are enforced from line one (no contamination).
- The two can later be joined by routing the prototype's voice path through the spine.

## 3. Package structure

```
src/spine/
  domain/            pure rules: Booking, TimeWindow, errors, events, audit, AggregateRef,
                     ExecutionState/Outcome, IdempotencyIdentity   (imports nothing internal)
  capabilities/      atomic capabilities (data-only: names, permissions, risk, preconditions)
  ports/             Protocol interfaces: BookingRepository, SnapshotProvider, LLMProvider
  runtime/
    decision/        Proposal, StateSnapshot, ActorContext, Decision, DecisionEngine (pure)
    execution/       ClaimStore (lease+fencing), ExecutionEngine (authoritative writer)
  intelligence/      deterministic router + ConversationAgent (Proposal producer)
  application/       BookingService (identity → idempotency → snapshot → decide → execute → reply)
  infra/             models, repositories, claims, snapshot, rls, db  (SQLAlchemy/asyncpg only here)
```

**Dependency direction** (lint-enforced): `application → runtime/decision → capabilities → domain`;
`runtime/execution → domain, ports`; `infra → ports, domain`; `domain → nothing internal`;
`runtime/decision` performs **no I/O**.

## 4. Core invariants (non-negotiable)

1. AI/proposal input can never directly mutate state.
2. Only the Execution Engine mutates authoritative state.
3. Domain state transitions cannot be bypassed (`CONFIRMED` only via `confirm(code)`).
4. PostgreSQL is the final authority (exclusion + unique + version constraints).
5. No double-booking (DB-enforced, not app-enforced).
6. No stale decision can commit (snapshot expiry + version check + DB re-check).
7. Duplicate delivery → exactly one effect (at-least-once + idempotent + fencing).
8. No fabricated "confirmed" (the zero-fabrication gate).
9. State + outbox + audit commit atomically.
10. One execution owner at a time (DB-backed lease + fencing token).
11. Cross-tenant access is impossible (RLS, independent of app filtering).
12. Idempotency-key reuse with a different payload is rejected.
13. Redis is never the authority.

## 5. Build order & why (Steps 1–8)

| Step | What | Decision & rationale |
|---|---|---|
| 1 | Repo hygiene + scaffold | Branch `feat/spine`; isolated package; `import-linter` contracts + a structural `test_domain_is_pure` so boundaries are enforced from line one. |
| 2 | `Booking` aggregate (pure) | Immutable value object; `transition()`/`confirm()` return *new* copies with `version+1` (optimistic-concurrency token). `confirm(code)` is the **only** path to `CONFIRMED` — seeding the "never confirmed without a code" invariant. |
| 3 | Persistence | `EXCLUDE (resource_id =, window &&)` (no double-booking) + `(tenant_id, idempotency_key)` unique. The **DB re-encodes the domain rule independently** — two layers of correctness. |
| 4 | `SqlBookingRepository.insert()` | The **only door to mutation**. Maps domain↔ORM; relies on DB constraints, not app logic. |
| 5 | Decision Engine | Pure function `(Proposal, Snapshot, Context) → Decision`; 6 stages fail closed. Capability registry is **data-only** (precondition *names*, not functions) to avoid a `capabilities ↔ runtime/decision` circular import. |
| 6 | Execution Engine | `claim (lease+fencing) → stale check → transition → commit`. At-least-once + idempotent + ownership = exactly-once-in-effect. |
| 7 | Outbox + audit | Booking + outbox event + audit committed in **one transaction** (flush-then-commit). |
| 8 | End-to-end + gate | `BookingService.book()` + `authoritative_confirmation()` — "confirmed" only when a committed booking carries a code. |

**Why pure-domain-first:** the domain (Booking state machine, overlap) is unit-testable with zero
DB and zero AI. The AI runtime and DB are both *attached* to a proven core, never entangled with it.

## 6. Key decisions (decision → consequence)

| Decision | Consequence |
|---|---|
| Pure domain, no DB imports | Rules are testable instantly; DB can't leak into domain |
| DB as independent correctness layer | A buggy app still can't double-book |
| One mutation door (repository) | Idempotency/conflict handled in exactly one place |
| Decision (pure) vs Execution (authoritative) split | Decision is deterministic + replayable; Execution owns writes |
| **Idempotency wins over exclusion AND over version checks** | A replay returns the existing effect, never fails as "stale" or "conflict" |
| Server-derived identity *and* snapshot | A caller cannot inject permissions, trust, or a forged snapshot |
| DB-backed claims (Postgres authoritative, Redis never) | Fencing works across processes |
| FORCE RLS + dedicated `spine_app_user` role | Isolation holds even via raw SQL |
| Audit append-only via DB trigger | Audit evidence can't be tampered with |
| Deterministic fingerprint (SHA-256), not crypto | Decision identity/binding without appearance-only signatures |

## 7. Bugs found & fixed (the war stories)

These are the *real* defects — each with a regression test.

1. **`btree_gist` required** — UUID has no default GiST `=` operator class; the exclusion
   constraint needs the extension (the prototype already enabled it in migration 0001).
2. **Test snapshots at midnight** — fixed timestamps were instantly "expired" vs the real clock;
   tests anchor on `datetime.now(UTC)`.
3. **Idempotency vs exclusion precedence** — re-executing a decision violates *both* the unique
   key and the exclusion constraint, and Postgres reports them non-deterministically. Fix:
   **idempotency wins** — query the key first, only raise `SlotConflict` if the key is unseen.
4. **Test isolation** — the session-factory fixture didn't truncate between tests; global `count`
   assertions leaked rows.
5. **Port signature drift** — adding `outbox`/`action`/`expected_versions` to the repository
   broke unit-test fakes that didn't accept them.
6. **[Adversarial audit] Execution executed an unverified `Decision`** — a fake `DENIED`/wrong-capability
   decision bypassed the Decision Engine. Fix: `execute()` guards `disposition == AUTOMATIC` + capability.
7. **[Adversarial audit] Idempotency-key reuse with a *different* payload silently returned the
   wrong booking.** Fix: `_same_payload` check → `IdempotencyConflict`.
8. **[Adversarial audit] Missing/ill-typed arguments → raw `KeyError`.** Fix: `.get()` + type check → `InvalidArguments`.
9. **[Adversarial audit] Malformed input crashes** — unhashable capability id, non-dict arguments. Fix: hardened `resolve()` + argument validation.
10. **[Hardening] Replay of a versioned decision → `StaleDecision`** instead of idempotent return
    (version check ran before idempotency). Fix: idempotency fast-path pre-check first.
11. **[Hardening] `StateSnapshot` was caller-forgeable** — a hostile caller could disable staleness
    (`aggregate_versions=∅`, far-future expiry) and forge availability. Fix: server-side
    `SnapshotProvider` capture + service-level idempotency.
12. **[Hardening] Audit tampering** — audit integrity was app-enforced only. Fix: DB trigger making
    `spine_action_executions` append-only.
13. **[Concurrency] 1000-way burst** — a 300-connection pool exceeded Postgres `max_connections=100`
    (`TooManyConnectionsError`). Not a correctness bug (still exactly 1 winner), but a capacity
    finding; the test now asserts the real invariant (exactly one row) with a correctly-sized pool.

## 8. Hardening passes

- **Production-blocker pass** (4 gaps closed): ActorContext trust (identity vs derived context),
  Postgres RLS, DB-backed execution claims, generic aggregate-version validation.
- **Final hardening pass**: `AggregateRef` (typed versions), decision `fingerprint` + `decision_id`,
  `ExecutionState` machine, `ExecutionOutcome.UNKNOWN` + `SideEffectReceipt`, `IdempotencyIdentity`.

## 9. Test suite (300 tests)

| Layer | Coverage |
|---|---|
| unit | state machine, Decision Engine (pure), Execution Engine, authorization forgery, attacks, properties (Hypothesis), confirmation gate, execution contract |
| spine (DB) | exclusion/idempotency constraints, repository, concurrency (100/1000-way), claims (multi-worker), versions (stale/fresh/generic), RLS (raw SQL), security, end-to-end |
| mutation | 11/11 critical mutations detected (authorization, disposition guard, stale-version, fencing, idempotency, confirmation, transition, RLS, capability, outbox, audit) |

## 10. Remaining boundaries & accepted risks

1. `AuthenticatedIdentity.tenant_id` is verified at the API boundary (JWT/phone), not re-derived
   inside the spine — the documented, production-safe boundary (same as the prototype).
2. `ExecutionState`/`SideEffectReceipt` are *contract* only until a dispatcher + real external
   side effects exist (deliberately deferred).
3. `spine_bookings`/`spine_outbox_events` are not trigger-enforced append-only (bookings use
   status transitions; outbox needs status updates) — only `spine_action_executions` is.
4. Lease duration vs long-running actions needs heartbeat/renewal when external effects arrive.

## 11. Provider adapters (Phases 2a–2d)

Four provider adapters implement the generic `SideEffectHandler`/`EffectObserver` ports, each
declared by an operation-scoped `ProviderCapabilities` entry (`domain/effects.py`) and wired
through `RoutingEffectHandler`/`RoutingEffectObserver`:

| Provider | Effect | Idempotency | Reconciliation | async acceptance |
|---|---|---|---|---|
| Google Calendar (`google_calendar.py`) | `calendar.sync` | PARTIAL (client event id) | STRONG (fetch by id, effectKey match) | no |
| WhatsApp (`whatsapp.py`) | `whatsapp.send` | NONE | NONE (push-only) | yes |
| SES (`ses.py`) | `email.send` | NONE | PARTIAL (`GetMessageInsights`) | yes |
| Razorpay (`razorpay.py`) | `payment.request` | PARTIAL (`receipt`) | STRONG (fetch by id *or* receipt) | yes |

Razorpay is the high-risk one: the `receipt` is Razorpay's idempotency key (a duplicate create
is rejected → UNKNOWN → reconcile, never blind-success), reconciliation re-verifies the
**monetary invariants** (amount + currency; mismatch = DRIFT) plus an `effectKey` note for audit
tie-back, and an order is `DONE` only when the provider reports `status=paid` — never fabricated.

## 12. Integration-config materialization (Phase 2e)

Account binding is **server-derived**, never caller/payload-supplied. A tenant-owned
`spine_integration_configs` row (`tenant_id, provider → account_id, enabled`) is the authority.
During materialization the dispatcher resolves `ProviderAccountRef.account_id` from
`IntegrationConfigRepository.find(tenant_id, provider)` — keyed on the event's server-derived
tenant and the manifest's provider — and `EffectIntent.derive` no longer reads an `account_id`
from the payload. A missing, revoked, wrong-provider, or cross-tenant integration materializes
the effect as terminal `FAILED` (never dispatched). Credentials remain behind the
`CredentialResolver`, never in intents/payloads/results/errors.

## 13. What's next

1. **AI runtime** — the deterministic router + `LLMProvider` port + `ConversationAgent` (in progress)
   so text/speech becomes a `Proposal` into this already-proven spine.
2. **Outbox dispatcher + reaper** — consume the events, write `SideEffectReceipt`s, use the
   `ExecutionState` machine for recovery.
3. **Wire the voice prototype through the spine** (strangler-fig completion).
4. **Templates / channels / workflows** — horizontal expansion as data.

The current continuation state (phases done, frozen vs ready-to-freeze, and the exact next task)
lives in `docs/spine/HANDOFF.md` — that file is authoritative over this section.
