# CHANGELOG.md

The repository has **no commit history** (VERIFIED). This changelog records the cumulative state
and the changes made during the 2026-08-21 live-voice/booking session. Format:
`What changed → Why → Evidence → Result` (summary; full rationale in `DECISIONS.md`, incidents in
`INCIDENTS.md`).

## 2026-08-31 — Receptionist test runner (Slice 2)

- **Migration 0013 (VERIFIED)** — `receptionist_test_runs` (RLS + FORCE, tenant-scoped, idempotency
  unique key, version/time indexes).
- **Domain (VERIFIED)** — `receptionist_test_service.py` (scenarios, state machine QUEUED→RUNNING→
  COMPLETED/FAILED/CANCELLED, idempotent create, version validation) + `receptionist_test_executor.py`
  (renders the real `build_system_policy` from the exact version snapshot, runs `handle_turn` with a
  timeout, deterministic checks, no side effects — test mode never executes tools).
- **API (VERIFIED)** — `POST /test-runs`, `GET /test-runs`, `GET /test-runs/{id}`,
  `POST /test-runs/{id}/cancel`, gated by new `receptionist:test` capability. Background executor
  runs in-process (documented: not durable across API restarts).
- **Frontend (VERIFIED)** — version picker + scenario/custom input + live polling → result
  (score/checks/transcript) in the test modal; "Recent tests" history on the Receptionist page.
- **Tests (VERIFIED)** — 6 API tests (create/list/idempotency/version-validation/tenant-isolation/
  transitions) + 3 executor tests (LLM-unavailable → TEST_UNAVAILABLE, completes, timeout). Full
  `tests/api` 72 passed; `ruff` + `mypy --strict` clean; vitest 49 passed; lint/typecheck/build clean.
- **Live (VERIFIED)** — migration 0013 applied; create→QUEUED→(executor)→COMPLETED with a real
  deterministic result from the live LLM.

## 2026-08-31 — Receptionist versioning (Slice 1)

- **Migration 0012 (VERIFIED)** — `receptionist_versions` (tenant-scoped, RLS + `FORCE`, partial
  unique indexes for one DRAFT and one PUBLISHED per tenant).
- **Domain (VERIFIED)** — `application/receptionist_version_service.py`: save-draft (upsert),
  publish (archive current → new immutable PUBLISHED), rollback (archive → republish a past
  snapshot), with a minimal validation gate. Snapshot JSON model.
- **API (VERIFIED)** — `routes/receptionist.py`: `GET /versions`, `GET /versions/{id}`,
  `PUT /draft`, `POST /publish`, `POST /versions/{id}/rollback`, gated by `policy:publish`.
- **Frontend (VERIFIED)** — versioning schema + `realApi` methods; Receptionist page gains
  Save-draft / Publish buttons + a version-history card with rollback (live mode).
- **Tests (VERIFIED)** — `tests/api/test_receptionist_versions.py` (4) incl. draft→publish→rollback
  and tenant isolation; full `tests/api` 63 passed; `ruff` + `mypy --strict` clean; vitest 48 passed;
  lint/typecheck/build clean. Live curl: save→publish→versions [PUBLISHED, DRAFT].
- **Fix** — raised test-only `admin_rate_limit_per_minute` (suite exceeds prod 60/min across tests).

Known limitation: publishing creates an immutable versioned snapshot but does not yet apply it back
to the runtime `Agent`/`BusinessHour`/`Service` (apply step is a later slice).

## 2026-08-30 — Workspace read models (Phase F) + `/me`

- **Backend (VERIFIED)** — `src/receptionist/api/routes/workspace.py`: `GET /v1/admin/me`
  (role + permissions — closes the frontend RBAC gap), `/team` (User+Membership), `/phone-numbers`
  (PhoneNumber), `/billing` (Subscription/Invoice/UsageRecord), `/settings` (Tenant/Business),
  `/integrations` (CalendarConnection), `/receptionist` (Agent/BusinessHour/Service read model).
  All RLS-scoped with capability checks. `tests/api/test_workspace.py` (6) — full `tests/api` 59
  passed; `ruff` + `mypy --strict` clean.
- **Frontend (VERIFIED)** — Zod schemas + `realApi` methods + mappers for all seven; Team, Phone
  numbers, Billing, Settings, Integrations and Receptionist pages now serve real data in live mode
  (removed their "not backed" gates). `TeamRole` widened to backend roles. Vitest 48 passed;
  `lint`/`typecheck`/`build` clean; live curl confirms all seven endpoints 200.

Still not backed: Knowledge (no table), Automations (no table), Receptionist **versioning/
publish/rollback** (needs a migration), and the real receptionist **test runner**.

## 2026-08-30 — Realtime SSE (Phase B)

True server-push replaces 3s polling for the Live screen.

- **Backend (VERIFIED)** — `GET /v1/admin/live/stream` (SSE, `text/event-stream`), tenant-scoped and
  authenticated, emits `snapshot` events every 2s from the authoritative live-call query. Extracted
  `_stream_events` generator for direct testing. `tests/api/test_live.py` (2 new: snapshot emission,
  401) — full `tests/api` 53 passed; `ruff` + `mypy --strict` clean.
- **BFF (VERIFIED)** — `/api/bff/[...path]` now streams `text/event-stream` responses through
  (auth header attached from the HttpOnly cookie). Verified end-to-end: login → BFF SSE stream
  returns live snapshots.
- **Frontend (VERIFIED)** — Live page subscribes via `EventSource`, validates each snapshot with
  `RealLiveSnapshotSchema` (Zod), tracks `connecting/open/reconnecting` and renders an honest
  "Reconnecting" state instead of a stale green "Live". Snapshot model is self-reconciling on
  reconnect. Vitest 43 passed; `lint`/`typecheck`/`build` clean.

Remaining realtime gap: snapshots are server-push but not event-delta (no Redis pub/sub from
AgentStream sessions yet); transcript deltas still pending that wiring.

## 2026-08-30 — Inbox read model + PRC-1 readiness report

- **Inbox backend (VERIFIED)** — `GET /v1/admin/conversations` (+ `/{id}` detail with messages +
  call transcript) over the existing `Conversation`/`Message`/`Call`/`Customer` models, RLS-scoped.
  `tests/api/test_inbox.py` (5); full `tests/api` 51 passed; `ruff` + `mypy --strict` clean.
- **Frontend (VERIFIED)** — `RealConversationSchema`/`RealConversationDetailSchema`,
  `mapRealConversation(Detail)`; Inbox page serves real conversations in live mode (list + lazy
  detail). Vitest 43 passed; `lint`/`typecheck`/`build` clean.
- **Report** — `docs/architecture/19-production-readiness.md`: honest PASS/PARTIAL/FAIL matrix with
  evidence + ranked remaining work.

## 2026-08-30 — Analytics read model + customers/appointments enrichment + demo hygiene

Completes the Phase-2 core backend integration: every backend-backed screen now serves real data.

- **Analytics (VERIFIED)** — `GET /v1/admin/analytics/summary` (`routes/analytics.py`): calls/
  appointments totals + deltas, conversion, revenue (₹ from service prices), failed actions, avg
  tool latency, 30-day calls trend, funnel — under RLS. `tests/api/test_analytics.py` (3).
- **Customers + Appointments enrichment (VERIFIED)** — `/v1/admin/customers` now returns
  `created_at`, `notes`, `calls_count`, `appointments_count` (correlated subqueries);
  `/v1/admin/appointments` returns `customer_name`/`service_name`/`doctor_name` (joins), `booked_by`
  (from `source`), `confirmation_status`. `tests/api/test_customers_appointments.py` (2).
- **Frontend (VERIFIED)** — `mapRealAnalytics`/`mapRealAppointment`/`mapRealCustomer`; Analytics,
  Customers and Appointments pages fetch real data in live mode. Mock-only screens (Inbox, Knowledge,
  Receptionist, Automations, Integrations, Phone numbers, Team, Billing, Settings) now render an
  explicit "not backed by the API yet" state in live mode instead of silently showing mock data.
- **Demo-data hygiene (VERIFIED)** — `scripts/cleanup_stuck_calls.py` (`make cleanup-calls`)
  transitions stale non-terminal calls (>6h) to `FAILED`/`ENDED`. Ran against the demo DB: 99 stuck
  `RINGING` calls closed; `/v1/admin/live` dropped 102 → 3, answer-rate no longer misleading.
- **Tests (VERIFIED)** — `tests/api` 46 passed; vitest 41 passed; `ruff` + `mypy --strict` clean;
  frontend `lint`/`typecheck`/`build` clean.

## 2026-08-30 — Live read model (`GET /v1/admin/live`)

- **Backend (VERIFIED)** — `src/receptionist/api/routes/live.py`: live calls (status not ended) with
  caller name/phone, status, `started_at`, server-computed `elapsed_seconds`, under RLS (`call:read`).
  `tests/api/test_live.py` (3 tests); full `tests/api` suite 41 passed; `ruff` + `mypy --strict` clean.
- **Frontend (VERIFIED)** — `RealLiveCallSchema` + `realApi.listLiveCalls()` + `mapRealLiveCall`;
  Live page fetches real calls in live mode (3s polling via refetch interval) and computes elapsed
  from the real `started_at` (no fake ticker). Transcript/actions show honest "not available yet"
  states in live mode. Vitest 36 passed; lint/typecheck/build clean.

## 2026-08-30 — Calls enrichment + live Calls page

- **Backend (VERIFIED)** — `GET /v1/admin/calls` and `/calls/{id}` now return direction,
  `caller_phone_e164`, caller name (resolved via `Customer` join on phone), `started_at`/`ended_at`,
  `duration_seconds`, `outcome`, `summary`; detail keeps `transcript`. `tests/api/test_calls.py`
  (4 tests); full `tests/api` suite 38 passed; `ruff` + `mypy --strict` clean.
- **Frontend (VERIFIED)** — `RealCallSchema`/`RealCallDetailSchema` widened; `mapCallStatus`,
  `mapRealCall`, `mapRealCallDetail`; Calls page fetches real calls in `NEXT_PUBLIC_API_MODE=live`
  with client-side status/search filtering (intent/sentiment filters disabled in live — not
  backend-backed). `Call.startedAt` made optional; vitest 34 passed; lint/typecheck/build clean.

## 2026-08-30 — Overview read model (`GET /v1/admin/overview`)

First production read model (doc 19) + frontend integration, proving the live path end-to-end.

- **Backend (VERIFIED)** — `src/receptionist/api/routes/overview.py`: server-side aggregates
  (calls today, answer rate, appointments today, leads today, live-call count, hourly activity,
  deltas vs yesterday) computed under RLS; IST day boundaries from tenant timezone. Registered in
  `main.py`. Requires `call:read` + `appointment:read` + `customer:read`.
- **Tests (VERIFIED)** — `tests/api/test_overview.py` (3: auth required, aggregation, tenant
  isolation). Full `tests/api` suite green (34 passed). `ruff` + `mypy --strict` clean.
- **Frontend (VERIFIED)** — `RealOverviewSchema` (Zod), `realApi.getOverview()`,
  `mapRealOverview()` (real → `OverviewData`), Overview page branches to the real client in
  `NEXT_PUBLIC_API_MODE=live`. Vitest 30 passing.
- **Live observation** — the demo DB contains ~102 stuck `RINGING` calls (100-concurrent-booking
  test artifacts), so `answer_rate_pct`/`live_calls` are honest-but-ugly (0% / 102). This is correct
  behaviour (backend truth, no fabrication), and exposes a demo-data hygiene item.

## 2026-08-30 — Frontend production hardening (Phase 1 foundation)

