# TESTING.md — Tests & Verification

## 1. Test suite layout (VERIFIED from `tests/`)

| Suite | Location | What it covers |
|---|---|---|
| unit | `tests/unit/` | pure logic: scheduling, dates, intervals, state machine, policy, schemas, guard, LLM/STT/TTS/telephony adapters, router, agentstream VAD, composition wiring |
| db | `tests/db/` | constraints (exclusion/unique), migrations incl. RLS |
| integration | `tests/integration/` | booking/availability/calendar/billing/dsr/usage/metering/outbox/whatsapp services |
| api | `tests/api/` | admin API, agent turn, webhook auth/dedupe, tool calls, razorpay, JWT, DSR |
| security | `tests/security/` | cross-tenant RLS isolation, API security |
| concurrency | `tests/concurrency/` | the 100-concurrent-booking test (exactly one winner) |

## 2. Commands (from `Makefile`)

```
make test            # pytest -q  (full suite)
make test-unit       # pytest -q tests/unit
make test-db         # pytest -q tests/db
make test-integration
make test-api
make test-concurrency # pytest -q tests/concurrency -s
make lint            # ruff check src tests scripts
make typecheck       # mypy --strict src
make simulate        # scripts/simulate_vapi_call.py
make eval            # evals/runner.py
```

Test infra: `tests/conftest.py` boots `testcontainers` PostgreSQL 16 + Redis 7, runs Alembic
migrations, and swaps in an RLS engine as `app_user` so row-level security is genuinely enforced.

## 3. What was verified this session (VERIFIED)

- `PYTHONPATH=src .venv/bin/python -m pytest tests/unit -q` → **128 passed** (last run, after all
  changes). Earlier iterations: 3 → 5 → 6 (agentstream), 18 (llm), 126 → 128 (unit).
- `ruff check` on all changed files → clean.
- `mypy --strict` on all changed files → clean.
- `test_agentstream.py` additions: `test_vad_triggers_after_trailing_silence`,
  `test_vad_ignores_silence_before_any_voice`, `test_vad_signals_ready_only_once_per_turn`.
- `test_llm_adapters.py` addition: `test_gemini_history_translated_to_parts`.
- `test_llm_router.py` additions: `test_router_retries_then_succeeds` (and updated failover tests).
- `test_agent.py` additions: `test_run_turn_executes_tool_then_replies`,
  `test_run_turn_guards_confirmation_without_booking_success`.

## 4. Live end-to-end scenario (VERIFIED via docker logs + DB)

| Step | Expected | Actual |
|---|---|---|
| Caller "Hello" | STT transcript → LLM → TTS → outbound | `agentstream_stt text_len=5`, `agentstream_llm reply_len=62`, `agentstream_tts`, `agentstream_outbound` |
| Caller "I want to book an appointment" | LLM calls `check_availability` | `tool_calls:["check_availability"]` |
| Pick a slot | LLM calls `book_appointment` | `tool_calls:["book_appointment"]`; DB `tool_executions book_appointment=success` |
| Confirmation | `appointments` row `CONFIRMED` + code | `SC-XP3D8A`, `start_at 2026-08-22` |

## 5. Failures encountered & fixed this session

See `INCIDENTS.md` (INC-1…INC-7). Each fix is now covered by a unit test where feasible.

## 6. UNVERIFIED (not run this session)

- Full `make test` (db/integration/api/security/concurrency) in a clean environment.
- The `make simulate` and `make eval` acceptance steps.
- Live Vapi webhook path and real WhatsApp/calendar/Razorpay.

## 7. TODO

- Wire `import-linter` into CI (design references it; not present).
- Run the full suite in CI-equivalent conditions before declaring prototype done.
