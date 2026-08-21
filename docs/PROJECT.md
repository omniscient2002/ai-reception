# PROJECT.md — AI Voice Receptionist (dental-first)

> Status labels used throughout `/docs`: **VERIFIED** (observed in repo/logs/tests),
> **INFERRED** (reasonable from architecture docs + code, not directly observed),
> **UNVERIFIED** (claimed but not yet demonstrated), **TODO** (planned/needed).

## 1. Purpose

An India-first, multi-tenant **AI voice receptionist** SaaS (dental clinics first). It
answers inbound PSTN calls, holds a spoken conversation, books/cancels/reschedules
appointments atomically in our own PostgreSQL, and sends confirmations over WhatsApp.

The defining property (from `docs/architecture/01-executive-architecture.md`): **all
business truth lives in our PostgreSQL; all intelligence (STT/LLM/TTS/voice/telephony)
is rented behind ports.** The LLM only *requests* tools; the domain layer *executes* them.

## 2. Scope

**IN** (current prototype, VERIFIED in code):
- Single deployable modular monolith (FastAPI api + arq worker).
- Telephony: Exotel (AgentStream realtime WebSocket) + Vapi (hosted) + Plivo adapter stub.
- Voice realtime path: Exotel AgentStream `wss://<host>/agentstream` → STT → LLM → TTS → audio back.
- Conversation engine: 9 tools (get_business_info/hours, get_service_price, check_availability,
  book/cancel/reschedule_appointment, send_confirmation, transfer_to_human) behind a tool router.
- Scheduling engine + anti-double-booking via PostgreSQL `tstzrange` exclusion constraint + Redis slot holds.
- Outbox → arq workers: WhatsApp (mock default), calendar sync, billing metering, DSR, housekeeping.
- Admin REST API (API-key + optional OIDC JWT auth), health endpoints.
- Multi-tenant data model with `tenant_id` on every table + PostgreSQL RLS (backstop).
- Automated tests: unit / db / integration / api / security / concurrency (100-call) + eval harness.

**OUT** (explicitly deferred, from `docs/build/00-overview-and-setup.md` §3 and
`docs/architecture/16-mvp-roadmap.md`):
- Multi-tenant onboarding UI, users/RBAC UI, recurring appointments, waitlists.
- Terraform/ECS production deployment (only `docker-compose` local deploy exists).
- Real Razorpay (usage records written, webhook stub only).
- Real Google/Microsoft calendar sync (internal calendar adapter is default).

## 3. Requirements

See `REQUIREMENTS.md` for the full functional/non-functional matrix and implementation status.

## 4. Current status

- **VERIFIED**: Realtime Exotel AgentStream path works end-to-end — live call "Hello" →
  STT transcript → LLM reply → TTS audio → outbound; and a full booking flow (check_availability
  → slots → book_appointment → committed `CONFIRMED` appointment row + confirmation code).
- **VERIFIED**: 128 unit tests pass; `ruff` and `mypy --strict` clean on the changed files.
- **VERIFIED**: LLM primary switched to aihubmix (OpenAI-compatible), Gemini fallback, with retry.
- **KNOWN LIMITATION**: latency is high (see `KNOWN_ISSUES.md`) because the pipeline is
  non-streaming and the chosen model is a reasoning model.
- **UNVERIFIED**: full `make test` (db/integration/api/concurrency/security) run in a clean
  environment was not executed during the documentation session (only `tests/unit`).

## 5. Goals

1. Prove the product end-to-end: real call → conversation → tool calls → atomic booking → confirmation.
2. Provider independence: swap STT/LLM/TTS/voice/telephony without touching domain/application code.
3. Hard correctness guarantees: no double-booking, no fabricated confirmations, idempotent mutations.
4. Ship the prototype; measure latency/cost/quality and use evidence (not opinion) to pick providers.

## 6. Constraints (non-negotiable)

The **20 engineering rules** in `docs/architecture/17-adrs-checklist-rules.md` are binding.
Summary: DB is the only truth; LLM never writes state; never confirm without a commit; tenant
identity always server-derived; RLS always on; every mutation idempotent; anti-double-booking
enforced by DB; state+outbox in one transaction; provider types never past adapters; caller/model
output is untrusted; every external call has timeout/retry/breaker; never block the realtime lane;
UTC storage + wall-clock rules; no secrets in code/logs; redact before log; verify every webhook;
expand-only migrations; one domain service shared by dashboard+agent; measure cost/quality;
design for replacement.

## 7. Repository map

- Source: `src/receptionist/` — see `docs/architecture/14-repository-api.md` and `ARCHITECTURE.md`.
- Spec: `docs/architecture/` (18 files) and `docs/build/` (prototype build package).
- Tests: `tests/{unit,db,integration,api,security,concurrency}`.
- Deploy: `docker-compose.yml`, `deploy/local/api.Dockerfile`, `.github/workflows/ci.yml`.
- Ops: `ops/runbooks/`, `ops/vapi/`, `scripts/`, `evals/`.
