---
name: integration-testing
description: Test system boundaries across telephony, AI, backend, database, and queues, covering happy, failure, timeout, retry, duplicate, and degraded paths
whenToUse: For cross-component features or before release; a passing unit suite does not mean the voice system works
---

# Integration Testing

## Purpose
Verify that separately correct units compose into a working whole across real boundaries.

## When to use
- Booking/voice/webhook changes, provider changes, and pre-release hardening.

## Required inspection
- `tests/integration/`, `tests/api/`, `tests/db/`, `tests/concurrency/`.
- `Makefile` (test-integration, test-api, test-db, test-concurrency) and `tests/conftest.py`
  (testcontainers Postgres + Redis).

## Procedure
1. Telephony: incoming call, webhook, call state, callbacks, transfer, termination.
2. AI: STT, LLM, tools, TTS.
3. Backend: API, DB, queues, external services.
4. Cover: happy path, failure path, timeout, retry, duplicate webhook, partial failure,
  degraded mode, regression.

## AI Reception-specific considerations
- The 100-concurrent single-winner booking test must pass (exclusion constraint + advisory lock).
- Duplicate webhook handling relies on `webhook_inbox` + `processed_events` idempotency.
- A green unit suite does not imply a working voice call — always test the boundary.

## Expected outputs
- Executed integration tests with results and any new coverage added.

## Failure handling
- Report flaky/broken tests honestly; do not skip or weaken them.

## Rules
- Require evidence (ran) over assumption (should work).

## Evidence requirements
- Commands run + counts passed/failed; failures investigated, not hidden.