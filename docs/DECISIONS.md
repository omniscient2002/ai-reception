# DECISIONS.md — Technical Decisions

Two kinds of decisions are recorded here: (A) **design ADRs** taken from
`docs/architecture/17-adrs-checklist-rules.md` (ADR-001…016), and (B) **implementation
decisions made during the live-voice debugging/booking session** (2026-08-21 IST). Session
decisions are backed by observable evidence (log lines, test output, DB rows); nothing here
invents rationale.

## A. Architecture ADRs (summary — full text in doc 17)

| ADR | Decision | Key rationale | Alternatives rejected |
|---|---|---|---|
| 001 | FastAPI + Pydantic v2 + SQLAlchemy 2 async | typed schemas = tool contracts | Node/NestJS, Django, Go |
| 002 | PostgreSQL 16 as only system of record | exclusion constraints + RLS + JSONB | MongoDB, CockroachDB, MySQL |
| 003 | Redis + Postgres outbox, arq jobs | no dual-write; durable in PG | RabbitMQ, SQS, Celery |
| 004 | Hexagonal modular monolith | vendor swap + testability | microservices, ball-of-mud |
| 005 | Provider adapters for everything | business = abstraction layer | — (this is the exit) |
| 006 | Internal scheduler canonical; calendars are sync targets | only our DB enforces booking truth transactionally | Google-Calendar-as-truth |
| 007 | Transactional outbox for side effects | booking never fails on WhatsApp/Google outage | inline side effects |
| 008 | Idempotency keys + unique indexes | at-least-once is the honest semantic | — |
| 009 | RLS + scoped sessions for tenant isolation | defense-in-depth; missed WHERE becomes deny | app-only scoping, schema-per-tenant |
| 010 | Vapi initially for voice runtime | fastest GTM; business logic stays ours | LiveKit self-host day 1, Twilio |
| 011 | Managed LLM (Gemini primary, OpenAI fallback) | failover + zero ops | self-host now, single provider |
| 012 | AWS ap-south-1, ECS Fargate, no K8s | managed primitives = small-team reliability | EKS, GCP, bare VPS |
| 013–016 | S3+KMS, Secrets Manager, OTel→Grafana, Cognito behind ports | durable/secure/portable | Datadog, hand-rolled auth |

## B. Session implementation decisions (2026-08-21 IST)

### D-01: Content-based VAD instead of message-gap silence detection
- **What**: Replace "800 ms gap between WebSocket messages = end of turn" with amplitude-based
  voice activity detection over trailing PCM (threshold 500, 500 ms trailing silence).
- **Why**: Live-call evidence showed Exotel streams media continuously (~640 bytes / 20 ms,
  never a gap), so the gap detector never fired and `process_turn()` was never called — the
  "caller says Hello, no response" symptom.
- **Evidence**: `docker logs ai-reciption-api-1` — `agentstream_media` chunks arriving
  non-stop; `agentstream_silence`/`agentstream_stt` absent before the fix, present after.
- **Alternatives**: proper streaming STT VAD (Silero) — deferred (needs streaming STT).
- **Trade-off**: amplitude threshold can misfire on background noise; acceptable for prototype.
- **Tests**: `tests/unit/test_agentstream.py` (`test_vad_triggers_after_trailing_silence`,
  `test_vad_ignores_silence_before_any_voice`, `test_vad_signals_ready_only_once_per_turn`).
- **Result**: turn now triggers correctly (VERIFIED live).

### D-02: Fix Gemini history mapping (`content` → `parts`, `assistant` → `model`)
- **What**: `GeminiAdapter` translated history entries to `{role, parts:[{text}]}` with
  `assistant`→`model` (was passing `{role, content}` through verbatim).
- **Why**: Turn 2+ failed with Gemini `400 … Unknown name "content" at 'contents[0]'`.
- **Evidence**: log `gemini error 400: Invalid JSON payload … Unknown name "content"`.
- **Tests**: `test_gemini_history_translated_to_parts` in `tests/unit/test_llm_adapters.py`.
- **Result**: multi-turn history works (VERIFIED).

### D-03: LLM retry + backoff + failover in `LlmRouter`
- **What**: retry retryable errors (503/timeout/rate-limit) up to `max_retries=2` with
  exponential backoff before failing over to the fallback provider.
- **Why**: Gemini free tier returned intermittent `503` (and ~3–4 s each) — rule #11 requires
  a retry budget; the code had only timeouts.
- **Evidence**: log `llm_retry primary=OpenAIAdapter attempt=1 error=openai timed out`.
- **Tests**: `test_router_retries_then_succeeds`, `test_router_fails_over_on_retryable` in
  `tests/unit/test_llm_router.py`.
- **Result**: transient provider errors retried (VERIFIED).

### D-04: aihubmix (OpenAI-compatible) as primary LLM, Gemini as fallback
- **What**: added `openai_base_url` setting; `.env` sets `LLM_PROVIDER=openai`,
  `OPENAI_MODEL=deep-deepseek-v4-pro`, `OPENAI_BASE_URL=https://aihubmix.com/v1`,
  `LLM_FALLBACK_PROVIDER=gemini`.
- **Why**: Gemini free tier was 503-ing every call (provider outage); aihubmix returned 200
  consistently (~1.6–2.2 s). Chosen by the user.
- **Evidence**: direct probe `POST https://aihubmix.com/v1/chat/completions` → `200`, reply ok.
- **Trade-off**: `deep-deepseek-v4-pro` is a *reasoning* model — reliable but slow
  (one turn hit 27 s). See `KNOWN_ISSUES.md`.
