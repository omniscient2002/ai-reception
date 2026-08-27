# Session — 2026-08-22 /agentstream tenant isolation + auth (P0)

## Objective
Close two P0 gaps in the live Exotel AgentStream WebSocket: (1) the any-tenant fallback routed an
unrecognized dialed number to an arbitrary tenant's agent; (2) the endpoint was unauthenticated.

## Starting state
- `/agentstream` resolves tenant from the `to` number, then FALLS BACK to the first active
  `PhoneNumber` of any tenant; `ws.accept()` ran before any auth check.

## Decisions
- Resolve destination by exact E.164 only (`_resolve_phone`); unknown → no tenant, speech-only.
- Authenticate via shared query token (`agentstream_token`), constant-time, fail-closed before
  `accept()` (`_agentstream_authorized`). See ADR-003.

## Files modified
- `src/receptionist/config.py` — `agentstream_token` setting.
- `.env.example` — `AGENTSTREAM_TOKEN` template.
- `src/receptionist/api/routes/agentstream.py` — removed fallback; added token auth + helpers.
- `tests/unit/test_agentstream.py` — `_agentstream_authorized` unit test.
- `tests/integration/test_agentstream_resolution.py` — `_resolve_phone` no-fallback test.
- `docs/CHANGELOG.md`, `docs/architecture/decisions/ADR-003-*.md`, `.company/backlog.md`.

## Commands executed
- `.venv/bin/python -m pytest tests/unit/test_agentstream.py -q` → 7 passed.
- `.venv/bin/python -m pytest tests/integration/test_agentstream_resolution.py -q` → 1 passed.
- Full suite: 228 passed (baseline 226 + 2 new). `make lint` + `make typecheck` clean.

## Failures & fixes
- mypy: SQLAlchemy `.scalars().first()` returns `Any` → explicit `cast(PhoneNumber | None, ...)`.
- integration test: `PhoneNumber.tenant_id` has a real FK → seed `Tenant` rows first.

## Final state
`/agentstream` now fails closed on unknown dialed numbers and requires a shared token; covered by
unit + integration tests.

## Unresolved issues / next actions
- P0: make confirmation authoritative (server-constructed only when committed).
- P0: `/v1/agent/turn` server-derived tool status.
- Note: token in URL visible in Exotel config/logs — keep query strings out of logs.

## Verification follow-up
- Full suite surfaced `tests/api/test_doctor_name.py::test_check_availability_resolves_doctor_by_name`
  failing — UNRELATED to this change: the test selected `tomorrow`, and with today = Saturday,
  tomorrow = Sunday (clinic `BusinessHour`s are Mon-Sat only), so offers were empty. Pre-existing
  date-dependent test. Fixed with `_next_open_day_iso()` (skip Sunday); no production change.