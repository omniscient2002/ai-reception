# ARCHITECTURE.md — System Architecture

Canonical master spec: `docs/architecture/00-index.md` (18 documents, 56 sections). This file is
the condensed, current-state view. Where this file and `docs/architecture/*` disagree, the
architecture docs are the design source of truth; where *code* disagrees with docs, code is
current (VERIFIED) and the delta is noted in `KNOWN_ISSUES.md`.

## 1. Overview

Modular monolith (one codebase, one deployable per lane) with **hexagonal (ports & adapters)**
boundaries. Three traffic lanes:

| Lane | Path | Latency budget | Side effects |
|---|---|---|---|
| Realtime | voice/telephony webhooks + tool execution | tool round-trip ≤ 1.5s (design) | DB + Redis only |
| Synchronous | dashboard REST API | normal | DB |
| Asynchronous | outbox → arq workers | background | WhatsApp/calendar/billing/etc. |

**Dependency rule** (enforced by `import-linter` in CI per design; see `KNOWN_ISSUES.md` for the
actual enforcement status):
`api/workers → application → domain ← ports; adapters implement ports; domain imports nothing internal;
only composition.py wires adapters to services.`

## 2. Components (VERIFIED from source tree)

| Component | Location | Responsibility |
|---|---|---|
| Domain core | `src/receptionist/domain/` | scheduling, booking invariants, dates, intervals, languages, rbac |
| Ports (canonical contracts) | `src/receptionist/ports/` | STT/LLM/TTS/telephony/messaging/calendar/billing/storage/identity/email protocols + canonical DTOs |
| Application layer | `src/receptionist/application/` | booking/availability/customer/calendar/billing/dsr/usage/api-key services, `uow.py`, `dto.py` |
| Conversation engine | `src/receptionist/conversation/` | `agent.py` (ConversationAgent, `run_turn` tool loop, `handle_turn`, confirmation guard), `realtime.py`, `state_machine.py`, `policy.py`, `tools/` |
| Tool router | `src/receptionist/conversation/tools/router.py` | `execute_tool` + 9 handlers (authz→validate→idempotency→tx→audit) |
| Adapters | `src/receptionist/adapters/` | STT (deepgram, sarvam), LLM (gemini, openai, router), TTS (sarvam, elevenlabs), telephony (exotel, plivo), voice (vapi, livekit, exotel/agentstream), messaging, calendar, billing, storage, identity |
| Infrastructure | `src/receptionist/infrastructure/` | `db/` (engine, models, repos), `redis_client.py`, `rate_limit.py`, `outbox/dispatcher.py` |
| API | `src/receptionist/api/` | `main.py` (app factory), routes: health, admin, agent, agentstream, webhooks_vapi, webhooks_razorpay |
| Workers | `src/receptionist/workers/` | arq `WorkerSettings` + jobs (notifications, calendar_sync, metering, dsr, housekeeping) |
| Composition root | `src/receptionist/composition.py` | only place adapters are wired to services |
| Config/logging/telemetry | `config.py`, `logging.py`, `telemetry.py` | pydantic-settings; structlog + redaction; OTel |

## 3. Realtime voice path (Exotel AgentStream) — the live path

This is the path debugged and made production-usable during the documentation session.

```
PSTN caller
  → Exotel (owns the number)  →  wss://<host>/agentstream  (bidirectional PCM16 base64 JSON frames)
  → api/routes/agentstream.py   (FastAPI WebSocket)
        ├─ on "start": tenant resolution (Exotel "to" → phone_numbers → tenant/business/agent)
        │              → creates Call + Conversation under RLS → builds tool executor
        ├─ on "media": AgentStreamSession.on_media → content-based VAD (trailing-silence)
        │              → asyncio.Queue → turn worker
        └─ AgentStreamSession.process_turn:
              PCM → WAV → STT → transcript → LLM (run_turn tool loop) → TTS → resample → PCM
  → outbound "media" JSON frame back over the same WebSocket → Exotel plays audio
```

Key source: `src/receptionist/adapters/voice/exotel/agentstream.py`,
`src/receptionist/api/routes/agentstream.py`.

### 3.1 Turn loop (tool calling)

