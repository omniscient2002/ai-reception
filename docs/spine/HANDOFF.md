# Continuation Handoff — AI Front Office Spine (branch `feat/spine`)

## Architecture (current)
Hexagonal modular monolith. Two frozen halves, plus AI scaffolding:

```
Proposal → Decision (pure) → Execution (authoritative) → Domain → Postgres → Outbox → Audit → guarded reply   [booking spine]
OutboxEvent → IntegrationConfig (tenant-owned) → EffectIntent → EffectAttempt → SideEffectHandler → Provider Adapter → EffectResult → Receipt/Reconciliation  [side effects]
text → ConversationAgent → typed Proposal → (the booking spine)   [AI scaffolding, fake LLM]
```

Dependency direction (lint-enforced): `domain` imports nothing internal; `runtime/decision` is pure; `runtime/execution` is the only writer; adapters import only ports + vendor HTTP; `composition.py` wires.

## Completed phases & status
- **Spine (booking)** — FROZEN. Booking aggregate, Decision/Execution engines, Postgres RLS + exclusion + idempotency + version constraints, outbox + audit, zero-fabrication confirmation gate, server-derived identity (`AuthenticatedIdentity`) + snapshot (`SnapshotProvider`).
- **Phase 1 (effect machinery)** — FROZEN. Dispatcher, reconciler, reaper, `EffectState`/`EffectAttempt` (append-only), DB-backed claims/fencing, bounded reconciliation + escalation. Reaper rule: lease expiry → reconciliation, never blind retry.
- **AI runtime scaffolding** — DONE (not frozen; fake LLM only). `ports/llm.py`, deterministic 5-path `intelligence/router.py`, `ConversationAgent` + `normalize.py` (JSON→typed args).
- **Phase 2a Google Calendar** — FROZEN. Circuit breaker (scoped `provider:tenant:account:operation`) + `ProviderAccountRef`/`CredentialResolver` + drift detection (effectKey + resourceId).
- **Phase 2b WhatsApp** — READY TO FREEZE. `ACCEPTED`→`PENDING_EXTERNAL`; no idempotency, no pull reconciliation → ambiguous → escalate.
- **Phase 2c SES** — READY TO FREEZE. Partial pull reconciliation via `GetMessageInsights`; delivery polling with preserved backoff.
- **Phase 2d Razorpay** — READY TO FREEZE. `receipt` idempotency (PARTIAL), strong reconciliation (fetch order by id *or* receipt — client-derived lookup), monetary invariants (amount+currency re-verified, mismatch = DRIFT), `effectKey` note for audit tie-back, `ACCEPTED` on create (order ≠ money moved), `DONE` only when the provider reports `status=paid`.
- **Phase 2e Integration-config materialization** — READY TO FREEZE. Tenant-owned `spine_integration_configs` (RLS-scoped, unique `(tenant_id, provider)`); `IntegrationConfig`/`IntegrationConfigRepository` port; materialization resolves `ProviderAccountRef.account_id` server-side (keyed on the event's tenant + the manifest's provider) and **never** reads an `account_id` from the effect payload or `EffectIntent`. Missing/revoked/wrong-provider/cross-tenant config → terminal FAILED, never dispatched. `EffectIntent.derive` no longer accepts a payload-derived account id.
- **Phase 3 Webhook resolution** — READY FOR RED-TEAM. Durable `spine_webhook_inbox` (RLS, unique `(provider, account_id, event_id)`) + generic `WebhookProcessor` (verify → persist → dedupe → claim → normalize → correlate → ownership → monotonic `settle_external` → mark processed). Providers: WhatsApp (`X-Hub-Signature-256`, `delivered`/`read`→SUCCESS, `failed`→FAILED) and Razorpay (`X-Razorpay-Signature`, `payment.captured`→SUCCESS with amount/currency/effectKey re-verified, `payment.failed`→FAILED, refunds read-only). SES keeps the pull path (no SNS).

## Key invariants (do not violate)
1. AI never mutates state; only Execution writes authoritative state.
2. Postgres authoritative; Redis never.
3. No double-booking; no stale decision commits; duplicate delivery = one effect.
4. No fabricated "confirmed"/"delivered" (confirmation gate + `ACCEPTED≠SUCCEEDED`).
5. UNKNOWN is never blindly retried; reconciliation is the only resolver; lease expiry ≠ "effect didn't happen".
6. Credentials never in domain objects/`EffectResult`/logs/errors; tenant/account isolation via `ProviderAccountRef` + resolver.
7. Providers are replaceable adapters behind `ports/`; generic dispatcher/reconciler are provider-agnostic.