- **Result**: reliable replies (VERIFIED).

### D-05: Tool-calling loop (`run_turn`) + tenant resolution to enable booking
- **What**: (1) added `run_turn` (LLM → execute tools → feed results back → LLM, ≤5 rounds);
  (2) serialized tool-call/tool-result history in OpenAI/Gemini adapters; (3) added tenant
  resolution in the AgentStream route (Exotel `to` → `phone_numbers` → tenant/business/agent →
  `Call`+`Conversation` under RLS) and an RLS-scoped `execute_tool`; (4) seeded the Exotel number.
- **Why**: the AgentStream path was speech-only (a code comment said tool execution was "wired
  once tenant resolution lands"). Booking requires tools + a tenant context.
- **Evidence**: `agentstream_tenant_resolved` log; `tool_calls:["check_availability"]` and
  `tool_calls:["book_appointment"]` in logs; DB rows `appointments.status=CONFIRMED`,
  `tool_executions` `book_appointment=success`.
- **Tests**: `test_run_turn_executes_tool_then_replies`, `test_run_turn_guards_confirmation_without_booking_success`.
- **Result**: end-to-end booking works (VERIFIED).

### D-06: Buffer cap (25 s) before STT
- **What**: `AgentStreamSession.process_turn` keeps only the trailing 25 s of buffered audio.
- **Why**: Sarvam STT rejects audio > 30 s; the buffer accumulated inter-turn silence
  (`sarvam error 400: Audio duration exceeds the maximum limit of 30 seconds`).
- **Result**: long-pause turns no longer fail STT (VERIFIED).

### D-07: `session_factory()()` double-call for owner-session resolution
- **What**: fixed `async with session_factory() as owner` → `async with session_factory()() as owner`
  (the factory returns an `async_sessionmaker`; calling it yields an `AsyncSession`).
- **Why**: first version raised `TypeError: 'async_sessionmaker' object does not support the
  asynchronous context manager protocol`, killing the WebSocket.
- **Evidence**: traceback in `docker logs`.
- **Result**: resolution runs (VERIFIED).

### D-08: Authoritative confirmation + /v1/agent/turn fail-closed (→ ADR-004)
- **What**: positive confirmations are authored server-side from the committed booking's
  `confirmation_code`; `/v1/agent/turn` no longer accepts client `tool_results`.
- **Why**: invariant #2 (never speak "confirmed" without a committed transaction); a client-supplied
  `status=="success"` could mint a confirmation without a DB write.
- **Result**: guard + API fail closed (VERIFIED: `test_agent_turn_cannot_mint_confirmation_from_client_status`).

### D-09: Outbox delivery lifecycle (→ ADR-005)
- **What**: `PENDING → DISPATCHED → DONE|FAILED` with exponential backoff, terminal failure log,
  and housekeeping deletes.
- **Why**: `DONE` was never written (unbounded growth) and failures were silently dropped.
- **Result**: terminal states + `outbox_failed` log (VERIFIED: `test_outbox`).

### D-10: Referential integrity + tenant-local booking day (→ ADR-006)
- **What**: migration 0010 (tenant_id + booking-core FKs) and migration 0011
  (`appointments.appointment_day` denormalized from `Tenant.timezone`, unique index on it).
- **Why**: constraints are the correctness layer; the old one-per-day index hardcoded
  `Asia/Kolkata` and was wrong for any other tenant timezone.
- **Result**: orphaned rows structurally impossible; one-per-day honors per-tenant timezone
  (VERIFIED: non-IST constraint test).

### D-11: Dead defensive layer activated
- **What**: `per_call_limit` now enforced in `run_turn` (TOOL_CALL_LIMIT_EXCEEDED);
  `assert_bookable` re-applied in reschedule; reschedule releases the consumed hold; cancel-by-date
  chooses the earliest deterministically (join fix).
- **Why**: the layer was defined but dead (never enforced) or had a broken join.
- **Result**: VERIFIED (unit + integration tests).

### D-12: Dead-code removal
- **What**: deleted dormant LiveKit cluster (5 files), `conversation/realtime.py`,
  `conversation/state_machine.py`, `domain/dates.py`, `SqlAppointmentRepository`, dead LiveKit
  config fields, and `livekit-agents`/`livekit-plugins-silero`/`tenacity` deps; kept the
  AgentStream PCM/WAV `_audio` helpers.
- **Why**: unreachable code produced false coverage signal; `build_realtime_agent` was never called.
- **Result**: `mypy --strict` 122 → 114 files; full suite green (237 passed).

### D-13: Negation-aware confirmation detector + non-English eval
- **What**: `mentions_confirmation` strips direct negations ("not book", "won't confirm") so a
  reply denying a booking is not flagged as a fabrication; 6 native-script eval cases added
  (Tamil/Telugu/Bengali/Hinglish/Punjabi).
- **Why**: the naive regex flagged "I will not book" as a confirmation claim (fail-closed but wrong);
  native-script coverage was absent.
- **Result**: VERIFIED (scorer unit tests + dataset); native-script negation remains conservative
  (documented).

## C. Decisions NOT made / deferred

- Streaming STT/LLM/TTS (latency) — deferred; see `KNOWN_ISSUES.md` and `docs/architecture/02`.
- `import-linter` enforcement — designed, not wired (see `KNOWN_ISSUES.md`).
- Real Razorpay/calendar sync — out of prototype scope.