`ConversationAgent.run_turn` (`conversation/agent.py`) implements the agentic loop:
LLM (with 9 tool schemas) → if `tool_calls`, execute each via the injected `execute_tool` →
append assistant tool-call + `role:tool` result messages to history → call LLM again → repeat
(max 5 rounds) until the model returns text. Tool results are passed through
`guard_tool_result` (a failed `book_appointment` is tagged `must_not_claim_confirmed`), and the
final reply is passed through `guard_reply` (fabricated "confirmed" → safe fallback).

### 3.2 Wire format (VERIFIED from live-call logs)

Exotel AgentStream sends text JSON frames: `{"event":"start"|"media"|"stop", ...}`.
`start.start.media_format = {"encoding":"base64","sample_rate":"16000","bit_rate":"128kbps"}`,
`stream_sid` (snake_case), `from`/`to` caller/destination numbers. Media chunks arrive ~640 bytes
(20 ms @ 16 kHz PCM16 mono) continuously. Outbound uses the same `media` shape with a base64 payload.

## 4. Tool architecture

- Definitions: `conversation/tools/registry.py` (`TOOLS` — 9 tools, JSON schema, handler, per-call limits).
- Arg schemas: `conversation/tools/schemas.py` (Pydantic v2, `extra="forbid"`, timezone validation).
- Execution: `conversation/tools/router.py` → idempotency via `tool_executions(tenant_id, idempotency_key)`,
  tenant-confined via RLS UoW, result `ToolResult{status,data,error_code,caller_message_hint,alternatives}`.
- Booking: `application/booking_service.py` `book()` — advisory lock, Redis hold check, customer get-or-create,
  insert, `no_double_booking`/`appointments_one_per_day` constraint handling with conflict alternatives.

## 5. Data model (VERIFIED)

`infrastructure/db/models.py` + `db/migrations/versions/0001..0009`. Core tables: `tenants`,
`businesses`, `phone_numbers`, `agents`, `customers`, `doctors`, `services`, `business_hours`,
`holidays`, `appointments` (TSTZRANGE + exclusion constraint `no_double_booking` + unique
`appointments_one_per_day`), `conversations`, `calls`, `tool_executions`, `outbox_events`,
`messages`, `usage_records`, `webhook_inbox`, plus billing/calendar/users/api_keys/dsr tables.

## 6. Event / async flow

`application` commits business state **and** an `outbox_events` row in one transaction →
`infrastructure/outbox/dispatcher.py` polls PENDING → enqueues arq jobs →
`workers/jobs/*` consume idempotently (dedupe via `processed_events`).

## 7. Deployment

- Local: `docker-compose.yml` — `postgres:16-alpine`, `redis:7-alpine`, `api` (uvicorn :8000),
  `worker` (arq), `livekit` + `voice-agent` (optional, not the active path).
- Image: `deploy/local/api.Dockerfile` (`python:3.12-slim`, `pip install -r requirements-lock.txt`,
  `COPY src/`, `PYTHONPATH=/app/src`).
- CI: `.github/workflows/ci.yml` — `ruff check src tests scripts` + `mypy --strict src`; `pytest -q`.
- Production (design only, NOT built): AWS `ap-south-1`, ECS Fargate, RDS, ElastiCache, S3+KMS,
  Secrets Manager, Terraform — `docs/architecture/12-deployment-cicd-scaling-cost.md`.

## 8. Observability

`telemetry.py` (OpenTelemetry, OTLP export when `OTEL_EXPORTER_OTLP_ENDPOINT` set) +
`logging.py` (structlog JSON with a redaction processor for secrets/E.164 phone numbers).
Health: `GET /health/live` (liveness) and `/health/ready` (Postgres+Redis, 503 on failure).

## 9. Where the code differs from the design (VERIFIED deltas)

- Realtime voice is implemented as a **custom Exotel AgentStream WebSocket loop**, not the
  architecture's "Vapi → LiveKit" hosted path. Both Vapi webhooks and a LiveKit worker exist but
  the Exotel path is the one exercised and made functional this session.
- `import-linter` is referenced by design but is **not** in `requirements*.txt` or CI (see `KNOWN_ISSUES.md`).
- LLM model defaults in `config.py` (`gemini-3.6-flash`) differ from the docs (`gemini-2.5-flash`).