## Provider adapters (`src/spine/adapters/effects/`)
- `google_calendar.py` — idempotency PARTIAL, reconciliation STRONG (client event id + extended-property match).
- `whatsapp.py` — idempotency NONE, reconciliation NONE (push-only), async acceptance.
- `ses.py` — idempotency NONE, reconciliation PARTIAL (`GetMessageInsights`, MessageId-keyed), async acceptance.
- `razorpay.py` — idempotency PARTIAL (`receipt`), reconciliation STRONG (fetch by id or receipt), monetary invariants, async acceptance.
- `router.py` — routes by `intent.provider`.
- Capability declarations: `domain/effects.py::PROVIDER_CAPABILITIES` (operation-scoped).

## Generic spine contracts (reuse, don't redesign)
- `ports/effects.py`: `SideEffectHandler.handle(intent)→EffectResult`; `EffectObserver.read_observed(intent, provider_reference=None)→ReconciliationOutcome(MATCH/FAILED/MISSING/DRIFT/UNKNOWN)`.
- `ports/credentials.py`: `CredentialResolver.resolve(ProviderAccountRef)→str|None`.
- `ports/integrations.py`: `IntegrationConfigRepository.find(tenant_id, provider)→IntegrationConfig|None`; `.list_enabled(provider)`.
- `ports/webhooks.py`: `WebhookVerifier.verify(headers, raw_body)→VerifiedWebhook`; `WebhookNormalizer.normalize(verified)→ExternalEvent`.
- `domain/effects.py`: `EffectId`, `EffectIntent`, `EffectResult`, `EffectStatus(ACCEPTED/SUCCEEDED/FAILED/UNKNOWN)`, `EffectError` hierarchy (Retryable/NonRetryable/Ambiguous), `ProviderCapabilities`, `ProviderAccountRef`, `IntegrationConfig`.
- `infra/effects_repo.py`: `EffectStateRepository` (claim/settle/poll/reap/reconcile/escalate, `ensure`, `ensure_failed`), `EffectAttemptRepository` (append + `latest_reference`).
- `infra/http.py`: `CircuitBreaker` (scoped, in-memory).

## DB/schema changes (`src/spine/infra/models.py`, created via `SpineBase.metadata.create_all` in test conftest; no alembic migrations for spine)
Tables: `spine_bookings`, `spine_outbox_events`, `spine_action_executions` (append-only trigger), `spine_execution_claims`, `spine_aggregate_versions`, `spine_effect_state` (mutable projection; has `account_id`, `provider_idempotency_key`, retry/reconcile counters, fencing), `spine_effect_attempts` (append-only), `spine_integration_configs` (tenant-owned `(provider → account_id, enabled)`, unique `(tenant_id, provider)`), `spine_webhook_inbox` (durable inbound events, unique `(provider, account_id, event_id)`). RLS (FORCE) on all tenant-scoped tables via `infra/rls.py`.

## Important files
- `runtime/decision/{engine,decision,snapshot,context,authorization,preconditions}.py` — Decision Engine (pure).
- `runtime/execution/{engine,claim}.py` — Execution + leases.
- `infra/repositories.py` — booking insert (idempotency-wins + version checks + atomic outbox/audit).
- `infra/{dispatcher,reconcile,effects_repo,snapshot,rls,claims,integrations}.py` — effect machinery.
- `application/booking.py` — `BookingService` (identity→idempotency→snapshot→decide→execute→guarded reply).
- `docs/spine/README.md` — build log + decisions + war stories (update on new findings).

## Tests & results
- `tests/unit/` (pure) + `tests/spine/` (DB, testcontainers). Self-contained spine fixtures in `tests/spine/conftest.py` (own Postgres, RLS role `spine_app_user`).
- **534 passed** (full suite); `ruff` clean; `mypy --strict` clean on `spine` (61 files).
- Mutation harness at `/tmp/opencode/mutation_test.py` — **40/40 detected** (not in repo; re-create if needed). Run via `.venv/bin/python /tmp/opencode/mutation_test.py`.

## Phase 3 red-team audit — findings & fixes
- **FIXED: Razorpay currency case-mismatch → false DRIFT** (`_facts_match` now case-insensitive).
- **FIXED: Razorpay malformed `event` field → DB crash** (`_event_type`/`_payment_entity` type-validate).
- **FIXED: WhatsApp malformed `status` → unhashable-dict crash** (parsing helpers type-validate).
- **FIXED: WhatsApp missing `phone_number_id` → ambiguous account resolution** (verifier now requires it).