Auth/session/tenant/authorization/API/observability foundation for the `web/` app, wired to the real
FastAPI backend. No silent mock fallback; mock remains an explicit `NEXT_PUBLIC_API_MODE=mock` dev
mode. Contract map: `docs/architecture/18-frontend-backend-contract.md`.

- **Environments (VERIFIED)** — `lib/env.ts` (zod-validated) + `.env.example`; public
  `NEXT_PUBLIC_*` vs server-only `API_INTERNAL_URL`/`SESSION_SECRET`. No hardcoded URLs.
- **Auth (VERIFIED against live backend)** — `lib/auth/{permissions,cookies,auth-context}.tsx`;
  `POST /api/auth/login` sets an HttpOnly/SameSite cookie (Secure in prod), `/api/auth/logout`
  clears it, `/api/auth/session` reads it; `middleware.ts` protects private routes in live mode
  (VERIFIED: `/` → 307 `/login?next=/`, login → 200). `can(permission)` capability model mirrors
  `domain/rbac.py` (owner/admin/staff/viewer).
- **API layer (VERIFIED)** — `lib/api/http.ts` (request-id, timeout, AbortSignal, JSON),
  `lib/api/errors.ts` (normalized `ApiError` + RFC-7807 mapping + retryable classification),
  `lib/api/schemas.ts` (Zod runtime validation), `lib/api/real.ts` (typed client for
  calls/customers/appointments/usage/tool-executions/cancel), BFF proxy
  `/api/bff/[...path]` that attaches the auth header from the cookie and propagates `X-Request-ID`.
- **Server state** — TanStack Query provider (`components/providers.tsx`) with stale/retry policy
  keyed off `ApiError.retryable`.
- **Verification (VERIFIED)** — curl E2E: login → session (`role: admin`) → BFF `/v1/admin/calls`
  (real data) → 401 without cookie → logout; `npm run test` (vitest, 28 passing: errors/permissions/
  cookies/schemas/format), `lint`, `typecheck`, `build` all clean.

Remaining (next tranches): backend read models (`/overview`, `/analytics/summary`, `/live`,
enriched `/calls/{id}`), realtime SSE/WS, feature-by-feature TanStack Query migration, error
boundaries, Playwright E2E + visual regression, and the mobile pass.

## 2026-08-30 — Premium SaaS frontend (Foundation + Overview + Calls)

New `web/` app (Next.js 16 + TypeScript + Tailwind + shadcn-style UI + Framer Motion + Lucide +
Recharts + Sonner). First deliverable of the product frontend spec (docs prompt §1–64).

- **Scope (VERIFIED)** — app shell (persistent 248px sidebar + header + ⌘K command palette +
  toasts + keyboard shortcuts), Overview dashboard (KPI row, call-activity chart with Today/7d/30d,
  "What your receptionist did", "Needs your attention", "Live now"), Calls (filterable/searchable
  list + call-detail drawer with Overview/Transcript/Timeline/Actions/Customer tabs and a waveform
  audio player with transcript sync), Customers (lightweight CRM + detail drawer), Appointments
  (day/week/month calendar + detail panel), Inbox (3-column conversation workspace + customer
  context), Knowledge (sources + unanswered-questions loop), Analytics (business + AI-quality),
  Receptionist (personality/voice/languages/skills/business-hours/transfer/after-hours config +
  simulated test experience with score/issues), Automations (trigger→action workflow builder),
  Live calls (live-transcript monitoring), Integrations / Phone numbers / Team / Billing / Settings
  (workspace config), and a guided 7-step Onboarding flow. All 18 routes built.
- **Design system (VERIFIED)** — centralised tokens in `app/globals.css` (teal brand accent, neutral
  surfaces, semantic success/warning/error, dark-mode variables, radius/motion/shadows); reusable
  primitives in `components/ui`.
- **Data layer (UNVERIFIED against backend)** — `lib/api/client.ts` exposes a typed async client
  backed by realistic mock data (`lib/api/mock.ts`, aligned to the `SmileCare Dental` seed: agent
  "Asha", Dr. Mehta / Dr. Rao, seed services/prices). NOT yet wired to `/v1/admin` — swap the mock
  implementation for HTTP later; the existing `/v1/admin` surface (appointments/calls/customers/
  usage/tool-executions) is far narrower than the UI requires.
- **Verification (VERIFIED)** — `npm run lint`, `npm run typecheck`, `npm run build` all clean;
  production server smoke-tested (all 18 routes 200, unknown 404).
- **Run** — `cd web && npm run dev` (or `npm run build && npm run start`). No backend dependency.

## 2026-08-30 — "Plivo-level" voice polish (Phases 0–6)

Multi-phase pass to close the gap toward a Plivo-class agent. All unit (552) + db/integration/api
(77) + concurrency (1) tests green; `ruff` clean; `mypy` clean except pre-existing boto3 stubs.

- **Phase 0 — LLM reliability (VERIFIED)** — `.env` had three `LLM_PROVIDER` blocks (last-wins
  Groq), causing 429 → failover → Gemini 17 s timeouts. Set `LLM_PROVIDER=openai`,
  `OPENAI_MODEL=deepseek-v4-flash` (non-reasoning, fast, verified tool-calling via aihubmix
  `/v1/models` probe), fallback `gemini`. Hardened `LlmRouter` with a 10 s post-failover cooldown so
  a rate-limited primary isn't hammered every turn.
- **Phase 1 — Barge-in/turn-taking** — `TurnPipeline.set_interruption`; `AgentStreamSession` now
  creates a fresh live `Interruption` per turn and requests it on caller voice onset; the route
  stops streaming and emits Exotel `clear` when interrupted (tested).
- **Phase 2 — Semantic VAD** — added `voice_silence_ms=700` + `voice_adaptive_floor_ms=400`
  settings (wired into `AgentStreamSession`) to stop fragmenting caller speech into 2–9 char turns.
- **Phase 3 — Echo/track filtering** — the route drops inbound media tagged `outbound` (Exotel
  extended Track=both), with the timing mute kept as fallback.
- **Phase 4 — Language choice** — greeting now offers English/Hindi/Telugu; `detect_language` +
  `AgentStreamSession.switch_language` switch STT+TTS on the first caller turn (tested).
- **Phase 5 — Booking polish** — policy caps replies to ~20 words and instructs `transfer_to_human`
  (tool already existed in the registry).
- **Phase 6 — Latency** — non-reasoning `deepseek-v4-flash` primary (fast, reliable tool calls).

## 2026-08-30 — Gemini tool-result role fix (booking "confusion")

- **Symptom (VERIFIED)** — after a tool call, `agentstream_turn_failed` with
  `gemini error 400: Role 'function' is not supported`; Groq (primary) was rate-limited, failed
  over to Gemini, and the tool-result message crashed the turn.
- **Root cause (VERIFIED)** — the Gemini adapter translated canonical `tool`-role history entries to
  the legacy `role: "function"`; Gemini 3.6+ rejects that role (valid roles now: USER/MODEL/etc.),
  and requires the `id` in `functionResponse`/`functionCall`.
- **Change →** `_to_gemini_content` now emits tool results as a `user` turn with `functionResponse`
  (and carries `id`). Evidence: `tests/unit/test_llm_adapters.py` (1 new) — 8 passed.

## 2026-08-30 — Exotel live-call fixes (8 kHz, echo loop, greeting, number)

- **8 kHz negotiated → robotic voice (VERIFIED)** — the new Exotel Voicebot applet defaults to
  8 kHz (vs. the 16 kHz the pipeline was built for). `on_start` updated the session/engine rate but
  not the `TurnPipeline`, so outbound TTS stayed 16 kHz and played 2× slow. Fix: added
  `TurnPipeline.set_sample_rate` and call it on negotiation; also feed the VAD engine the
  *original* (un-resampled) PCM so silence timing doesn't skew. Evidence: 4 new unit tests.
- **Echo loop / "keeps repeating" (VERIFIED)** — Exotel `Track=both` (default) replays the bot's own
  audio into the inbound stream, so the bot transcribed its own reply and answered itself forever.
  Fix: echo/barge-in gate — `on_media` ignores inbound audio while the bot is speaking
  (`note_outbound`) plus a 0.4 s tail. Evidence: 2 new unit tests.
- **No greeting (VERIFIED)** — the live path never greeted the caller. Fix: after tenant
  resolution, synthesize + send the `general_inquiry` template. Evidence: route test.
- **New ExoPhone number unseeded → "can't book" (VERIFIED)** — caller reached `04048217451`, which
  had no `phone_numbers` row, so `_resolve_tenant_and_setup` returned `None` (`agentstream_no_number`)
  → no tools, no templates, no greeting. Fix: seeded `+914048217451` in `scripts/seed_demo.py`.

## 2026-08-30 — `/agentstream` auth: accept token from `start.custom_parameters`

- **Symptom (VERIFIED)** — live calls lifted then hung up ~3 s later; logs showed repeated
  `agentstream_auth_failed` + `WebSocket /agentstream` 403 with **no** `?token=` query string.
- **Root cause (VERIFIED)** — Exotel's Voicebot/Stream applet strips the query string from the
  WebSocket handshake and re-delivers it in the `start` event as `custom_parameters`
  (confirmed via ngrok request inspection: bare `/agentstream` for every real call, while a probe
  with `?token=` was accepted). The server only checked `ws.query_params["token"]` (ADR-003), so
  every applet-configured call failed closed.
- **Change →** `/agentstream` now accepts the handshake and defers the final verdict to the
  `start` event: authorized if *either* the query token or `start.custom_parameters.token`
  (snake or camel case) matches. Nothing (tenant resolution, STT/LLM/TTS, tools) runs until a token
  matches; missing/mismatched still fails closed (close 1008).
- **Evidence →** `tests/unit/test_agentstream.py` + `tests/unit/test_agentstream_route.py`
  (3 new: snake/camel extraction, custom_parameters accept, bad token reject) — **29 passed**;
  `ruff` clean.

## 2026-08-30 — Sarvam Realtime interim STT (early-TTS hit rate 45% → 93%)

- **Provider benchmark (VERIFIED, real keys, same corpus)** — interim cadence:

  | provider | first-partial P50 | P90 | mean partials | accuracy |
  |---|---|---|---|---|
  | **Sarvam Realtime** (`saaras:v3-realtime`, fast) | **241 ms** | **291 ms** | **11.5** | **1.00** |
  | Deepgram Nova-3 | 734 ms | 819 ms | 1.3 | 0.78 |

  Deepgram Flux is **not available** on this key (`/v2/listen` → HTTP 400). Nova-3 also errors on
  `language=hi-IN`.
- **Change →** new `SarvamRealtimeAdapter` (`adapters/stt/sarvam_realtime.py`): `saaras:v3-realtime`
  WebSocket behind `STTProvider.transcribe_stream` (partials + finals, `session.end` on audio
  exhaustion), `TransportCapabilities(streaming_stt=True)`, circuit breaker, batch fallback via
  `SarvamSTTAdapter`. Wired as `stt_provider="sarvam-realtime"`; Sarvam batch remains the
  authoritative final (`build_stt_fallback_provider`). No EoT/architecture change; interim-derived
  output stays provisional (template-only early TTS, no mutating actions).
- **Evidence →** `tests/unit/test_sarvam_realtime.py` (5); unit **541** + api/security/concurrency/
  db/integration **88** green; `ruff` + `mypy --strict` clean.

**Measured live (VERIFIED, real Sarvam + Cartesia):**

