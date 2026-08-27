# Product Roadmap

Canonical technical roadmap: `docs/CODEBASE_ANALYSIS.md` section 13 (P0→P3). This file tracks the
product lens. Status labels: **VERIFIED / INFERRED / UNVERIFIED / TODO**.

## Now (prototype hardening) — P0 · correctness & safety
- Language-aware confirmation gate (12 languages) + non-English guard tests.
- Remove the any-tenant fallback and authenticate `/agentstream`; add a route-level test.
- Make `/v1/agent/turn` trust server-derived tool status only.

## Next — P1 · isolation, integrity, operability
- Foreign keys + backfill; reconcile `requirements.txt` vs `requirements-lock.txt` (boto3).
- Outbox lifecycle (retry/dead-letter) + housekeeping vocabulary fix.
- Restore logging on tool/global failures; wire or delete the dead defensive layers
  (`assert_bookable`, per-tool limits); HTTP client reuse + circuit breakers.

## Later — P2 · latency, scale, cost
- Streaming STT/LLM/TTS (sub-1 s target; see `docs/features/latency-streaming-pipeline.md`).
- Remove N+1 slot query; tenant-timezone one-per-day constraint; reschedule/cancel gaps.
- Rate-limit behind X-Forwarded-For; fail-closed DB password in non-dev env.

## Backlog — P3 · hygiene
- Delete/sync dead code cluster; replace `print` with structlog; fix `.env.example`; drop unused
  deps; tighten mypy overrides; expand eval dataset (non-English).

Full detail and evidence in `docs/CODEBASE_ANALYSIS.md`.