# Backlog

Canonical prioritized roadmap + evidence: `docs/CODEBASE_ANALYSIS.md` §13. This file is the living
checklist.

## P0 (safety)
- [x] Language-aware confirmation gate + non-English guard tests (VERIFIED: 211 passed; ADR-002; CHANGELOG 2026-08-21).
- [x] Make confirmation authoritative (not heuristic): emit a positive confirmation only when the
  tool committed, built server-side/localized from `confirmation_code` (ADR-002 review note).
- [x] Remove any-tenant fallback; authenticate `/agentstream` (VERIFIED: ADR-003; unit + integration tests).
- [x] `/v1/agent/turn` server-derived tool status.

## P1 (integrity/operability)
- [x] Foreign keys + backfill. [x] requirements surfaces (boto3 added to lock). [x] Outbox lifecycle.
- [x] Log tool/global failures. [x] HTTP reuse + circuit breakers.

## P2 (latency/scale)
- [x] N+1 slot query — batched per-doctor hours/holidays/appointments + batched service buffer lookup (availability_service).
- [x] tenant-timezone one-per-day — `appointment_day` column + migration 0011 + non-IST constraint test.
- [x] reschedule/cancel — re-apply `assert_bookable`, release consumed hold, deterministic earliest cancel (join fix).
- [ ] Streaming pipeline — REMAINING large architectural item; see `docs/features/latency-streaming-pipeline.md` + `docs/KNOWN_ISSUES.md` (needs live voice HW + multi-stage STT/LLM/TTS streaming rewrite; not safely verifiable in-session).

## P3 (hygiene)
- [x] Dead-code cleanup — removed livekit cluster (5 files), `realtime.py`, `state_machine.py`, `domain/dates.py`, `SqlAppointmentRepository`, dead livekit/tenacity deps, dead config fields; 4 dead-code test files removed.
- [x] print→structlog — verified no `print()` remains; was already resolved.
- [x] .env.example drift — OPENAI_BASE_URL, EXOTEL_API_KEY/REGION, model/voice names, SLOT_HOLD_TTL.
- [x] eval dataset (non-English) — 6 native-script cases + negation filter in `mentions_confirmation` + ZWSP confusables scorer test.