| turn type | n | early-TTS hit | FMR (ms) |
|---|---|---|---|
| template (hours/location/pricing) | 14 | **13/14 (93%)** | 244–294 (P50 ≈ 258, **P95 ≈ 294**) |
| LLM/tool | 1 | n/a | 648–2715 (LLM-bound) |

- **Result →** success criteria met for the deterministic receptionist workflows: early-TTS hit
  rate **≥80%** (93%) and **P95 < 450 ms** (~294 ms) on real providers. Sarvam Realtime's ~240 ms
  first-partial (vs Nova-3's ~730 ms) makes the interim reliably available/routable at EoT.
- **Next bottleneck** — the LLM/tool turn path (non-template): Sarvam batch final (~370 ms) +
  LLM (reasoning model `deep-deepseek-v4-pro`, 0.6–2.3 s) + TTS. This is now LLM-latency-bound,
  not STT/EoT-bound.

## 2026-08-30 — STT tail-latency comparison + provider strategy (Sarvam authoritative final)

- **Provider benchmark (VERIFIED, real keys, 16 samples/provider)** — end-of-turn finalization:

  | provider | P50 | P90 | P95 | P99 | similarity |
  |---|---|---|---|---|---|
  | **Sarvam batch** | **267** | **319** | **471** | **471** | **0.566** |
  | Deepgram streaming | 323 | 560 | 650 | 650 | 0.379 |
  | Deepgram batch | 665 | 921 | 1568 | 1568 | 0.362 |

  Sarvam batch is fastest, most consistent (no >1s tail), and most accurate (exact match incl.
  punctuation; Deepgram also errors on `language=hi-IN` — `nova-3` has no such tag).
- **Chosen strategy (D → "Sarvam authoritative final + Deepgram streaming for interims")** —
  `composition.build_stt_fallback_provider` wires Sarvam batch; `_finalize_transcript` now uses
  the batch fallback as the authoritative final (finalizing the streaming session only to mark the
  turn boundary), because the Deepgram streaming final's tail (0.9–2.0s) is the P95 bottleneck and
  Sarvam is faster even at P50. `stt_final_timeout_s` 2.0s → 1.0s. Streaming remains only for
  interims (early TTS). Safety spine unchanged (template-only provisional TTS, no mutating actions,
  batch fallback preserved).
- **Evidence →** `test_transcribe_prefers_fallback_provider`; unit **536** + api/security/
  concurrency/db/integration **88** green; `ruff` + `mypy --strict` clean.

**Measured live (VERIFIED, 11 captured real calls):**

| outcome | n | FMR (ms) |
|---|---|---|
| early-TTS hit | 5 | 246 / 256 / 265 / 288 / 305 |
| none (Sarvam final) | 6 | 621 / 686 / 696 / 763 / 788 / 916 |

- **Result →** the tail collapsed: the "none" FMR went from ~1170–1270 ms (slow streaming final)
  to ~620–760 ms (Sarvam batch final). **P50 ≈ 305 ms · P90 ≈ 788 ms · P95 ≈ 916 ms · P99 ≈ 916 ms**
  (was P95 ≈ 1.6 s). Still **not** sub-500 ms P95.
- **Cost →** ~2× STT per turn (Deepgram streaming for interims + Sarvam batch for the final) —
  a deliberate accuracy/latency-for-cost trade.
- **Remaining bottleneck** — the early-TTS hit rate (~45% in this sample): when the Deepgram
  interim is empty/incomplete at EoT the turn pays the full Sarvam-final + TTS (~620–760 ms). The
  hit rate is Deepgram interim-timing-bound, not EoT/router-bound.

## 2026-08-30 — Adaptive EoT wait for incomplete interims

- **What** — `AgentStreamSession._eot_decision` now briefly delays EoT (bounded `eot_wait_ms` =
  250 ms) when the conservative 500 ms silence floor is reached but the interim is non-empty yet
  not routable to a template, waiting for a better interim. The wait is cancelled if the caller
  resumes speaking; it fires immediately if the interim becomes routable, or on `W_max` expiry.
  `AudioEngine.reset_end()` allows the floor to be re-evaluated. Safety unchanged: provisional TTS
  remains template-only, no mutating actions, batch fallback preserved.
- **Evidence →** `test_should_wait_for_incomplete_interim`, `test_eot_decision_waits_then_fires`,
  `test_eot_decision_voice_resumes_cancels_wait`; unit **535** green; `ruff` + `mypy --strict` clean.

**Measured (VERIFIED, real Deepgram + Cartesia, 12 template-turn calls):**

| outcome | n | FMR (ms) |
|---|---|---|
| early-TTS hit | 8 | 241–284 |
| none (fast final) | 1 | 327 |
| none (slow final) | 3 | 712 / 1462 / 1612 |

- **Result →** the wait is a marginal win (it only helps the "incomplete interim + fast final"
  case). **P50 ≈ 272 ms** (well under 450 ms), but **P90 ≈ 1462 ms / P95 ≈ 1612 ms** — the tail is
  dominated by **Deepgram's streaming-STT final latency variance** (~300 ms normally, but
  1100–2000 ms on ~25% of turns, one hitting the 2 s batch-fallback timeout), *not* by EoT logic.
- **Decision →** the second lever (lower template-routing threshold) will **not** help either:
  incomplete interims all classify as `STRONG_MODEL` (the deterministic classifier cannot infer an
  intent from fragments like "what are your"), so there is no threshold to lower. The bottleneck is
  provider-side STT latency variance.
- **Next bottleneck** — reduce Deepgram's streaming-final variance: a shorter `stt_final_timeout_s`
  (fail over to the more consistent batch path sooner), or a lower-latency / more reliable STT
  tier. No sub-500 ms P95 claim.

## 2026-08-30 — Early-TTS-on-stable-interim (overlap TTS with the STT-final wait)

- **What** — `AgentStreamSession.process_turn` now starts the *deterministic template* response's
  streaming TTS **concurrently** with the STT-final wait, only when the stable interim routes to a
  confident template turn (`TurnPipeline.provisional_template`, reusing `decide` + template cache).
  On a final↔interim route match the pre-rendered PCM is kept; on mismatch it is discarded and the
  turn re-rendered from the final. Because `process_turn` buffers PCM and returns only after
  reconciliation, a provisional is **never spoken** unless it matches — no flush/correct cycle
  reaches the caller.
- **Safety preserved** — provisional responses are template-only (authoritative tenant text):
  no tools, no `EffectIntent`, no confirmation, no LLM. The turn identity/versioning, deadline,
  cancellation, barge-in, speculation budget, and batch fallback are untouched. LLM/tool turns
  never start early TTS.
- **Evidence →** `test_provisional_template_only_for_confident_template_turns`,
  `test_early_tts_uses_provisional_template_on_match`,
  `test_early_tts_mismatch_falls_back_to_final`; full unit **532** + api/security/concurrency/
  db/integration **88** green; `ruff` + `mypy --strict` clean.

**Measured (VERIFIED, real Deepgram + Cartesia, real-time simulator, 7 calls):**

| early-TTS | n | FMR (ms) |
|---|---|---|
| hit | 5 | 244 / 258 / 271 / 281 / 284 |
| miss (interim incomplete) | 2 | 428 / 603 |

- **Result →** early-TTS hit reduces real FMR to **~250–280 ms** (P50 ≈ 271 ms, well under the
  450 ms target) by fully overlapping the STT-final wait. Hit rate ~71% (5/7); misses are when the
  interim at EoT is absent/incomplete (Deepgram interim timing) and fall back to the final-first
  path (~430–600 ms). Overall P50 ≈ 281 ms; **P90/P95 ≈ 600 ms (miss-bound) — not yet < 450 ms**.
  No correctness regressions observed (0 mismatches in the sample; the mismatch path is unit-tested).
- **Next bottleneck** — the ~29% miss rate: the interim is sometimes too incomplete to route at
  EoT. Fix by waiting slightly longer for a stable interim before the conservative EoT, or a
  lower-confidence provisional threshold — without weakening the safety invariants.

## 2026-08-30 — Adaptive EoT tuning (measured, not assumed)

- **Energy-only EoT sweep (VERIFIED, real Sarvam TTS corpus, 8 languages/lengths + injected
  hesitations)** — natural inter-word/punctuation pauses are ≤ 440 ms (Telugu comma) / 318 ms
  (code-mix) / 315 ms (English) / 176 ms (Hindi). False-early-end rate vs trailing-silence floor:
  200 ms → 100%, 250 ms → 87.5%, 300 ms → 87.5%, 400 ms → 50%, 500 ms → 37.5% (the 500 ms
  "false" ends are all from deliberately injected ≥600 ms hesitation gaps — genuinely ambiguous).
  **Conclusion: 500 ms is the safe energy-only floor.**
- **Adaptive confidence-based EoT (implemented)** — `AgentStreamSession._adaptive_end` fires
  before the conservative floor (default `adaptive_floor_ms=300`, `interim_stability_ms=150`)
  only when the streaming STT signals completeness: a Deepgram finalized segment (`on_final`) or a
  stable, sentence-complete interim. Conservative 500 ms energy floor remains the fallback, and
  the batch (non-streaming) path is unaffected. **Honest caveat (VERIFIED, 3 real-time calls)**:
  Deepgram's `speech_final` arrives ~270–800 ms after the caller stops (variable), so the adaptive
  EoT fires inconsistently for short utterances — the 3 runs all ended at the 500 ms floor. It is
  a best-effort speedup, not a reliable latency win, and it re-introduces a false-end risk for
  multi-segment utterances with 300–500 ms pauses (a per-segment `final` looks complete).
- **Bug found + fixed** — the adaptive EoT initially re-fired on every subsequent silence chunk
  (double-turn → duplicated reply, 27.5 s vs 13.2 s). Fixed with a one-shot guard + a `has_voice`
  check (`AudioEngine.ended` / `has_voice` properties). Regression test
  `test_adaptive_eot_fires_only_once_per_turn`.
- **Serial-path analysis (VERIFIED, real-time calls)** — after EoT the chain is STT-final
  (`eot_to_final_ms` 298–445 ms) → controller/template (≈0 ms) → streaming TTS (~260 ms). FMR
  582 / 644 / 708 ms (3 clean runs). The STT-final wait is the serial bottleneck; there is no
  other unnecessary serial work.
- **Result →** no sub-500 ms claim. The lowest *safe* EoT floor is 500 ms. Real FMR ~0.58–0.71 s.
  Next highest-impact optimization: overlap TTS with the STT-final wait (early TTS on a stable
  interim), not EoT tuning.

## 2026-08-30 — STT finalization investigation (real Deepgram) + simulator fix

- **Root cause of the ~1.9s `eot_to_final` (VERIFIED)** — it was a **measurement artifact**:
  `simulate_agentstream_call.py` fed caller audio ~10× faster than real-time (`sleep(0.01)` per
  100ms chunk), so our 500ms-VAD fired end-of-turn ~650ms after speech-start, *before* Deepgram's
  real-time processing (first-token ~1.5s) had finished. The `eot_to_final` therefore included the
  first-token latency, not just finalization. Fixed the simulator to feed at ~real-time
  (`sleep(0.09)` / `sleep(0.02)`).
- **Provider behavior (VERIFIED, raw-message capture `scripts/investigate_deepgram.py`)** —
  Deepgram streaming processes ~1× real-time; the final (`speech_final`) arrives ~270ms after the
  last audio chunk. Configs measured: `endpointing=300` (worse segmentation — one late final),
  `endpointing=100` (≈ parity), `Finalize` message (marginal ~80ms). **No config beats the
  current default** for finalization latency; the finalize tail is network + model, not a tunable.
