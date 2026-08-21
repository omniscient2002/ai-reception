# REQUIREMENTS.md — Functional & Non-Functional Requirements

Status: **IMPLEMENTED** (code present) · **VERIFIED** (demonstrated) · **PARTIAL** · **NOT IMPLEMENTED**.

## 1. Functional

| ID | Requirement | Status | Evidence / location |
|---|---|---|---|
| F1 | Answer inbound PSTN call and hold spoken conversation | VERIFIED | live call; `api/routes/agentstream.py` |
| F2 | Speech-to-text of caller audio | VERIFIED | `agentstream_stt`; `adapters/stt/sarvam.py` |
| F3 | LLM generates spoken reply | VERIFIED | `agentstream_llm`; `adapters/llm/*` |
| F4 | Text-to-speech → audio back to caller | VERIFIED | `agentstream_tts`+`outbound` |
| F5 | 9 tools (hours/info/price/availability/book/cancel/reschedule/confirm/transfer) | IMPLEMENTED | `conversation/tools/registry.py` |
| F6 | Tool router: authz→validate→idempotency→tx→audit | IMPLEMENTED | `conversation/tools/router.py` |
| F7 | Book appointment atomically (anti-double-booking) | VERIFIED | `appointments` exclusion constraint; live `CONFIRMED` |
| F8 | check_availability with slot holds + next_available | IMPLEMENTED | `application/availability_service.py` |
| F9 | Cancel/reschedule within policy window | IMPLEMENTED | `tools/router.py` handlers |
| F10 | Never say "confirmed" without `book_appointment success` | VERIFIED (guard + tests) | `conversation/agent.py` guard; live `guarded=true` observed |
| F11 | WhatsApp confirmation via outbox (mock default) | IMPLEMENTED | `workers/jobs/notifications.py` |
| F12 | Admin API (appointments read, cancel) with API key | IMPLEMENTED | `api/routes/admin.py` |
| F13 | Vapi webhook intake (assistant-request, tool-calls, status) | IMPLEMENTED | `api/routes/webhooks_vapi.py` |
| F14 | Webhook idempotency (duplicate submission harmless) | IMPLEMENTED | `webhook_inbox` dedupe |
| F15 | Razorpay webhook (HMAC) | PARTIAL (stub) | `api/routes/webhooks_razorpay.py` |
| F16 | Calendar sync (google/microsoft/internal) | PARTIAL (internal default) | `adapters/calendar/*` |
| F17 | OIDC JWT dashboard auth | PARTIAL | `adapters/identity/jwt_jwks.py` |
| F18 | Eval harness regression (0 fabricated confirmations) | IMPLEMENTED | `evals/runner.py` |

## 2. Non-functional

| ID | Requirement | Status | Notes |
|---|---|---|---|
| N1 | 100-concurrent-booking = exactly one winner | IMPLEMENTED (test present) | `tests/concurrency/test_hundred_calls.py`; **UNVERIFIED run this session** |
| N2 | Tenant isolation (RLS + server-derived identity) | IMPLEMENTED (test present) | `tests/security/test_rls_isolation.py` |
| N3 | Idempotent mutations | IMPLEMENTED | unique constraints + idempotency keys |
| N4 | External call timeout + retry + failover | PARTIAL | timeout everywhere; retry/failover on LLM only (D-03); no circuit breaker |
| N5 | Latency: tool round-trip ≤ 1.5 s | **NOT MET** | see `KNOWN_ISSUES.md` (5–30 s) |
| N6 | Streaming voice (first audio byte ~250 ms) | NOT IMPLEMENTED | non-streaming today |
| N7 | Log redaction (secrets + phone numbers) | IMPLEMENTED | `logging.py` |
| N8 | Health endpoints | VERIFIED | `/health/live`, `/health/ready` |
| N9 | `mypy --strict` + `ruff` clean | VERIFIED (changed files) | CI also runs both |
| N10 | UTC storage + IST wall-clock scheduling | IMPLEMENTED | `domain/dates.py`, `timestamptz` |
| N11 | Provider types never past adapters | PARTIAL | convention; `import-linter` not wired |
| N12 | Expand-only migrations | IMPLEMENTED | 0001…0009 additive |

## 3. Acceptance gates (from `docs/build/00-overview-and-setup.md` §2)

1. `make test` green — **UNVERIFIED this session** (only `tests/unit` ran: 128 passed).
2. 100-call test exactly one winner — test present, not run this session.
3. Simulated Vapi sequence books + mock WhatsApp once — `scripts/simulate_vapi_call.py` present.
4. Real Vapi call completes booking — not this session (Exotel path exercised instead).
5. Double webhook 10× harmless — covered by `tests/api/test_webhooks_dedupe.py`.
6. Cancel inside/outside window — `tests/integration/test_booking_service.py`.
7. No fabricated confirmation — guard + `tests/unit/test_agent.py` + evals.
8. `/health/ready` 200 only when PG+Redis up — `tests/unit/test_health.py`.
