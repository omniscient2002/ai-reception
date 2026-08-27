# CODEBASE_ANALYSIS.md — Architect-Level Repository Analysis

> Generated 2026-08-21 IST by a senior-software-architect review of the actual repository.
> **Method:** full static read of src/ (121 files, ~7,364 LOC), db/migrations/ (9 revisions),
> tests/ (30 modules, ~3,722 LOC), scripts/, evals/, and the engineering record in docs/.
> Verification: ruff check src tests scripts → **clean**; mypy --strict src → **clean (121 files)**;
> pytest -q → **204 passed** (56.7 s) with 2 testcontainers deprecation warnings. No production
> external services were called; .env values were not inspected for content (only variable names).
>
> **Label legend** (repo convention from docs/README.md):
> - **VERIFIED** — read directly in source or observed via a run in this session.
> - **INFERRED** — strongly implied by code but not executed (e.g. runtime-only paths).
> - **UNVERIFIED** — asserted by docs/design but not demonstrated in-repo.
>
> **Severity legend:** **P0** critical · **P1** major · **P2** moderate · **P3** minor/hygiene.

---

## 1. Executive summary

The repository is a **well-scaffolded, provider-independent hexagonal monolith** for an India-first,
multi-tenant AI voice receptionist (dental clinics first). The architecture is unusually
disciplined for a prototype: strict dependency direction, Postgres row-level security (RLS), an
exclusion-constraint anti-double-booking layer, a transactional outbox, and a server-side
"never say confirmed without a commit" gate. **Static quality gates are green** (ruff + mypy
strict + 204 passing tests including the 100-concurrent-booking single-winner test).