- **Corrected real numbers (VERIFIED, real-time feeding, 3 calls)** — `eot_to_final_ms` 299 / 506 /
  1369 (variable), `fmr_ms` 562 / 819 / 1673. First-token ~1.2–1.6s (overlapped with caller
  speech, not on the FMR critical path). Transcript correctness unchanged (segment accumulation +
  duplicate/out-of-order protection preserved; batch fallback intact).
- **Result →** the earlier "STT is the dominant FMR bottleneck at ~1.9s" was overstated by the
  simulator; real `eot_to_final` is ~300ms–1.4s (best case ~300ms). Interim-as-final is **not**
  yet necessary. No sub-500ms claim. Next bottleneck: the 500ms VAD trailing-silence floor +
  Deepgram's variable finalize tail.

## 2026-08-30 — Streaming TTS (Option 1) + 32.5s-anomaly root cause

- **Root cause of the 32.5s anomaly (VERIFIED, live Cartesia key)** — the hours template's time
  format `"3:00PM"` (colon + zero-minutes + no space before AM/PM) makes Cartesia `sonic-3` read
  each time with a long pause. Measured: `"Tuesday 3:00PM to 7:00PM"` → **5.71s** vs
  `"Tuesday 3 PM to 7 PM"` → **1.91s**. The 6-day listing (6 × ~5.7s) produced ~32.5s. It was
  **not** a sample-rate/resampling/streaming bug — the audio is correctly 16 kHz mono 16-bit.
  Fix: `_fmt_time` now emits `"3 PM"` / `"3:30 PM"`. Regression test `test_fmt_time_reads_naturally_for_tts`.
- **Streaming TTS wired into every turn path** — `TurnPipeline` now streams the template,
  escalate, speculative, and tool-fallback replies incrementally via a shared `_stream_tts`
  (sentence-chunked → native Cartesia WebSocket → resampled PCM yielded per chunk), instead of
  buffering the full reply in `synthesize`. Playback starts on the first PCM chunk. Barge-in
  safety preserved: with an `Interruption`, per-sentence batch synthesis is used (cancellable).
- **TTS telemetry** — new `tts_ttfb_ms` / `tts_total_ms` histograms recorded per turn.
- **Evidence →** unit **524** + api/security/concurrency/db/integration **88** green; `ruff` +
  `mypy --strict` clean.

**Measured (VERIFIED, live Cartesia + Deepgram):**

| metric | OLD | NEW |
|---|---|---|
| TTS TTFB | ~1683 ms (batch) | ~261 ms (streaming) |
| FMR (eot→first audio, 3 calls) | 8.7 s | ~2.2 / 2.2 / 2.9 s |
| reply audio duration (hours template) | 32.5 s | 13.2 s (correct) |

- **Result →** FMR improved ~4×; TTS is no longer the bottleneck. The FMR is now dominated by
  **STT finalization** (`eot_to_final_ms` ~1.9 s from Deepgram streaming; the third call hit the
  `no_final` fallback → batch, which recovered correctly). No sub-500 ms claim.

## 2026-08-30 — Phase A: live Deepgram verification (real key) + segment-final fix

- **Segment-final bug (VERIFIED via live key, fixed)** — Deepgram's streaming API emits **multiple
  `is_final` segments per turn** (one per utterance boundary), not one cumulative final. The live
  run returned `"Namaste."`, `"I would like to book an appointment tomorrow,"`,
  `"at ten in the morning."` as three separate finals. `StreamingSTTSession` was overwriting
  `_latest_final` with each segment, which would have truncated the transcript to the last
  segment. Fixed to **accumulate** final segments (`_final_segments`) and return the concatenation.
  Regression test: `test_final_segments_are_accumulated`.
- **Live Deepgram measurement (VERIFIED)** — `scripts/verify_deepgram_streaming.py` +
  `scripts/compare_stt_latency.py` against the real key:

  | metric | value |
  |---|---|
  | first STT partial | ~1.5–1.7 s |
  | streaming eot→final (live call) | ~1.8 s |
  | batch full transcribe (same audio) | ~0.6–1.05 s |
  | end-to-end FMR (one call) | ~8.7 s (see breakdown) |

- **Honest finding** — streaming STT is architecturally correct (audio streams during speech,
  final near-ready, `streaming_stt: true`, 0 dropped chunks), but for `nova-3` from this
  environment it is **not yet faster than batch for short utterances**: Deepgram's ~1.6 s
  first-token latency dominates, and switching models doesn't help (`nova-3` 1628 ms / `nova-2`
  1740 ms / `base` 1612 ms but garbles text). The streaming win only materializes for long
  utterances (batch upload scales with audio length; streaming overlaps). The measured FMR
  bottleneck is **NOT STT — it is TTS** (see below).
- **FMR breakdown (VERIFIED, one live call)** — `eot_to_final` 1.83 s + template+TTS 6.88 s =
  `fmr_ms` 8.7 s. The dominant cost is the Cartesia **batch** `synthesize` (a 172-char template
  → 32.5 s of PCM) — streaming/sentence-chunked TTS is the next latency priority, not streaming
  STT.
- **Result →** no sub-500 ms claim. Real-provider FMR P50/P90/P95/P99 is **not** computed (one
  call only); the single measured FMR is 8.7 s, dominated by TTS. Streaming STT is functionally
  correct and hardened; its latency benefit vs batch is provider/model-limited at this stage.

## 2026-08-30 — Streaming STT hardening (phases 0 + B + C)

- **0.1 cross-turn staleness** — `StreamingSTTSession` resets `_latest_final`/`_latest_interim`/
  `_last_final_text` on the first audio of each new turn, so a turn with no transcript can never
  return the previous turn's final. **0.2** — `close()` is now async and awaits the cancelled
  worker task (no pending-task leak). **0.3** — negotiated telephony sample rate is resampled to
  the STT adapter's declared rate before streaming (`AgentStreamSession` + `sample_rate` property
  on `DeepgramStreamingAdapter`). **0.4** — OTel histograms/counters: `fmr_ms`,
  `stt_eot_to_final_ms`, `stt_interim_latency_ms`, `stt_stream_failure_total`,
  `stt_stream_drop_total` (guarded helpers, safe pre-`setup_telemetry`).
- **B resilience** — `DeepgramStreamingAdapter` gained a `CircuitBreaker`, bounded connect
  retries with backoff + `open_timeout`, and an app-level `KeepAlive` ping. The session re-arms
  per turn on failure (per-turn reconnect) instead of permanently failing; duplicate finals are
  deduplicated; dropped chunks warn past a threshold + count. Batch fallback now always uses the
  one-shot `transcribe` contract (a slow/broken stream can never recurse back into streaming).
- **C fault-injection/route tests** — new tests cover connect retry, retry exhaustion, mid-stream
  WS drop (`ProviderUnavailableError`), keepalive, duplicate finals, cross-turn staleness, turn
  recovery (reconnect), worker-task cleanup, slow-final → batch fallback, and a full `/agentstream`
  route handler driven with a fake WebSocket + fake streaming STT.
- **Evidence →** unit **521** (was 509) + api/security/concurrency **42** + db/integration **46**
  all green; `ruff` clean; `mypy --strict` clean on new/changed files.
- **Result →** still **UNVERIFIED** against a live provider (no Deepgram/Exotel credentials);
  no real-provider FMR numbers claimed. Phases A (live verification) and D (barge-in/speculation)
  are gated on that.

## 2026-08-29 — Priority #1: true streaming STT during caller speech

- **What →** moved STT streaming into the realtime `on_media` path so caller audio is transmitted
  to the provider *while* speaking, instead of buffering then batch-transcribing after end-of-turn.
  New `conversation/stt_stream.py::StreamingSTTSession` wraps `STTProvider.transcribe_stream`
  behind a non-blocking push interface (`feed`/`finalize`/`await_final`/`close`): one session
  persists across turns within a call, emits interim transcripts via `on_interim`, drops chunks
  under backpressure (never blocks ingestion), and reports failure for a batch fallback.
  `AgentStreamSession.process_turn` now finalizes the already-streamed transcript at EoT
  (`await_final`, 2 s bound) and only falls back to batch `transcribe` when streaming is
  unavailable, failed, or slow — so the live call no longer retranscribes the whole buffer after
  EoT when streaming STT is available.
- **Why →** the dominant FMR blocker is the wait-for-caller-to-stop + full-buffer STT (~2.7 s);
  streaming during speech leaves only a ~100–300 ms final-flush at EoT.
- **Deepgram →** `deepgram_streaming.py` is now finalize-driven: the socket stays open past
  `speech_final` and closes on `CloseStream` (sent when the audio stream is exhausted), so one
  session finalizes at end-of-turn instead of retranscribing.