## Adversarial audit (Phase 2 red-team) — findings & fixes
- **FIXED: Razorpay receipt collision.** The `receipt` was derived from the payload fingerprint
  (amount+currency), so two distinct logical payments of the same amount collided on the same
  receipt → the second order create was rejected as a duplicate. Now keyed on `effect_id.key`
  (unique per event, stable per retry). Regression + mutation: `test_distinct_payments_same_amount_have_distinct_receipts`.
- **FIXED: 429 rate-limit misclassified as terminal.** All four adapters treated every 4xx
  (including 429) as `NonRetryableEffectError` → the effect was marked `FAILED` (permanently
  dropped) for a transient rate limit. 429 is now retryable (and counts toward the circuit
  breaker). Regression: `test_429_rate_limit_is_retryable_not_terminal` × 4.
- **ADDED:** concurrent-dispatch fencing test (20 workers → each effect applied exactly once).

## Known limitations / deferred
- Webhook resolver implemented for WhatsApp + Razorpay (Phase 3); **SES push/SNS NOT implemented** (keeps `GetMessageInsights` pull path). SES delivery-vs-bounce is reconciled via pull, not webhooks.
- One integration per `(tenant, provider)` (unique constraint); multiple accounts per provider (e.g. two Google Calendars) deferred.
- Dispatcher runs as owner role (RLS-bypassed) and scopes integration lookup by the event's server-derived `tenant_id`; the config table itself is RLS-scoped for the app role.
- `CircuitBreaker` is in-memory (per-process), linear backoff (not exponential).
- Spine uses `create_all`, not alembic migrations; not wired into the `receptionist` app or voice path.
- Razorpay **order creation** (Phase 2d) + **payment.captured/failed webhook** (Phase 3) done; refunds are read-only (no refund state mutation/webhook). Subscription/billing ledger events (`subscription.*`) are not part of the spine effect state machine.
- No provider delivers an explicit "no payment method" / timeout story for `payment.request` capture — the bounded reconciler escalates an order that never reaches `paid`.
- Terminal `FAILED`/`DONE` are final against external events (a later out-of-order corrective provider event does not regress them; such cases escalate for human review).

## Next task (exact)
**Phase 3 is implemented and ready for its adversarial red-team audit.** After that audit:

1. **Wire the spine through the receptionist voice path** (strangler-fig completion) — the last remaining integration step.

Do not proceed to a *further* provider until Phase 3 passes red-team.

## Phase 9 — strangler-fig composition (DONE, 2026-08-29)

The `frontoffice → spine` wiring (the deferred step named in `docs/MASTER.md` "Known
limitations #1") is now built and tested:

- `spine/composition.py` — `build_booking_service(session_factory)` assembles the frozen write
  path (`SqlBookingRepository` + `DecisionEngine` + `ExecutionEngine` + `PostgresClaimStore` +
  `SqlSnapshotProvider` + `default_authorization`). The reference wiring the tests constructed
  inline is now a single call site.
- `frontoffice/composition.py` — `build_conversation_service(...)`/`build_tool_executor(...)`
  wires the front-office engine with a `booking.request` handler that bridges to the spine:
  string args (`resource_id`, `window_start`/`window_end`) → typed `Proposal` (`UUID` +
  `TimeWindow`, naive timestamps localized to the business tz) → `BookingService.book` →
  `ToolResult` whose `confirmation_code` is present only on a committed confirmed booking
  (zero-fabrication gate preserved end-to-end).
- `tests/integration/test_phase9_composition.py` — 3 tests: end-to-end confirm (spine_bookings +
  outbox + audit), slot-conflict safety (no fabrication), and 100-concurrent single-winner
  through the front-office executor.

Full suite **645 passed**, `ruff` clean, `mypy --strict` clean.

**Remaining for the live-path rewire (next increment):** the Exotel `agentstream` turn loop still
calls `receptionist/conversation/agent.py::run_turn` (the prototype's AI tool loop), not
`frontoffice.ConversationService`. Bridging it is *not* a drop-in swap: the front-office
`booking.request` flow takes a bare `resource_id` + window, while the live path owns the richer
`check_availability` → slot-hold → `book_appointment(doctor_id, slot_hold_token)` conversation.
The rewire needs a resource/tz/identity adapter (resolve doctor→`resource_id` UUID server-side,
supply the tenant's real `agent_id` as `actor_id`) before `run_turn` can be retired from the
realtime path without regressing slot-hold behavior.

## What the next agent must NOT change
- The frozen spine invariants (above).
- The generic `ports/` contracts and the `dispatcher`/`reconciler`/`reaper` behavior (already generic across 3 providers).
- Working Google Calendar / WhatsApp / SES behavior.
- The `tests/spine/effect_fakes.py` ground-truth model or the mutation-detection expectations.
- Any existing test (never weaken/skip to make it pass).