The central weakness is a **gap between the designed architecture and the live code path.** The
excellent documentation (docs/architecture/*, 18 files) and KNOWN_ISSUES.md describe a streaming,
Vapi-hosted, fully-typed, constraint-enforced system; the code that actually runs voice is a
**custom Exotel AgentStream WebSocket** that is non-streaming and sequential (STT → LLM → TTS,
5–30 s/turn), skips the documented streaming design, ignores several DB-level tenant/agent
settings, and contains **dead defensive layers that the docs imply are enforced but aren't** (§6).

Beyond what KNOWN_ISSUES.md already tracks, this review found three findings that are
**material and not currently recorded**:

1. **P0 — The confirmation hallucination gate is English-only** while the product supports and
   actively instructs 12 Indic languages. A fabricated confirmation spoken in Hindi/Hinglish/
   Devanagari bypasses the one server-side deterministic safety control
   (conversation/agent.py :: CONFIRM_RE).
2. **P1 — Cross-tenant misroute fallback**: on an unknown destination number, the live path
   silently attaches the call to the *first active phone number in the database* (arbitrary
   tenant), and the WebSocket has no authentication — an escalating isolation risk.
3. **P1 — Zero foreign keys in the entire schema** (ORM and migrations): referential integrity is
   entirely application-level; only RLS and unique indexes provide boundaries.

Other significant newly-identified items (§6–§11): dead code in the core booking/validity layer
(assert_bookable never called; ToolDef.per_call_limit/handler/state_changing unused; a duplicate
ToolExecutionService; an unused state machine and dates module), an outbox housekeeping vocabulary
bug that **never deletes dispatched events**, silently swallowed tool failures, per-turn HTTP client
construction (no pooling), the Docker image being built from a different requirements file than CI
such that boto3 is missing (S3/SES break at runtime), and a two-track (Vapi/LiveKit) implementation
that is now dead relative to the Exotel path.

**Bottom line:** strong foundations, but "production-readiness" claims in the docs outpace the
actual live path. The highest-leverage fixes are (a) a language-aware confirmation guard, (b)
removing the any-tenant fallback + authenticating the voice WebSocket, (c) reconciling the two
dependency surfaces and declaring FKs, and (d) deleting or syncing the dead defensive layers so the
code's *actual* enforcement surface is visible.

---

## 2. Architecture overview

### 2.1 Layered modules (hexagonal; dependency rule followed by convention)

    api/            FastAPI app + routes (health, admin, agent, agentstream, webhooks)
    workers/        arq jobs (notifications, calendar_sync, metering, dsr, housekeeping)
    application/    use cases + unit-of-work (booking, availability, billing, usage, dsr, …)
    conversation/   turn engine, policy compiler, tool registry/router, state machine, realtime loop
    domain/         pure logic (scheduling, intervals, booking policy, rbac, languages, dates, errors)
    infrastructure/ db (engine/models/repos), rate_limit, redis, outbox dispatcher
    ports/          canonical types + provider protocols (llm, stt, tts, telephony, …)
    adapters/       provider implementations (llm, stt, tts, telephony, voice, messaging, calendar,
                    billing, storage, identity) — the ONLY layer that calls external services

Dependency direction (api/workers → application → domain ← ports; adapters implement ports;
composition.py wires adapters to services) is **VERIFIED** to be followed in practice: adapters use
only httpx/stdlib (no vendor SDK leaks; boto3 only lazily inside storage/s3.py and messaging/ses.py),
and domain/ imports nothing internal. **Caveat (already in KNOWN_ISSUES):** the rule is
convention-only — import-linter is not wired into CI, so regressions are not mechanically caught.

### 2.2 Trust boundaries

- **Internet → edge** — TLS via ngrok (dev); 1 MB request cap (api/main.py :: request_middleware).
- **Provider → edge** — Vapi webhook verify (Authorization: Bearer, hmac.compare_digest in
  webhooks_vapi.py); Razorpay HMAC-SHA256 (adapters/billing/razorpay.py + webhooks_razorpay.py).
- **Edge → app** — tenant resolved server-side (Exotel "to" number → phone_numbers; admin → API key
  or JWT claims).
- **App → DB** — SQLAlchemy parameterized queries; a dedicated app_user role under RLS; owner role
  reserved for trusted paths (infrastructure/db/engine.py, db/migrations/0002).
- **App → LLM lane** — untrusted caller speech; tool allowlist; server-side confirmation gate
  (conversation/agent.py :: guard_reply).

### 2.3 Where design and live path diverge

The architecture docs (doc 00, "Recommended product/model per layer") name **Vapi** as the MVP
voice orchestrator and **streaming STT/LLM/TTS** as the realtime design. **AGENTS.md** overrides
this: the active realtime path is a **custom Exotel AgentStream WebSocket**
(api/routes/agentstream.py → adapters/voice/exotel/agentstream.py) that is non-streaming.
Consequently, the Vapi webhook (webhooks_vapi.py), /v1/agent/turn, adapters/voice/vapi.py,
adapters/voice/livekit/*, conversation/realtime.py :: RealtimeAgent, conversation/policy.py ::
compile_assistant, and scripts/{simulate_vapi_call,provision_vapi_assistant,concurrency_test}.py are
a **second, currently-inactive implementation** (VERIFIED: the running compose has no livekit/
voice-agent container; only api/worker/postgres/redis are up). This duplication is the largest
source of dead code and drift (§6, §10).

---

## 3. Component / module analysis

| Component | Files | Verdict | Notes |
|---|---|---|---|
| API | api/main.py, auth.py, deps.py, routes/* | Solid | Problem+JSON errors, request-id middleware, auth/rate limit; gaps in §6/§7 |
| Live voice path | routes/agentstream.py, adapters/voice/exotel/agentstream.py | Functional but non-streaming | VAD turn detection, serialized turn queue; issues §6 |
| Turn engine | conversation/agent.py | Good core | Tool loop ≤5 rounds + guard; English-only guard is the key defect |
| Policy compiler | conversation/policy.py | Good, partially wiring-dead | Multi-tenant prompt; compile_assistant hardcodes Vapi specifics |
| Tools | conversation/tools/* | Functional, dead metadata | 9 tools; idempotency inline; per-call limits unenforced |
| Application | application/* | Mostly good | Booking/availability complex but correct; dsr partial |
| Domain | domain/* | Mixed | scheduling/intervals/rbac/languages used; booking/dates/state machine dead |
| Infrastructure | infrastructure/* | Good | RLS engine, outbox; housekeeping bug (§6) |
| Workers | workers/* | Adequate | arq + dispatcher task; no DLQ/retry (§6) |
| Adapters | adapters/* | Consistent | httpx everywhere; no circuit breaker (§8) |
| Ports | ports/* | Good contracts | repositories.py protocols half-adopted (§3.1) |

### 3.1 Half-adopted repositories

ports/repositories.py defines 8 repository protocols and infrastructure/db/repositories.py
implements them, but **only SqlCustomerRepository and SqlOutboxRepository are used** (VERIFIED via
symbol search); availability_service / booking_service / tools/router.py inline their SQLAlchemy
queries. Additionally SqlScheduleRepository.get_business_hours diverges from
handle_get_business_hours (the repository omits the doctor_id IS NULL clause for clinic-wide
hours). Result: a dead abstraction layer and two subtly different "clinic hours" semantics.

---

## 4. Critical data / execution flows

### 4.1 Live voice turn (Exotel AgentStream) — the active path

1. Exotel opens wss://<host>/agentstream; on "start", _resolve_tenant_and_setup (route) maps "to" →
   phone_numbers → tenant/business/agent (owner role), then creates Call + Conversation under RLS
   and wires an RLS-scoped execute_tool.
2. "media" chunks are buffered; AgentStreamSession.on_media runs **content VAD** (amplitude
   threshold 500, 500 ms trailing silence) and signals the turn queue.
3. A single asyncio.Queue worker serializes turns (fixes barge-in drop, INC-4).
4. process_turn: trailing 25 s PCM → WAV → Sarvam STT → run_turn (LLM tool loop ≤5 rounds) →
   Sarvam TTS → PCM back. Each stage catches exceptions and returns b"" (silence) on failure.

**Good:** server-derived tenant identity, RLS-scoped tools, serialized turns, per-stage logs.
**Risky:** no WS auth, any-tenant fallback, silent stage failures, non-streaming (§6, §7, §8).

### 4.2 Booking (correctness core)

check_availability → search_slots (pure schedule computation + Redis slot holds) →
book_appointment → book:
- advisory pg_advisory_xact_lock(hashtext(…)) serializes same-doctor+slot bookings;
- the no_double_booking GiST exclusion constraint on (tenant_id, doctor_id, slot &&) is the DB-level
  winner; appointments_one_per_day unique index enforces one-per-day.
- IntegrityError is matched by **constraint name in str(exc.orig)** and mapped to
  ONE_APPOINTMENT_PER_DAY / conflict-with-alternatives.
- Booking + AppointmentBooked@v1 outbox row are written in one transaction.

**VERIFIED by test:** tests/concurrency/test_hundred_calls.py (exactly one winner) passes.
**Gaps:** assert_bookable (min-notice/max-advance/holiday/within-hours) is **not called** on this
path (§6.6); reschedule/cancel policy gaps (§6.7).

### 4.3 Outbox → worker fan-out

AppointmentBooked@v1 → dispatcher (OUTBOX_ROUTES) enqueues send_notification + calendar_sync on
arq; each job is idempotent via processed_events (consumer, dedupe_key).
**Risks:** the dispatcher marks an event DISPATCHED *before* the job runs, and jobs that fail
permanently are not re-dispatched (no attempts/next_retry_at usage) — see §6.5.

### 4.4 Webhook handling (Vapi / Razorpay)

Verify signature → persist webhook_inbox → check processed_events dedupe → apply → ACK.
**Good** (ACK-fast, dedupe, at-least-once). Vapi tool-calls execute tools under RLS.

---

## 5. Dependencies & integrations

**Runtime deps (declared):** FastAPI, Pydantic v2, SQLAlchemy 2 (async), asyncpg, Alembic, uvicorn,
httpx, redis, arq, pydantic-settings, python-dateutil, phonenumbers, structlog, tenacity, pyjwt,
boto3, livekit-agents (+silero), OpenTelemetry stack, pytest/testcontainers/freezegun/hypothesis/
respx/ruff/mypy/types-*.

**Integrations (behind ports):** Gemini + OpenAI-compatible (aihubmix) LLMs; Deepgram/Sarvam STT;
Sarvam/ElevenLabs TTS; Exotel/Plivo telephony; LiveKit voice; WhatsApp Cloud; SES; Google/Microsoft
calendar; Razorpay; Cognito/OIDC JWT.

**Dependency-surface issues (VERIFIED):**

| Issue | Severity | Evidence |
|---|---|---|
| CI installs requirements.txt; Docker installs requirements-lock.txt → two surfaces | P1 | .github/workflows/ci.yml vs deploy/local/api.Dockerfile |
| boto3 in requirements.txt but **absent from the lock** → S3/SES lazy-import raises ImportError at first use in the image | P1 | requirements-lock.txt (grep boto3 → 0); adapters/storage/s3.py :: _get_client, adapters/messaging/ses.py :: _get_client (the "# type: ignore[import-not-found]" confirms ambient absence) |
| openai==2.54.0 pinned in lock but **no code imports openai** (adapter uses httpx) | P3 | adapters/llm/openai.py (imports httpx) |
| tenacity declared in requirements.txt but **never imported** (retry is hand-rolled in LlmRouter) | P3 | symbol search for "import tenacity" → none |

**Note (INFERRED, not a defect):** GitHub Actions has no Postgres/Redis services: block; the test
job relies on tests/conftest.py booting **testcontainers** Postgres 16 + Redis 7 (needs Docker on
the runner — present on ubuntu-latest). This works locally (VERIFIED here) but couples CI to
nested-Docker and uses deprecated testcontainers.postgres/redis import paths (warnings).

---

## 6. Bugs & risks

### 6.1 Multilingual confirmation-gate bypass — **P0 (safety)**

- The deterministic server-side gate guard_reply only matches English surface forms
  (CONFIRM_RE = \b(confirm(ed)?|book(ed)?|reserv(ed)?|all set|all booked)\b).
- The policy **instructs** the model to speak the caller's language and code-mix
  (conversation/policy.py :: build_system_policy HARD RULES: "follow the caller's language at all
  times"), and Agent.languages / domain/languages.py enumerate 12 supported languages
  (en/hi/mr/bn/ta/te/kn/ml/gu/pa/or/ur).
- A fabricated "आपका अपॉइंटमेंट कन्फर्म हो गया है" or Hinglish "aapka booking confirm ho gaya"
  contains no Latin confirm/booked token → the guard returns the text unchanged. This defeats the #1
  non-negotiable invariant ("never speak confirmed without a committed transaction").
- **Evidence:** conversation/agent.py :: CONFIRM_RE + guard_reply; domain/languages.py ::
  SUPPORTED_LANGUAGES. **Test gap:** all guard tests are English-only (tests/unit/test_agent.py
  asserts only "confirmed"/"all booked").

### 6.2 Cross-tenant misroute fallback + unauthenticated voice WebSocket — **P1 (security/isolation)**

- _resolve_tenant_and_setup (route): if the Exotel "to" number doesn't match any active
  PhoneNumber, it falls back to select(PhoneNumber).where(status == "active") — i.e. the **first
  active number of any tenant** (api/routes/agentstream.py, duplicated in webhooks_vapi.py). The
  call, Conversation, and every tool execution then run under a tenant the caller did not dial.
- Compounding, /agentstream **accepts any WebSocket with no authentication or origin check**
  (api/routes/agentstream.py :: agentstream_ws accepts immediately). Anyone who can reach the
  endpoint (dev: ngrok) with a crafted "start.to" can, via the fallback, trigger tool execution in
  an arbitrary tenant.

### 6.3 /v1/agent/turn trusts client-supplied tool results — **P1 (safety, dormant path)**

- api/routes/agent.py :: agent_turn builds ToolResultView(r.tool_name, r.status) **from the HTTP
  body** and hands it to handle_turn; the guard then trusts that status == "success". An
  authenticated (buggy or malicious) integrator can post tool_name="book_appointment",
  status="success" with no committed transaction and obtain "confirmed" text. On the active
  AgentStream path this is safe (tool results are server-derived); this endpoint is the designed
  Vapi integration point and is the weaker of the two.

### 6.4 Zero foreign keys — **P1 (integrity)**

- infrastructure/db/models.py declares **no ForeignKey** and the migrations add **no FOREIGN KEY**
  (VERIFIED via symbol search). All tenant/business/customer/doctor/service/appointment
  cross-references are bare UUID columns. RLS still isolates *by tenant*, but there is **no
  referential integrity** — e.g. an appointment can reference a nonexistent customer/doctor/service
  and orphans are possible. This runs counter to doc §17 rule 5 ("DB constraints … are the
  correctness layer"); the *actually* present DB constraints are unique indexes + the appointment
  exclusion constraint (§9).

### 6.5 Outbox never cleaned (status vocabulary bug) — **P2 (→ P1 at scale)**

- The dispatcher sets event.status = "DISPATCHED"; workers/jobs/housekeeping.py deletes only
  status == "DONE" rows — a state **nothing ever sets**. Outbox rows therefore accumulate
  unboundedly (only processed_events is cleaned).
- The dispatcher's attempts/next_retry_at columns are never used: a job that fails permanently
  after enqueue is **silently lost** (event already DISPATCHED, never re-fetched). No dead-letter.

### 6.6 Unenforced domain validity rules (defensive layer is dead) — **P1 (defense-in-depth)**

- domain/booking.py :: assert_bookable (min-notice, max-advance, holiday, inside-working-hours) is
  **never called** (VERIFIED). Booking correctness therefore rests entirely on compute_slots
  pre-generating valid slots + the hold token + the exclusion constraint. The domain error
  subclasses (TooSoon/TooFarAhead/OnHoliday/OutsideWorkingHours) are correspondingly dead on the
  live path.

### 6.7 Reschedule/cancel gaps — **P2**

- handle_reschedule_appointment (conversation/tools/router.py) does **not** reapply assert_bookable
  (min-notice/max-advance), and does not refresh or release the old hold token.
- handle_cancel_appointment identifies a same-day appointment by caller phone + date and takes
  .first() — a caller with multiple same-day appointments cancels an arbitrary one.

### 6.8 Silent failure of tools and of the global handler — **P2 (operability)**

- conversation/tools/router.py :: execute_tool "except Exception:" → ToolStatus.UNAVAILABLE
  **without logging** the exception (only a counter/span status). Root-causing a production tool
  failure is impossible from logs.
- api/main.py :: global_exception_handler returns a 500 problem but does **not log** the exception.

### 6.9 run_turn tool-loop exhaustion — **P3**

- If all MAX_TOOL_ROUNDS = 5 rounds produce tool calls, the loop exits with reply_text = None
  (= silence returned to the caller) and drops the final tool results. Degradation, not a crash.

---

## 7. Security issues

| # | Issue | Severity | Evidence |
|---|---|---|---|
| S1 | Confirmation gate bypassed in non-English (see §6.1) | **P0** | conversation/agent.py :: CONFIRM_RE |
| S2 | Any-tenant fallback + unauthenticated voice WS (see §6.2) | **P1** | api/routes/agentstream.py |
| S3 | /v1/agent/turn trusts client tool_results (see §6.3) | **P1** | api/routes/agent.py :: agent_turn |
| S4 | Hardcoded secrets in compose: LIVEKIT_API_KEY=devkey / LIVEKIT_API_SECRET=secret, POSTGRES_PASSWORD=app | P2 | docker-compose.yml (dev-only, present in-repo) |
| S5 | app_user_password fail-open default "app_user_dev_only" in config.py and db/migrations/0002 (os.environ.get("APP_USER_PASSWORD", "app_user_dev_only")) — if unset in prod, the RLS role has a well-known password | P2 | config.py :: Settings.app_user_password, db/migrations/0002 |
| S6 | Rate limiting keyed on request.client.host with no X-Forwarded-For handling → behind ALB/ngrok all clients share one key | P2 | api/auth.py :: client_ip, webhooks_vapi.py :: _client_ip |
| S7 | Dynamic os.environ read outside config.py (calendar token resolver) — violates AGENTS.md rule | P2 | composition.py :: EnvCalendarCredentialResolver.resolve |
| S8 | Prompt injection: sanitize_tenant_string applied only to persona/name/address — doctors/services/holidays/hours flow into the prompt unsanitized; tenant config is untrusted input | P2 | conversation/policy.py :: build_system_policy |
| S9 | Billing tenant resolution trusts notes.tenant_id from the webhook payload (forged/corrupt provider event → write to arbitrary tenant) | P2 | application/billing_service.py :: _resolve_tenant_id |
| S10 | SecurityEvent.source_ip is Postgres INET but client_ip() can return "unknown" → invalid inet syntax on insert | P3 | models.py :: SecurityEvent, api/auth.py :: client_ip |
| S11 | search_customers / get_call return full transcript_text with no redaction (tenant-scoped; PHI at API layer) | P3 | api/routes/admin.py |
| S12 | check_availability/get_service_price embed caller service_name into ILIKE '%…%' (parameterized → no SQLi, but wildcard pollution) | P3 | conversation/tools/router.py |

**Positives (VERIFIED):** secrets via pydantic-settings; structlog redaction masks secret/token/
password/authorization/api_key and E.164 phones (logging.py :: _redact_dict); API keys stored as
SHA-256 hashes (api_key_service.py); JWT verified by issuer+audience+JWKS (adapters/identity/
jwt_jwks.py); webhook HMAC verify + raw-body dedupe (webhooks_vapi.py, webhooks_razorpay.py);
four-layer tenant isolation incl. RLS exercised by tests/security/test_rls_isolation.py.

---

## 8. Performance / reliability issues

| # | Issue | Severity | Evidence |
|---|---|---|---|
| P1 | **Non-streaming, sequential voice pipeline** — one-shot STT→LLM→TTS; measured 5–30 s/turn; LLM dominant. Streaming design exists but unimplemented | **P1** | KNOWN_ISSUES.md, adapters/voice/exotel/agentstream.py :: process_turn, docs/architecture/02 |
| P2 | New httpx.AsyncClient **per turn** in LLM/STT/TTS → no connection reuse/TLS resumption | P2 | adapters/llm/{gemini,openai}.py, adapters/stt/sarvam.py, adapters/tts/sarvam.py |
| P3 | **No circuit breaker** anywhere; retry budget exists only for LLM (LlmRouter). STT/TTS/telephony/calendar calls are single-shot and fail the turn silently | P2 | doc §17 rule 9 vs adapters/llm/router.py (LLM only) |
| P4 | Unbounded in-turn audio buffer: a caller who talks continuously grows the buffer at ~32 KB/s until a silence | P3 | agentstream.py :: on_media |
| P5 | N+1 queries in slot search: per existing appointment a session.get(Service) | P2 | application/availability_service.py :: slots_for_day |
| P6 | Hold-token reuse across callers: two callers offered the same slot get the same token; first to book wins (no double-booking, but misleading offers) | P3 | availability_service.py (set_hold NX + read-existing) |
| P7 | Per-request RedisClient/limiter construction and limiter._redis.close() (private-attr) → connection churn | P3 | api/auth.py, webhooks_*.py, infrastructure/rate_limit.py |
| P8 | Outbox dispatcher polls every 2 s and marks DISPATCHED before job completion; no retry/dead-letter (§6.5) | P2 | infrastructure/outbox/dispatcher.py, workers/main.py |
| P9 | on_shutdown cancels the dispatcher task without awaiting/cleanup | P3 | workers/main.py :: on_shutdown |

---

## 9. Testing gaps

Coverage is **good for a prototype** (204 passing incl. RLS isolation and concurrency single-winner),
but:

1. **No WebSocket-route test.** tests/unit/test_agentstream.py tests only AgentStreamSession (VAD +
   process_turn); agentstream_ws, tenant resolution, and the any-tenant fallback have **zero**
   coverage (VERIFIED: no test imports the route).
2. **English-only guard tests.** tests/unit/test_agent.py asserts English "confirmed"/"all booked"
   only; the multilingual bypass (§6.1) is untested.
3. **Tests for dead code.** test_dates.py, test_state_machine.py, test_realtime.py,
   test_livekit_plugins.py, test_scheduling.py exercise modules unused by the live path — false
   coverage signal.
4. **No test of reschedule policy**, of the DISPATCHED/DONE housekeeping vocabulary bug, or that
   S3/SES import boto3 in a lock-built image.
5. **No non-IST tenant test** — the one-per-day index hardcodes 'Asia/Kolkata' (§10).
6. **Eval harness is tiny** — evals/dataset/core.jsonl has 8 cases; no non-English cases.
7. **CI status UNVERIFIED in-repo** — single git commit, no recorded CI run; local pytest
   (VERIFIED here) is the only demonstrated evidence.

---

## 10. Technical debt

**Dead / duplicated code (VERIFIED via symbol search):**

| Symbol | Location | Why dead |
|---|---|---|
| ToolExecutionService | application/tool_execution_service.py | Duplicate of tools/router.py :: execute_tool idempotency+record; no importers |
| ToolDef.handler / state_changing / per_call_limit | conversation/tools/registry.py | Declared on every tool; never enforced/read (handlers live in router.HANDLERS) |
| assert_bookable + error subclasses | domain/booking.py, domain/errors.py | Never called on live path (§6.6) |
| State / TRANSITIONS / StateRecorder | conversation/state_machine.py | No importers; Conversation.state never transitioned on live path |
| dates.py (ist_today, resolve_relative) | domain/dates.py | Imported only by tests/unit/test_dates.py |
| RealtimeAgent | conversation/realtime.py | Only reachable via unused composition.build_realtime_agent |
| compile_assistant | conversation/policy.py | Only used by scripts/provision_vapi_assistant.py (Vapi path) |
| CallEvent model | models.py | Never inserted/queried |
| CanonicalToolCall, CanonicalCallEvent | ports/canonical.py | No usage |
| appointment_to_dict | infrastructure/db/mappers.py | No usage |
| normalize_phone | conversation/tools/schemas.py | No usage |
| Vapi/LiveKit path + adapters/voice/exotel/worker.py | adapters/voice/* | Second, inactive implementation (§2.3); exotel/worker.py (port 5001) still uses old gap-based silence logic |
| SqlTenant/SqlSchedule/SqlAppointmentRepository + entity ports | repositories.py, ports/repositories.py | Half-adopted pattern (§3.1) |

**Other debt:**

- **Type-checking carve-out:** pyproject.toml disables ~13 mypy error codes for
  adapters/voice/{livekit,exotel}/* — the most complex realtime code is the least typed.
- **Hardcoded one-per-day timezone:** appointments_one_per_day index bakes AT TIME ZONE
  'Asia/Kolkata' (models.py :: Appointment) despite per-tenant Tenant.timezone.
- **Constraint-name string matching:** booking maps IntegrityError by substringing str(exc.orig)
  for "no_double_booking"/"exclusion" — fragile across PG versions/locales.
- **Prompt sanitization asymmetry** (§S8) and policy.py:17 raw print() (known INC-7).
- **Two cost/slot representations:** Appointment.slot (with buffer_after) vs start_at/end_at plus
  manual buffers in availability_service — possible double-counting of buffer time.
- **.env.example drift is partially overstated in KNOWN_ISSUES** — the file *does* document
  SARVAM_*/STT_PROVIDER/TTS_PROVIDER/Exotel keys, but with **stale values** (saarika:v2 → v2.5,
  bulbul:v1 → v3, SARVAM_VOICE=meera → ishita, gemini-2.5-flash → gemini-3.6-flash);
  OPENAI_BASE_URL is genuinely missing.

---

## 11. Documentation gaps

The documentation set is **excellent and unusually self-aware** (index, ADRs, incidents, timeline,
known-issues, build package, testing/security/operations). Remaining gaps:

1. **Stale "no commit history" claim.** docs/TIMELINE.md and docs/CHANGELOG.md say the repo "has no
   git commit history"; VERIFIED now: exactly one commit (18a00bb "Initial commit"), plus
   uncommitted edits to KNOWN_ISSUES.md/README.md and untracked docs/features/.
2. **Design/reality divergence not flagged prominently** — doc 00 recommends Vapi + streaming while
   the implemented live path is a custom non-streaming Exotel WebSocket (AGENTS.md documents it, but
   the 56-section spec still reads as the target that doesn't match the code).
3. **Enforcement surface overstated** — docs cite import-linter, per-tool limits, assert_bookable-
   style checks, and a state machine as if present; these are convention/dead (§6.6, §10).
4. **No production deployment material in-repo** — deploy/ has only local/api.Dockerfile; no
   Terraform/ECS/staging-prod (noted UNVERIFIED in KNOWN_ISSUES, but build docs imply Phases reach
   deployment).
5. **No doc of the two dependency surfaces** (requirements.txt vs requirements-lock.txt) or their
   drift (boto3 missing from lock).
6. **Eval/coverage story under-documented** relative to actual size (8-case dataset).
7. **docs/features/latency-streaming-pipeline.md** (untracked) is the detailed fix plan for the top
   performance issue — should be linked from KNOWN_ISSUES if canonical.

---

## 12. Recommended improvements

Ordered by leverage (map to §13):

1. **Language-aware confirmation gate (fix §6.1).** Complement English CONFIRM_RE with a 12-language
   lexicon, or enforce at the tool-result layer (assert book_appointment.status == success for any
   confirmation-like token; honor must_not_claim_confirmed). Add non-English guard tests.
2. **Close the tenant/resolution trust gap (§6.2).** Remove the any-tenant fallback (decline unknown
   "to"), and require Exotel-side auth/origin validation on /agentstream. Add a route-level test.
3. **Fix /v1/agent/turn trust (§6.3).** Server-side tool status must be authoritative: execute tools
   server-side here (as the active path does) or re-verify status against tool_executions before guard.
4. **Reconcile dependencies & enable S3/SES in the image.** Add boto3 to requirements-lock.txt (or
   build image from the CI file); drop openai/tenacity if unused (or start using them); pin CI to lock.
5. **Declare foreign keys** (tenant_id + intra-tenant composite FKs) so referential integrity is
   real; back-fill any orphans.
6. **Re-wire or delete the dead defensive layers.** Call assert_bookable in book/reschedule, enforce
   per_call_limit, drive Conversation.state via the state machine — or delete them so the true
   enforcement surface is visible. Record a decision.
7. **Fix outbox lifecycle.** Use attempts/next_retry_at (backoff), DISPATCHED→DONE after job ack, and
   make housekeeping delete DONE (or DISPATCHED with completion signal). Never lose a job silently.
8. **Restore logging** on tool UNAVAILABLE and in the global 500 handler.
9. **Reuse HTTP clients** (module-level httpx.AsyncClient with lifecycle) to remove per-turn handshake.
10. **Start the streaming pipeline** (docs/features/latency-streaming-pipeline.md) and add a circuit
    breaker to non-LLM adapters per rule 9.
11. **Fix one-per-day timezone** to use tenant.timezone; add a non-IST test.
12. **Tighten mypy for voice adapters** (remove per-file overrides incrementally).
13. **Expand eval dataset** incl. non-English/Hinglish fabricated-confirmation cases.

---

## 13. Prioritized roadmap

**P0 — first (correctness/safety):**
1. Language-aware confirmation gate + non-English tests (§6.1).
2. Remove any-tenant fallback + authenticate /agentstream; add route test (§6.2).
3. Make /v1/agent/turn guard trust server-derived tool status (§6.3).

**P1 — next (isolation/integrity/operability):**
4. Add foreign keys (tenant_id + composite) and back-fill orphans.
5. Reconcile requirements.txt/lock; add boto3 to the image; build CI and Docker from one pinned source.
6. Fix outbox lifecycle/retry/dead-letter + housekeeping vocabulary.
7. Log tool/global failures; wire assert_bookable + per_call_limit (or delete them with a DECISION).
8. Reuse HTTP clients; add circuit breaker to STT/TTS/telephony/calendar.

**P2 — harden for scale/cost:**
9. Streaming STT/LLM/TTS pipeline (sub-1 s target); non-reasoning model for latency.
10. Remove N+1 in slot search; decide slot-hold contention semantics.
11. Fix one-per-day tenant timezone; non-IST test.
12. Reschedule policy re-check + hold refresh/release; deterministic cancel selection.
13. Rate-limit respect X-Forwarded-For; app_user_password fail-closed in non-dev env.

**P3 — hygiene:**
14. Delete/sync dead code cluster (§10); remove or repoint tests covering dead modules.
15. Replace policy.py print() with structlog; fix .env.example values + add OPENAI_BASE_URL; refresh
    "no commit history" doc claims; drop unused deps (openai, tenacity); tighten mypy overrides;
    expand eval dataset; fix SecurityEvent "unknown" inet path.

---

## 14. Open questions / uncertainties

1. **Has CI ever run?** One commit and no stored CI evidence; GitHub host/actions not inspectable
   from the tree. Online CI green-ness UNVERIFIED (local pytest here is VERIFIED green).
2. **Is /v1/agent/turn + the Vapi webhook still the "de-Vapi" bridge, or fully retired?** AGENTS.md
   says Exotel AgentStream is active; the Vapi rail is still substantial.
3. **Why is boto3 absent from the lock yet present in requirements.txt?** S3/SES has likely never
   run from the container (lazy imports hide the break).
4. **Why do all domain/languages.py voices map to "meera"**, and config to a single "ishita"? The
   per-language voice mapping appears to be a placeholder needing provider verification.
5. **Were assert_bookable, the state machine, and per_call_limit intended live or deferred?** Docs
   imply live, code shows dead; a product-owner decision is needed (delete vs. wire).
6. **Production hardening status** — Terraform/ECS/Secrets-Manager designed (doc 12) but absent
   from-repo; deployment may exist off-repo.
7. **Correct canonical STT language cue** — live path hardcodes settings.livekit_language (en-IN)
   while the policy follows the caller; whether provider detected_language should drive
   detect_language() is unresolved.