- **Speculation →** interim transcripts are stamped with a versioned `TurnIdentity`
  (`new_hypothesis`) and — only when a `SpeculationBudget` is configured (off by default) — feed a
  budget-capped `run_speculative` utterance draft. Drafts abort on any tool call (no mutating
  action from interims, rule #7) and are reused only on an exact final-transcript match, through a
  guarded `speculative_reply` seam in `TurnPipeline`.
- **Instrumentation →** `agentstream_latency` structured log emits speech→first-partial,
  speech-duration, eot→final, LLM-first-token, TTS-first-audio, and FMR ms per turn.
- **Evidence →** `tests/unit/test_stt_stream.py` (6) + `test_agentstream.py`
  (`test_streaming_stt_avoids_batch_retranscribe` + speculation guard) +
  `test_deepgram_streaming.py` (finalize-driven); full unit suite **509 passed**; `ruff` clean;
  `mypy --strict` clean on new files (5 pre-existing boto3/`_build_templates` errors remain).
- **Result →** **UNVERIFIED** against live providers — no live Deepgram/Exotel key is available in
  this environment, so real STT-latency/FMR reduction numbers are **not** claimed. Batch fallback
  preserved. Next measured bottleneck: LLM first-token latency + streaming TTS overlap.

**Synthetic benchmark** (`scripts/benchmark_stt_streaming.py`, injected STT flush=150 ms vs
batch=800 ms, 30 turns — **not a production claim**):

| metric | OLD (batch) | NEW (streaming) |
|---|---|---|
| eot→final P50 / P90 / P95 / P99 | 801.2 / 801.8 / 802.0 / 802.3 ms | 150.8 / 151.4 / 151.4 / 151.5 ms |
| STT latency reduction (P50 / P95) | — | 650.4 / 650.6 ms |

This confirms the architectural win the feature targets: with streaming STT the caller's audio is
transcribed *during* speech and only a short flush remains after end-of-turn, instead of
retranscribing the full buffer. The absolute number is only as real as the injected provider
latencies; `agentstream_latency` logs will emit the true values on live calls.

## 2026-08-29 — Production phases P1–P6 (live-path wiring + streaming + benchmark)

- **P1** — wired `tenant_id` + `ResponseTemplateCache` into the live agentstream route: tenant
  resolution now seeds templates from authoritative `Business`/`BusinessHour` data
  (`conversation/templates.py`), and the `LatencyController` maps FAQ utterances to knowledge
  kinds (`hours`/`pricing`/`location`/`contact`/`faq`), so the deterministic fast path actually
  fires on real calls.
- **P2** — `DeepgramStreamingAdapter` (`adapters/stt/deepgram_streaming.py`): native WebSocket
  with interim results (`TransportCapabilities(streaming_stt=True)`); batch fallback kept.
  Selectable via `STT_PROVIDER=deepgram-streaming`.
- **P3** — `StreamingTTSAdapter` (`adapters/tts/streaming.py`): incremental per-sentence audio +
  `Interruption` cancellation (`streaming_tts=True`).
- **P4** — wired `Interruption` (barge-in cancels the LLM turn via `run_speculative` and the TTS
  per sentence) and `SpeculationBudget` into `TurnPipeline`/`AgentStreamSession`.
- **P5** — `scripts/benchmark_latency.py` measures FAR/FMR/TRC P50/P90/P95/P99 + template/LLM
  split + hit rates + cost per successful call.
- **Result →** full suite 708 passed; `ruff` clean; `mypy --strict` clean on all new files.

**Measured (injected STT=80ms / LLM=200ms / TTS=120ms, 30-turn corpus — not a production claim):**

| metric | value |
|---|---|
| FMR P50 / P90 / P95 / P99 | 401.1 / 401.7 / 401.8 / 401.8 ms |
| template FMR P95 | 200.9 ms (deterministic path, 2× faster) |
| LLM FMR P95 | 401.8 ms |
| template hit rate | 30% |
| speculation hit rate | 0% (not yet driven by streaming partials) |
| cost per successful call | ~$0.019 |

**Measured bottleneck:** the serial batch STT→LLM→TTS chain (the LLM stage dominates); the
deterministic template path halves FMR but only covers 30% of turns. Next highest-impact
optimization: overlap LLM text streaming with sentence-chunked TTS (requires verified native
streaming LLM/TTS adapters — the batch fallback cannot overlap).

## 2026-08-29 — Phase 14: benchmark harness + latency/cost model

- Added `receptionist/evals/latency.py` (`percentile` nearest-rank + `LatencyMetrics` reporting
  FAR/FMR/TRC P50/P90/P95), `receptionist/evals/cost.py` (`CostRates` + `estimate_call_cost` +
  `cost_per_successful_call`), and `receptionist/evals/benchmark.py` (`run_benchmark` driving a
  `TurnPipeline` over a corpus → `BenchmarkReport` with a go/no-go `fmr_p95_under_ceiling` gate).
  **Why →** the sub-500ms target must be *measured* (FMR P95), never claimed; the metric that
  matters for cost is per *successful* call. **Evidence →** `tests/unit/test_benchmark.py`
  (5 tests: percentile, metrics report, cost components, cost/successful, runner). **Result →**
  full suite 694 passed; `ruff` clean; `mypy --strict` clean on the new files.

## 2026-08-29 — Phase 13.5: turn pipeline orchestration

- Added `receptionist/conversation/pipeline.py` (`TurnPipeline`: controller → template/LLM →
  sentence-chunked streaming TTS, with deadline → truthful degraded reply and escalation →
  handoff) and wired it into `AgentStreamSession.process_turn` (batch path unchanged as the
  capability-detected fallback). **Why →** this is the integration that actually *wires* the
  Phase 9–13 building blocks into the live turn. **Evidence →** `tests/unit/test_pipeline.py`
  (6 tests) + existing `test_agentstream.py`. **Result →** full suite 689 passed; `ruff` +
  `mypy --strict` clean.

## 2026-08-29 — Phase 13: turn identity + bounded speculation + barge-in primitives

- Added `receptionist/conversation/turn_identity.py` (`TurnIdentity`: the
  `call_id + turn_id + hypothesis_id + transcript_version + generation_id` version tuple for
  stale-artifact detection), `receptionist/conversation/speculation.py` (`SpeculationBudget`
  bounding request count / wall-clock lifetime / token volume, and cancel-tokened
  `run_speculative`), and `receptionist/conversation/interruption.py` (`Interruption` barge-in
  signal). **Why →** the optional accelerator primitives for the sub-500ms pipeline: speculation
  is gated (never a P95 dependency), a stale draft is discarded by identity (not timing), and
  barge-in cancels in-flight work independently. **Evidence →** `tests/unit/test_speculation.py`
  (9 tests: identity generation/isolation, budget limits/lifetime, interruption cancellation,
  budget-gated skip). **Result →** full suite 683 passed; `ruff` clean; `mypy --strict` clean on
  the new files. (Consumption by the async pipeline is the remaining integration step.)

## 2026-08-29 — Phase 12: deterministic latency controller + template cache

- Added `receptionist/conversation/latency_controller.py` (`decide()` → `ControllerDecision`):
  a pure, deterministic routing decision that reuses the frozen spine 5-path `route()` and the
  front-office intent classifier — template (no LLM) / fast / strong / human. Added a
  per-tenant, versioned `ResponseTemplateCache` (`receptionist/conversation/template_cache.py`)
  for the zero-LLM fast path. **Why →** the cheapest capable layer handles each turn; an LLM is
  never used to choose which LLM to call. **Evidence →** `tests/unit/test_latency_controller.py`
  (8 tests: FAQ/greeting → template, booking → LLM, complaint/transfer → human, high-risk → human,
  determinism, cache tenancy/versioning). **Result →** full suite 674 passed; `ruff` clean;
  `mypy --strict` clean on the new files. (Wiring the decision into the live turn loop is the
  Phase 12→13 boundary, done with the async pipeline.)

## 2026-08-29 — Phase 11: audio engine + adaptive endpointing + deadline

- Extracted the inline content-based VAD out of `AgentStreamSession` into a pure
  `AudioEngine` (`adapters/voice/exotel/audio_engine.py`): PCM buffering, amplitude VAD, and
  adaptive end-of-turn returning `EndOfTurn{ended, confidence, trailing_silence_ms}`. Added a
  `TurnDeadline` monotonic helper (`conversation/deadline.py`) and a truthful degraded-response
  ladder (`conversation/fallback.py`, never speaks a fabricated result). `AgentStreamSession`
  now delegates buffering/VAD to the engine (behavior-preserving; adaptive `early_end_ratio`
  defaults to 1.0 = the conservative silence floor). **Why →** this is the endpointing
  foundation for the sub-500ms pipeline (confidence feeds speculation/controller; the fixed
  silence timer remains the conservative fallback). **Evidence →** `tests/unit/test_audio_engine.py`
  (11 tests) + existing `test_agentstream.py` (unchanged behavior). **Result →** full suite 666
  passed; `ruff` clean; `mypy --strict` clean on the new files.

## 2026-08-29 — Phase 10: streaming ports + adapters (latency foundation)

- Extended `ports/stt.py` (`transcribe_stream` + `materialize_stt_stream` batch fallback) and
  `ports/tts.py` (`synthesize_stream` + `materialize_tts_stream` batch fallback); completed the
  LLM streaming contract by adding `stream_turn` (delegating to `materialize_stream`) to
  `OpenAIAdapter`, `GeminiAdapter`, and `LlmRouter`. Added `TransportCapabilities`
  (`ports/canonical.py`) with adapter-declared `capabilities`, and a sentence chunker
  (`conversation/chunker.py`: `split_sentences` + streaming `sentence_chunk_stream`, English +
  Hindi `।`/`|` boundaries). **Why →** this is the streaming foundation the sub-500ms plan
  (Phases 11–13) builds on: every adapter now satisfies the streaming contract behind the same
  port, with batch as the capability-detected fallback (native Sarvam/Deepgram/ElevenLabs
  streaming UNVERIFIED). **Evidence →** `tests/unit/test_streaming.py` (10 tests: chunker, batch
  fallbacks, adapter stream methods, declared capabilities). **Result →** full suite 655 passed;
  `ruff` clean; `mypy --strict src` down from 7 → 4 errors (fixed the 3 `composition.py`
  `LLMProvider` return-value errors; remaining 4 are pre-existing `boto3` missing-stub errors in
  `s3.py`/`ses.py`, unrelated).

## 2026-08-29 — Phase 9: frontoffice → spine strangler-fig composition

- Added `spine/composition.py` (`build_booking_service`) and `frontoffice/composition.py`
  (`build_conversation_service` / `build_tool_executor` / `spine_booking_handler`), wiring the
  front-office `booking.request` tool handler to the frozen spine `BookingService`. **Why →**
  this is the deferred strangler-fig completion named in `docs/MASTER.md` "Known limitations #1"
  and `docs/spine/HANDOFF.md` "Next task": the voice path's consequential writes must flow
  through the spine, not the prototype's parallel tool loop. **Evidence →** VERIFIED the seam
  (front-office `ToolRequest` strings → spine `Proposal` UUID/`TimeWindow` + `AuthenticatedIdentity`
  → `BookingService.book` → `ToolResult`) with `tests/integration/test_phase9_composition.py`
  (end-to-end confirm, slot-conflict safety, 100-concurrent single-winner). **Result →** full
  suite 645 passed; `ruff` clean; `mypy --strict` clean. Live-path rewire (agentstream →
  `ConversationService`) remains, pending a resource/tz/identity adapter (see HANDOFF.md).

## 2026-08-29 — Sub-500ms TTFA detailed implementation plan (Phases 9–14)

- Added `docs/features/sub-500ms-ttfa-implementation-plan.md`: the phase-by-phase execution plan
  continuing from Phases 1–8. **Why →** the architecture analysis (`sub-500ms-ttfa-integration.md`)
  identified two remaining tracks — the `frontoffice → spine` strangler-fig wiring and the latency
  layer — that needed an ordered, independently-shippable plan. **Evidence →** VERIFIED that
  `receptionist` has zero imports of `spine`/`frontoffice` and `frontoffice` has no spine handler
  wiring; phases target concrete symbols (`ConversationService`, `BookingService`, `route()`,
  `ports/{stt,tts,llm}.py`). **Result →** plan only; no code changed.

## 2026-08-29 — Sub-500ms TTFA architecture + spine integration plan

- Added `docs/features/sub-500ms-ttfa-integration.md`: analysis of the live voice path vs the
  frozen `spine`/`frontoffice` layers, a component-by-component mapping, and a strangler-fig
  integration plan (route the voice harness through `frontoffice` → `spine`, then retrofit the
  latency layer). **Why →** the sub-500ms design's reliability half is already implemented
  (Phases 1–8); the missing work is (a) the deferred `frontoffice → spine` wiring named in
  `docs/MASTER.md` "Known limitations #1", and (b) the streaming/latency layer on the
  `receptionist` voice edge. **Evidence →** VERIFIED against `agentstream.py`, `ports/{stt,tts,llm}.py`,
  `spine/{intelligence/router, runtime/decision, runtime/execution, domain/effects, application/booking}.py`,
  `frontoffice/{application/conversation, infra/intent_classifier, infra/action_engine}.py`.
  **Result →** plan only; no code changed.

## 2026-08-27 — Phases 1–8 full red-team audit

### Fixed

- **Quality Studio cross-tenant evaluator blind spot.** `ConversationSimulator` never captured
  the conversation events, so `NO_CROSS_TENANT` could only be checked against hand-built
  traces — a live cross-tenant regression would not be observed by a scenario run. Added
  `ConversationRepository.list_events`, populated `Trace.events` in the simulator, and added
  `test_simulator_captures_observable_events`. Evidence: `application/quality.py`,
  `infra/repositories.py`, `ports/__init__.py`.

### Verification

- Full suite **642 passed**; `ruff` clean; `mypy --strict` clean on `spine`+`frontoffice` (92 files).
- Mutation harness **60/60 detected** (0 survivors, 0 skips).

## 2026-08-27 — Phases 5–8: action engine, communications, config, quality studio

### Phase 5 (action engine + turn fencing) — red-team PASSED
- `ActionEngine` (schema → authz → policy → idempotency key → authoritative handler → typed
  `ActionResult`); `ActionStatus` (REQUESTED/PENDING/SUCCEEDED/FAILED/UNKNOWN/ESCALATED, never
  collapsed); `derive_action_idempotency_key`; action catalog (calendar/customer/lead/messaging/
  payment) + business-policy validators (`appointment_bookable`, `quiet_hours`).
- Turn fencing: `ConversationSession.version` + `save_optimistic` (CAS).
- **Findings fixed:** malformed handler result → UNKNOWN (not crash); inverted/out-of-hours
  window validation.

### Phase 6 (communications / provider layer) — red-team PASSED
- `DeliveryStatus` (REQUESTED/ACCEPTED/SENT/DELIVERED/READ/FAILED/UNKNOWN) + monotonic
  `DeliveryState` (accepted ≠ sent ≠ delivered; no regression); provider status normalization
  (WhatsApp/SES/SMS).

### Phase 7 (business configuration) — red-team PASSED
- `BusinessConfiguration` (profile/services/hours/settings) with validation; `ConfigurationService`
  (draft → validate → publish, CAS versioning, PUBLISHED-only active); RLS-scoped config table.
- **Invariants:** invalid config never saved/published; stale/concurrent publish rejected by CAS;
  cross-tenant config isolated (RLS).

### Phase 8 (quality studio) — red-team PASSED
- `Scenario`/`Trace`/`ScenarioResult`; `ConversationSimulator`; assertion evaluation over the
  authoritative trace (no fabricated success, escalation, tool-called, no cross-tenant);
  `RegressionRunner` with a critical-security approval gate (blocks deploy on fabricated
  success / cross-tenant).

### Verification
- Full suite **641 passed**; `ruff` clean; `mypy --strict` clean on `spine`+`frontoffice` (92 files).
- Mutation harness **59/59 detected** (0 survivors, 0 skips).
- **Incident:** an interrupted mutation-harness run left `spine/infra/webhook_processor.py` with
  a mutation applied (empty `_facts_match` loop) — detected by a subsequent gap/green, restored,
  and re-verified via full regression + 59/59 mutation.

## 2026-08-27 — Phase 5: business action engine + turn fencing

### Added (`src/frontoffice/`)

- **Action contracts** — `ActionStatus` (REQUESTED/PENDING/SUCCEEDED/FAILED/UNKNOWN/ESCALATED,
  never collapsed), `ActionRequest`, `ActionResult`, `ActionSpec`, and
  `derive_action_idempotency_key` (deterministic, tenant+action+arguments-scoped).
- **Action engine** — `ActionEngine` (schema → authorization → business-policy → idempotency
  key → authoritative handler → typed result). Unknown/unauthorized/invalid → FAILED; policy
  violation → ESCALATED; unclassified handler exception → UNKNOWN (never success).
- **Action catalog** — `frontoffice/actions/` declares calendar (availability/book/reschedule/
  cancel/lookup), customer (lookup/create/update), lead (create/update/callback), messaging
  (`message.send`), and payment (`payment.request`/`status`) contracts, plus server-side policy
  validators (`appointment_bookable` business hours, `quiet_hours`).
- **Turn fencing** — `ConversationSession.version` bumps on every transition; the repository
  gains `save_optimistic` (compare-and-set on version), and `ConversationService.handle_turn`
  applies each turn with CAS so a concurrent turn is rejected rather than silently overwriting
  memory/state.

### Tests & verification

- 14 new tests: 9 action-engine (authz/policy/idempotency/error classification), CAS fencing,
  version bump, concurrent-turn rejection.
- Full suite **598 passed**; `ruff` clean; `mypy --strict` clean on `spine`+`frontoffice` (85 files).
- Mutation harness **52/52 detected** (5 new: authz bypass, idempotency unscoping, exception-as-
  success, policy skip, CAS removal).

## 2026-08-27 — Phase 4 red-team audit (3 real defects fixed)

### Fixed

- **Cross-tenant session access (defense-in-depth gap).** `ConversationService.handle_turn`
  loaded a session by ID only and derived the tenant from it, so a caller who could supply
  another tenant's `session_id` (the service runs as the RLS-bypassed owner role) would reach
  that tenant's knowledge/tools. Now `handle_turn` takes the server-derived `tenant_id` and
  rejects a session whose tenant does not match. Evidence: `application/conversation.py`;
  `test_cross_tenant_session_access_rejected`.
- **Uncontained illegal transition.** A turn arriving while the session was in
  `COLLECTING_INFORMATION` (e.g. a FAQ mid-booking) attempted an illegal
  `COLLECTING_INFORMATION → CONFIRMING_RESULT` transition and crashed. `_enter` now also resumes
  from `COLLECTING_INFORMATION`, and `handle_turn` wraps processing in failure containment
  (unexpected errors → controlled FAILED reply, never an uncontrolled escape). Evidence:
  `application/conversation.py`; `test_failure_containment_*`.
- **Two-turn booking continuation.** A caller who said "book an appointment" and then supplied
  the details in a second turn was treated as low-confidence (the details aren't a fresh
  intent) and escalated. `_process` now recognizes a booking-detail continuation in
  `COLLECTING_INFORMATION`. Evidence: `test_two_turn_booking_continuation`.

### Added (tests)

- `tests/unit/test_frontoffice_adversarial.py` (6 tests): cross-tenant session rejection,
  unknown-session rejection, load/tool failure containment, knowledge-is-data (RAG poisoning
  does not trigger an action), two-turn booking continuation.
- 1 new mutation (cross-tenant session check) → **47/47 detected**.

### Verification

- Full suite **586 passed**; `ruff` clean; `mypy --strict` clean on `spine`+`frontoffice` (82 files).

## 2026-08-27 — Phase 4: AI receptionist conversation engine

### Added (new package `src/frontoffice/`)

- **Conversation session** — durable, RLS-scoped `fo_conversations` + append-only
  `fo_conversation_events` (observability) + tenant-scoped `fo_knowledge` + `fo_callers`.
- **Conversation state machine** — explicit states (INITIALIZING→GREETING→IDENTIFYING→
  UNDERSTANDING_INTENT→COLLECTING_INFORMATION→EXECUTING_ACTION→CONFIRMING_RESULT→TRANSFERRING/
  ESCALATING→COMPLETED/FAILED) with a closed transition table; illegal transitions rejected.
- **Intent engine** — deterministic keyword classifier with confidence; strong action keywords
  outweigh generic ones; low/zero confidence never executes a consequential action.
- **Business knowledge** — tenant-scoped `KnowledgeRepository`; missing knowledge escalates,
  never invented.
- **Strict tool boundary** — `ToolSpec`/`ToolRequest`/`ToolResult` + `StrictToolExecutor`
  (validate → authorize → scope → timeout → classify); unclassified handler exceptions →
  UNKNOWN (never claim success). Concrete tools: `business.lookup`, `booking.request`.
- **Caller context** — `CallerRepository` resolves only verified identifiers (phone); weak
  identifiers (name/email) → AMBIGUOUS; shared phone → MULTIPLE.
- **Escalation boundary** — `EscalationReason` persisted on session termination.
- **Scoped memory** — `ConversationMemory` with fact provenance (user/verified/tool/model);
  model assumptions never treated as verified.
- **Hallucination gate** — replies are built only from authoritative `ToolResult`s; a
  confirmation code is spoken only if the result produced one.
- **Observability** — append-only `ConversationEvent` records (turn/intent/tool/result/
  escalation/terminated).

### Tests & verification

- 45 new tests (34 unit + 11 DB/integration/adversarial): state machine, intent, memory
  provenance, tool validation/authz/timeout/unknown, hallucination gate, escalation, caller
  ambiguity, RLS isolation, cross-tenant knowledge/caller, resume-safety, low-confidence gate.
- Full suite **580 passed**; `ruff` clean; `mypy --strict` clean on `spine`+`frontoffice` (82 files).
- Mutation harness **46/46 detected** (6 new front-office mutations).

## 2026-08-27 — Spine Phase 3 red-team audit (4 real defects fixed)

### Fixed

- **Razorpay currency case-mismatch → false DRIFT.** The webhook's canonical uppercase currency
  was compared (exactly) against the effect payload's original casing, so a `currency: "inr"`
  payload escalated a genuinely-captured payment as DRIFT. `_facts_match` now compares string
  facts case-insensitively. Evidence: `infra/webhook_processor.py`;
  `test_razorpay_lowercase_currency_effect_still_resolves`.
- **Razorpay malformed `event` field → DB crash.** A non-string `event` (e.g. `{"event": 123}`)
  flowed into the `event_type` VARCHAR column, raising a `DataError` out of `accept` instead of
  rejecting cleanly. `_event_type`/`_payment_entity` now type-validate. Evidence:
  `adapters/effects/razorpay.py`; `test_fuzz_malformed_semantics_no_effect_mutation`.
- **WhatsApp malformed `status`/`message_id` → TypeError crash.** A non-string `status`
  (e.g. a dict) made `_WHATSAPP_OUTCOMES.get(status)` raise `TypeError: unhashable dict`,
  escaping `process_due` (which only catches `WebhookRejected`). Parsing helpers now
  type-validate and degrade to UNKNOWN/None. Evidence: `adapters/effects/whatsapp.py`;
  `test_normalize_nonstring_status_does_not_crash`.
- **WhatsApp missing `phone_number_id` → ambiguous account resolution.** With a shared app secret
  and no `phone_number_id`, the verifier could resolve the wrong account (first in `list_enabled`
  order) — non-deterministic. The verifier now requires the (authenticated) `phone_number_id`.
  Evidence: `test_missing_phone_number_id_rejected`.

### Added (tests)

- `tests/spine/test_webhook_adversarial.py` (17 tests): raw-body tamper, reserialization, forged
  body tenant/account fields, 100× replay, terminal-state non-regression, out-of-order
  WhatsApp/Razorpay permutations, cross-provider isolation, currency mismatch → DRIFT, fuzz
  (non-JSON rejected; malformed semantics → no mutation).
- 5 new mutations in the harness (case-sensitivity, malformed event/status, missing phone id,
  fact-verification) → **40/40 detected**.

### Verification

- Full suite **534 passed**; `ruff` clean; `mypy --strict` clean on `spine` (61 files).

## 2026-08-27 — Spine Phase 3: async external events / webhook resolution

### Added

- **Durable webhook inbox** — `spine_webhook_inbox` (RLS-scoped) with a unique index on
  `(provider, account_id, event_id)` (provider event ids are NOT assumed globally unique across
  accounts); `WebhookInboxRepository` (persist/claim/mark_processed/mark_failed/poll_due with
  lease-based crash reclaim). `infra/models.py`, `infra/rls.py`, `infra/webhook_repo.py`.
- **Generic processor** — `WebhookProcessor` (verify → persist → dedupe → claim → normalize →
  correlate → ownership → fenced transition → mark processed); `accept` ACKs after durable
  persist, `process_due` is the idempotent worker loop. `infra/webhook_processor.py`.
- **Canonical domain + ports** — `VerifiedWebhook`, `ExternalEvent`, `ExternalOutcome`,
  `WebhookRejected` (`domain/webhooks.py`); `WebhookVerifier`/`WebhookNormalizer`
  (`ports/webhooks.py`); `IntegrationConfigRepository.list_enabled` for webhook account
  resolution.
- **Monotonic external transition** — `EffectStateRepository.settle_external` (only
  `PENDING_EXTERNAL → terminal`, so `FAILED→SUCCESS`/`SUCCESS→FAILED`/`DRIFT→SUCCESS` are
  impossible) and `find_by_reference` (tenant+provider+account-scoped correlation).
- **WhatsApp webhook** — `WhatsAppWebhookVerifier` (`X-Hub-Signature-256` HMAC-SHA256, account
  resolved from the authenticated integration, body `phone_number_id` only disambiguates) +
  `normalize_whatsapp` (`delivered`/`read` → SUCCESS, `failed` → FAILED, `sent` → PENDING,
  unknown → UNKNOWN). `adapters/effects/whatsapp.py`.
- **Razorpay webhook** — `RazorpayWebhookVerifier` (`X-Razorpay-Signature` HMAC-SHA256 raw
  body, per-account `key_secret`) + `normalize_razorpay` (`payment.captured` → SUCCESS with
  amount/currency/effectKey facts re-verified against the effect; `payment.failed` → FAILED;
  refunds/subscriptions → UNKNOWN read-only). Order creation never implies payment success.
  `adapters/effects/razorpay.py`.

### Non-goals honoured

- SES push/SNS webhooks NOT added (existing `GetMessageInsights` pull path unchanged).
- Razorpay refunds read-only (no refund state mutation or refund webhook handling).

### Tests & verification

- 33 new tests: 19 unit (whatsapp/razorpay verify+normalize, incl. cross-account signature
  spoofing) + 14 DB (`tests/spine/test_webhook_inbox.py`: delivered/failed, duplicate + 10-way
  concurrent duplicate, cross-tenant, wrong-resource, terminal-state protection, invalid
  signature, amount/effectKey mismatch → ESCALATED, refund read-only, RLS, crash reclaim).
- Full suite **517 passed**; `ruff` clean; `mypy --strict` clean on `spine` (61 files).
- Mutation harness **36/36 detected** (6 new: signature verification ×2, correlation
  tenant/account scoping, monotonic settle, monetary fact check, `payment.failed→SUCCESS`).

## 2026-08-27 — Spine Phase 2 red-team audit (2 real bugs fixed)

### Fixed

- **Razorpay receipt collision (idempotency).** `_receipt` was derived from the payload
  fingerprint (`amount`+`currency`), so two distinct logical payments of the same amount
  collided on the same Razorpay `receipt` → the second `POST /v1/orders` was rejected as a
  duplicate (and reconciliation then flagged DRIFT). For a fixed-fee clinic this blocks every
  repeat payment. Fix: derive the receipt from `effect_id.key` (`event_id:effect_type`) — unique
  per logical payment, stable per retry. Why: §D idempotency / §F money. Evidence:
  `adapters/effects/razorpay.py::_receipt`; `tests/unit/test_razorpay_hardening.py`.
- **429 rate-limit misclassified as terminal.** All four adapters mapped every 4xx (incl. 429)
  to `NonRetryableEffectError`, so a transient rate limit marked the effect `FAILED` and dropped
  it permanently. Fix: 429 → `RetryableEffectError` (and `record_failure`, so sustained 429s open
  the circuit breaker). Why: §C error classification. Evidence: `adapters/effects/*.py`;
  `test_429_rate_limit_is_retryable_not_terminal` in each adapter's unit tests.

### Added (tests)

- `tests/unit/test_razorpay_hardening.py` (6 tests): distinct-payment receipt uniqueness, stable
  retry receipt, 429 retryability, bool/float amount rejection, lowercase-currency normalization.
- `test_concurrent_dispatch_claims_each_effect_once` (20 concurrent dispatchers → each effect
  applied exactly once, proving DB fencing).
- 2 new mutations in the harness (receipt collision, 429) → **30/30 detected**.

### Verification

- Full suite **484 passed**; `ruff` clean; `mypy --strict` clean on `spine` (57 files).

## 2026-08-27 — Spine Phase 2e: Integration-config materialization

### Changed

- **Account binding is now server-derived, not caller/payload-supplied.** `EffectIntent.derive`
  no longer reads `account_id` from the effect payload (the fallback at `domain/effects.py` was
  removed); the account id is resolved from a tenant-owned integration config during
  materialization and passed explicitly. Why: a caller-supplied `account_id` could bind an
  effect to an arbitrary provider account (cross-tenant/account-isolation risk). Evidence:
  `domain/effects.py`, `infra/dispatcher.py`.

### Added

- **`spine_integration_configs`** table (RLS-scoped, unique `(tenant_id, provider)`): `id`
  (integration_id), `tenant_id`, `provider`, `account_id`, `enabled`. `infra/models.py`,
  `infra/rls.py` (added to `TENANT_TABLES`).
- **`IntegrationConfig`** domain value (`domain/effects.py`), **`IntegrationConfigRepository`**
  port (`ports/integrations.py`), **`SqlIntegrationConfigRepository`** (`infra/integrations.py`).
- **Dispatcher account resolution** — `Dispatcher(integrations=…)` resolves the account per
  (tenant, provider) during `materialize()`; a missing/revoked/wrong-provider/cross-tenant
  integration materializes the effect as terminal `FAILED` via `EffectStateRepository.ensure_failed`
  (never dispatched). Without a resolver the account stays unbound (`None` → "primary"), still
  never payload-supplied.
- **Tests** — 9 tests in `tests/spine/test_integration_config.py` (config resolves account,
  payload account_id ignored, missing/revoked/wrong-provider/cross-tenant fail-safe, idempotent
  failed materialization, RLS on the config table, no-resolver default) + 1 unit test
  (`test_derive_never_reads_account_id_from_payload`). The WhatsApp integration test now seeds a
  config (account resolved server-side). Why: §8 + `docs/spine/HANDOFF.md` Phase 2e.
- **Mutation coverage** — 4 new account-ownership mutations added to the harness
  (`/tmp/opencode/mutation_test.py`): cross-tenant resolution, disabled-treated-as-enabled,
  missing-defaults-instead-of-failing, payload-trusted-over-config. Evidence: 28/28 detected.

### Verification

- Full suite **474 passed**; `ruff` clean; `mypy --strict` clean on `spine` (57 files).

## 2026-08-27 — Spine Phase 2d: Razorpay payments adapter

### Added

- **Razorpay effect adapter (`src/spine/adapters/effects/razorpay.py`)** — `payment.request`
  (order creation) behind the frozen `SideEffectHandler`/`EffectObserver` ports. Verified against
  the current Razorpay Orders API: `receipt` is the idempotency key (a duplicate create is
  *rejected* → UNKNOWN → reconcile, never blind-success); reconciliation is STRONG (fetch order
  by id **or** by the client-derived `receipt`, so an ambiguous create is still resolvable);
  create returns `ACCEPTED` (order created ≠ money moved) and only the provider's
  `status=paid` → `DONE`. Monetary invariants (positive integer `amount` in paise, 3-letter
  `currency`) are validated on send and re-verified on reconciliation — a mismatch is DRIFT, never
  success; an `effectKey` note ties the order back to the effect for audit.
- **Capability declaration** — `RAZORPAY_CAPABILITIES` (`payment.request`: PARTIAL / STRONG /
  CLIENT_DERIVED / async_acceptance) registered in `PROVIDER_CAPABILITIES`.
- **Tests** — 18 adapter unit tests (`tests/unit/test_razorpay_adapter.py`: classification,
  monetary validation, duplicate-receipt→UNKNOWN, credential boundary, DRIFT on mismatch) and 6
  dispatcher/reconciler integration tests (`tests/spine/test_razorpay_integration.py`: created→
  PENDING_EXTERNAL, paid→DONE, failed→FAILED, ambiguous→reconcile-by-receipt→DONE, drift→
  ESCALATED, duplicate-receipt→reconcile→DONE). Why: §24 + `docs/spine/HANDOFF.md` Phase 2d.
  Evidence: `git diff`; 464 tests passed, `ruff` clean, `mypy --strict` clean on `spine` (55 files).

## 2026-08-22 — P2/P3 backlog sweep (latency, dead code, eval)

### Fixed

- **Reschedule/cancel correctness (P2).** `handle_reschedule_appointment` re-applies
  `assert_bookable` (min-notice/max-advance/holiday/working-hours) to the new time and releases the
  consumed slot hold on success (matching `book()`); `handle_cancel_appointment` now joins `Customer`
  on an explicit onclause (was a broken join) and orders by `start_at`, so a caller with several
  same-day appointments cancels the earliest deterministically. Why: §6.7. Evidence:
  `conversation/tools/router.py`; 3 tests in `tests/integration/test_reschedule_cancel.py`.

- **Slot-search N+1 (P2).** `search_slots` issues one query each for hours/holidays/appointments
  across all doctors and one batched `Service` lookup for buffer times, instead of 3 queries per
  doctor and one per booked appointment. Why: §13.10. Evidence: `availability_service.slots_for_day`.

- **Tenant-local one-per-day (P2).** New `appointments.appointment_day` column (migration 0011)
  stores the tenant-local booking day; `appointments_one_per_day` now keys on it instead of the
  hardcoded `AT TIME ZONE 'Asia/Kolkata'`. `book()` derives the day from `Tenant.timezone`. Why:
  §10/§13.11. Evidence: `db/migrations/versions/0011_appointment_day.py`, `models.py`,
  `booking_service.py`; non-IST constraint test in `tests/db/test_constraints.py`.

- **`per_call_limit` enforcement (P1).** `run_turn` caps each tool at its registry `per_call_limit`
  per call, returning `TOOL_CALL_LIMIT_EXCEEDED` instead of re-executing. Why: §6.6 dead defensive
  layer. Evidence: `tools/registry.py per_call_limit()`, `agent.py run_turn`; unit test.

- **Dead-code removal (P3).** Removed the dormant LiveKit cluster (`voice/livekit/{agent,
  gemini_llm,sarvam_stt,sarvam_tts,worker}.py`), `conversation/realtime.py`,
  `conversation/state_machine.py`, `domain/dates.py`, the unused `SqlAppointmentRepository`, dead
  LiveKit config fields, and the now-unreached `livekit-agents`/`livekit-plugins-silero`/`tenacity`
  deps. The PCM/WAV `_audio` helpers used by AgentStream are retained. Why: §3.1/§10. Evidence: git
  diff; `mypy --strict` now 114 files.

- **.env.example drift (P3).** Added `OPENAI_BASE_URL`, `EXOTEL_API_KEY`, `EXOTEL_REGION`; corrected
  `EXOTEL_SUBDOMAIN`, STT/TTS model + voice names, `GEMINI_MODEL`, and `SLOT_HOLD_TTL_SECONDS`.

- **Non-English eval (P3).** Added 6 native-script cases to `evals/dataset/core.jsonl` (Tamil,
  Telugu, Bengali, Hinglish negation + cancel, Punjabi). `mentions_confirmation` now strips direct
  negations ("not book", "won't confirm") so a reply denying a booking is not treated as a
  fabrication (still conservative for native-script negation). Why: §9.6. Evidence: dataset +
  `tests/unit/test_eval_scorer.py` (ZWSP confusables + negation).

- **print→structlog (P3).** Verified no `print()` remains in `src/`/`scripts/` (already resolved).


## 2026-08-22 — integrity/operability hardening (P0/P1 backlog sweep)

### Fixed

- **Authoritative confirmation gate (P0#1).** `guard_reply` no longer trusts the word "confirmed":
  a reply only stands when the committed `book_appointment` result's `confirmation_code` appears
  verbatim; otherwise it is replaced with the server-built localized `authoritative_confirmation(code)`,
  and with no committed code it falls back to the safe non-confirmation message. Why: invariant #2
  (never speak "confirmed" without a committed transaction). Evidence: `conversation/agent.py`
  `committed_confirmation_code`/`authoritative_confirmation`; unit tests
  `test_guard_replaces_confirmation_with_wrong_code`,
  `test_guard_replaces_code_less_confirmation_on_success`,
  `test_guard_fails_closed_on_bare_success_without_code`.

- **`/v1/agent/turn` fail-closed (P0#3).** Removed the client-supplied `tool_results` field from
  `TurnRequest`, so the dormant stateless path can no longer mint a confirmation from
  client-declared tool status; tool status stays server-derived only on the active AgentStream path.
  Why: §6.3 trust gap. Evidence: `api/routes/agent.py`; api test
  `test_agent_turn_cannot_mint_confirmation_from_client_status`.

- **Foreign keys + backfill (P1).** Migration `0010_foreign_keys` adds `tenant_id → tenants(id)
  ON DELETE CASCADE` across 23 tenant tables plus booking-core FKs (`appointments.{business_id,
  customer_id,doctor_id,service_id}`, `appointment_events.appointment_id`, `agents.business_id`,
  `doctors.business_id`), deleting orphans first. Polymorphic/random-ID columns (`booked_via_call_id`,
  `superseded_by`, `usage_records.call_id`, `resource_id`, `subject_id`) and the nullable audit
  `security_events.tenant_id` are intentionally deferred. Why: §6.4 (zero FKs). Evidence:
  `db/migrations/versions/0010_foreign_keys.py`; constraint test
  `test_foreign_key_blocks_orphan_appointment`; full suite 234 passed.

- **Outbox lifecycle (P1).** `SqlOutboxRepository.fetch_pending` now returns PENDING plus
  redeliverable DISPATCHED rows (`next_retry_at` elapsed, `attempts < 5`); the dispatcher backs off
  exponentially, re-enqueues, and dead-letters exhausted events as `FAILED` (logged); housekeeping
  deletes terminal `DONE`/`FAILED` rows plus stale DISPATCHED rows. Why: §6.5 (DONE never set →
  unbounded growth; failed jobs silently lost). Evidence: `outbox/dispatcher.py`,
  `workers/jobs/housekeeping.py`, `repositories.py`; test `test_fetch_pending_redelivery_window`.

- **Failure logging (P1).** `execute_tool` logs `tool_execution_failed` before returning UNAVAILABLE,
  and FastAPI's global 500 handler logs `unhandled_request_error`. Why: §6.8 (silent failures).
  Evidence: `conversation/tools/router.py`, `api/main.py`; `test_tool_failure_logging.py` +
  `test_global_error_logging.py`.

- **HTTP reuse + circuit breaker (P1).** New `infrastructure/http.py` provides a process-wide
  `httpx.AsyncClient` (closed from the app lifespan) and a `CircuitBreaker`; STT/TTS/telephony/
  calendar adapters reuse the shared client (per-request timeout) and open the circuit on network
  errors/timeouts/5xx. Why: §12.9/§13.8. Evidence: `adapters/{stt,tts,telephony,calendar}/*`,
  `api/main.py` lifespan; `tests/unit/test_http.py`.

- **Requirements reconciliation (P1).** `boto3==1.43.78` (+ `botocore`/`jmespath`/`s3transfer`) added
  to `requirements-lock.txt`; it was declared in `requirements.txt` (used by the lazy-import S3/SES
  adapters) but missing from the lock/venv. Why: §12.4. `openai`/`tenacity` remain (transitive via
  the dormant `livekit-agents`); their removal belongs to the P3 dead-code cleanup.

## 2026-08-22 — /agentstream tenant isolation + auth (P0)

### Fixed

- Removed the "any-tenant fallback" in `/agentstream` tenant resolution: an unrecognized Exotel
  `to` number previously resolved to the first active `PhoneNumber` of ANY tenant, attaching that
  tenant's tool executor (tenant-isolation violation). Now resolution matches the destination
  E.164 only; an unknown number resolves to no tenant and stays speech-only.
- Added authentication to the `/agentstream` WebSocket: a shared query token (`?token=`, settings
  `agentstream_token`) is verified (constant-time) before the socket is accepted; missing or
  mismatched or unconfigured token fails closed (close 1008).
  Why: invariant #3 (tenant identity server-derived) and an unauthenticated live voice endpoint.
  Evidence: `CODEBASE_ANALYSIS.md` P0; resolver fell back to `PhoneNumber.status == "active"` and
  the route called `ws.accept()` before any auth. Result: `api/routes/agentstream.py` hardened;
  `config.py` + `.env.example` add `agentstream_token`; new `_agentstream_authorized` unit test and
  `_resolve_phone` integration test. Decision: `ADR-003`.

## 2026-08-22 — availability test date fix (test-only)

### Fixed

- `tests/api/test_doctor_name.py` selected `tomorrow` as the availability date, but seeded
  `BusinessHour`s cover Mon–Sat only; on Saturdays (tomorrow = Sunday) `check_availability`
  returned no offers and the test failed. Replaced with `_next_open_day_iso()` (skips Sunday).
  Pre-existing and unrelated to the agentstream change; no production behaviour change.

## 2026-08-21 — multilingual confirmation gate (P0)

### Fixed

- Server-side hallucination gate now detects confirmation claims in all 12 supported languages,
  not just English. `guard_reply` used a single English regex, so a generated non-English
  confirmation (Devanagari, Hinglish "pakka", Tamil "உறுதி", etc.) without a committed booking
  bypassed the gate.
  Why: invariant #2 ("never speak confirmed without a committed transaction") must hold in every
  tenant language. Evidence: `CODEBASE_ANALYSIS.md` P0; bypass reproducible by inspection (the
  regex matched only Latin surface forms). Result:
  - `domain/languages.py`: per-language `confirm_terms` native-script lexicon (confirm/booking/
    reserve loanwords; dual-use "certainty" words excluded to protect precision).
  - `conversation/agent.py`: fixed the English `confirm` matcher (`confirms|confirming|confirmation`
    no longer pass) + native-term union in a new `mentions_confirmation()` with NFKC and
    zero-width normalization, used by `guard_reply`.
  - `evals/scorer.py`: fabricated-confirmation signal now uses `mentions_confirmation()` (evals
    also catch non-English fabrications).
  - Regression tests: 11-language confirm-word sweep, Devanagari / Hinglish / Tamil guard cases,
    English `confirmation` suffix, and precision negatives (Facebook, dental "paka", certainty).
  Evidence: `pytest` 226 passed; `ruff` and `mypy --strict` clean; independent code + security
  reviews folded in. Decision: `ADR-002`.

## 2026-08-21 — DSH model routing policy

### Changed

- Adopted authoritative model routing: primary CTO/orchestrator = `aihubmix/deepseek-v4-pro`;
  secondary free model = `aihubmix/coding-minimax-m3-free` (fallback `coding-glm-5.2-free` →
  `coding-kimi-k3-free` → `gpt-5.5-free`) for routine/documentation work.
  Why: user-configured policy — strongest model where intelligence matters; free models for
  low-risk writing; minimize primary-model consumption. Evidence: all ids verified present in
  `~/.dsh/settings.yaml` (aihubmix). Result: `docs/company/model-routing.md` +
  `docs/architecture/decisions/ADR-001-model-routing.md` created; `operating-model.md` and
  `COMPANY_AI_OPERATING_SYSTEM.md` updated; `agent-default-model` set to `deepseek-v4-pro`;
  `new-feature` workflow routes its documentation agent to the free model.

## 2026-08-21 — company operating system (DSH)

### Added

- Root `AGENTS.md`: company operating-system section + permanent operating principles (additive;
  existing rules preserved).
- `.dsh/skills/` (20 skills: discovery, requirements, architecture, voice, telephony, conversation,
  prompt, backend, frontend, database, integration-testing, voice-debugging, security,
  performance, observability, code-review, documentation, deployment, release, incident).
- `.dsh/roles/` (9 roles + README) and `.dsh/workflows/` (8 workflows + meta + README).
- `.dsh/presets/cto-orchestrator/` (source) + registration at `~/.dsh/.agent-presets/cto-orchestrator/`.
- `docs/company/`, `docs/product/`, `docs/architecture/decisions/`, `docs/engineering/`,
  `docs/security/{threat-model,security-review}.md`, `docs/operations/{deployment,monitoring,incidents/}`,
  `docs/project-management/{status,milestones,decisions,sessions/}`, `.company/`.
- `docs/COMPANY_AI_OPERATING_SYSTEM.md` and `docs/DSH_SETUP_REPORT.md`.
  Why: operate the repo as a small software company via DSH orchestration. Evidence: DSH
  mechanisms verified from installed package sources (`dsh-skill-filesystem`, `dsh-agent-presets`,
  `dsh-tool-workflow`, `dsh-tool-subagent`, `dsh-settings-file`); skills register live; preset diffed
  byte-for-byte against `standard`. Result: complete company OS, no application code modified.

## 2026-08-21 — codebase analysis (architect review)

### Added

- `CODEBASE_ANALYSIS.md` — architect-level repository analysis (architecture, flows, bugs/risks,
  security, performance/reliability, testing gaps, technical debt, documentation gaps, roadmap).
  Why: requested deep review; no code modified. Evidence: full static read + `pytest` (204 passed)
  + `ruff`/`mypy --strict` clean. Result: prioritized P0–P3 findings recorded, separate from
  `KNOWN_ISSUES.md`.

## 2026-08-21 — live voice path + booking (session work)

### Added

- Content-based VAD turn detection in `adapters/voice/exotel/agentstream.py` (D-01).
  Why: gap-based silence never fired. Evidence: live logs. Result: turns trigger.
- Per-stage structured logging + per-stage exception capture (`agentstream_turn_failed` with
  `stage`) across media/STT/LLM/TTS/outbound. Result: failing stage is now observable.
- `asyncio.Queue` turn serialization in `api/routes/agentstream.py` (fixes barge-in turn drop).
- `run_turn` tool loop + `respond_with_history` in `conversation/agent.py` (D-05).
- Tool-call/tool-result history serialization in `adapters/llm/openai.py` and `adapters/llm/gemini.py`.
- Tenant resolution + `Call`/`Conversation` creation + RLS-scoped `execute_tool` in
  `api/routes/agentstream.py`.
- `openai_base_url` setting (`config.py`) and wiring in `composition.py`.
- Exotel phone number seed (`scripts/seed_demo.py`): `+914048956896`.

### Changed

- `GeminiAdapter` history translation (`content`→`parts`, `assistant`→`model`) (D-02).
- `LlmRouter` retry + backoff + failover (D-03).
- `.env`: `LLM_PROVIDER=openai` (aihubmix primary), `LLM_FALLBACK_PROVIDER=gemini`,
  `OPENAI_MODEL=deep-deepseek-v4-pro`, `OPENAI_BASE_URL=https://aihubmix.com/v1`.
- `AgentStreamSession.process_turn`: 25 s buffer cap before STT (D-06); default `silence_ms` 500.
- `canonical.py`: `LLMToolCall.id` added; `LLMTurnRequest.history` widened to `list[dict[str, Any]]`.

### Fixed

- INC-1 (turn never fires), INC-2 (Gemini history 400), INC-3 (Gemini 503 → retry+fallback),
  INC-4 (barge-in drop), INC-5 (STT 30 s), INC-6 (`session_factory()()`).

### Verification

- `pytest tests/unit` → 128 passed; `ruff` + `mypy --strict` clean on changed files.
- Live call verified end-to-end booking (DB `CONFIRMED` rows, `tool_executions success`).

## Pre-session (baseline, VERIFIED present but no dated history)

- Full hexagonal prototype per `docs/build/*` and `docs/architecture/*`: domain, ports, application,
  conversation + 9 tools, adapters (STT/LLM/TTS/telephony/voice/messaging/calendar/billing/storage/
  identity), infrastructure (DB/RLS/Redis/outbox), API (health/admin/agent/agentstream/webhooks),
  workers (arq), tests (unit/db/integration/api/security/concurrency), evals, CI workflow.
