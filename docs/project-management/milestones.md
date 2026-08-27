# Milestones

Canonical technical roadmap: `docs/CODEBASE_ANALYSIS.md` §13. This file is the product/business
view checkable at a glance.

## Past (VERIFIED)
- Prototype build Phases 0–7 complete per `docs/build/00-overview-and-setup.md`.

## Now — P0 (safety/correctness)
- [ ] Language-aware confirmation gate + non-English tests.
- [ ] Remove any-tenant fallback; authenticate `/agentstream`; route test.
- [ ] `/v1/agent/turn` trusts server-derived tool status only.

## Next — P1 (integrity/operability)
- [ ] Foreign keys + backfill. [ ] Reconcile requirements surfaces (boto3).
- [ ] Outbox lifecycle + retry/dead-letter. [ ] Log tool/global failures.
- [ ] HTTP client reuse + circuit breakers.

## Later — P2/P3
- Streaming pipeline (sub-1 s), N+1 + timezone fixes, hygiene (dead code, .env drift, eval dataset).