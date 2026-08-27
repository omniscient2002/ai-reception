# 45. Repository Structure · 47. API Design

---

## 45. Repository Structure (Python/FastAPI, modular monolith)

```
ai-reciption/
├── pyproject.toml                  # uv/poetry; pinned deps + hashes
├── AGENTS.md
├── docs/architecture/…             # this specification
├── src/receptionist/
│   ├── domain/                     # PURE. no imports outside stdlib+pydantic
│   │   ├── tenancy/  scheduling/  appointments/  customers/
│   │   ├── conversations/  policy/  billing/  integrations/
│   │   ├── events/  audit/
│   │   └── errors.py               # typed DomainError taxonomy
│   ├── ports/                      # interfaces (Protocols) + canonical models
│   │   ├── voice.py telephony.py llm.py stt.py tts.py
│   │   ├── calendar.py messaging.py payments.py storage.py
│   │   ├── repositories.py         # AppointmentRepository, CallRepository…
│   │   └── canonical.py            # CanonicalCallEvent, CanonicalMessage…
│   ├── application/                # use cases; imports domain+ports only
│   │   ├── booking/  availability/  calls/  tools/  policy/
│   │   ├── billing/  integrations/  tenancy/
│   │   ├── uow.py                  # UnitOfWork: session, tenant GUC, outbox
│   │   └── authz.py                # require(ctx, permission)
│   ├── conversation/               # OUR engine (actual prototype: agent.py, policy.py, tools/)
│   │   ├── engine.py  state_machine.py  transitions.py  # reference design; not in prototype
│   │   ├── policy_compiler.py      # canonical policy → vapi/openai/… payloads
│   │   ├── context_builder.py      # per-turn prompt context (whitelist fields)
│   │   └── tools/                  # registry, router, schemas.py, handlers
│   ├── adapters/                   # the ONLY place vendor SDKs may be imported
│   │   ├── voice/vapi.py  voice/livekit.py
│   │   ├── telephony/exotel.py  telephony/plivo.py
│   │   ├── llm/gemini.py  llm/openai.py  llm/anthropic.py
│   │   ├── stt/deepgram.py  stt/sarvam.py
│   │   ├── tts/sarvam.py  tts/elevenlabs.py
│   │   ├── calendar/google.py  calendar/microsoft.py  calendar/internal.py
│   │   ├── messaging/whatsapp.py  messaging/sms_msg91.py  messaging/email_ses.py
│   │   ├── payments/razorpay.py
│   │   └── storage/s3.py
│   ├── infrastructure/
│   │   ├── db/                     # SQLAlchemy models, mappers, alembic env
│   │   ├── redis/                  # holds, rate limits, semaphores
│   │   ├── outbox/dispatcher.py
│   │   ├── security/               # jwt verify, webhook verify, redaction, crypto
│   │   └── observability/          # otel setup, logging, metrics registry
│   ├── api/                        # FastAPI surface (driving adapter)
│   │   ├── main.py  deps.py  middleware/ (tenant, idempotency, ratelimit, errors)
│   │   ├── routes/ (auth, tenants, businesses, customers, doctors, services,
│   │   │          appointments, calls, agents, integrations, usage, billing, audit)
│   │   └── webhooks/ (voice_vapi, telephony_exotel, whatsapp, razorpay, google)
│   ├── workers/
│   │   ├── main.py                 # arq worker entry
│   │   └── jobs/ (notifications, calendar_sync, billing, reconcile, retention, dsr)
│   └── composition.py              # DI wiring: config → adapters → services (the ONLY
│                                   #  module allowed to import adapters + application)
├── db/migrations/                  # alembic versions (expand-only linted)
├── tests/
│   ├── unit/  db/  integration/  contract/  api/  security/  concurrency/
│   ├── voice/  evals/  load/  chaos/  e2e/
│   └── fixtures/ (tenants.py, provider_payloads/, audio/)
├── evals/                          # datasets/, scorers/, runners/, reports/
├── deploy/
│   ├── terraform/ (envs/staging, envs/prod, modules/)
│   ├── docker/ (api.Dockerfile, worker.Dockerfile)
│   └── github/workflows/ (ci.yml, cd.yml, nightly.yml, dr-drill.yml)
├── scripts/ (replay_dlq.py, reconcile_calendar.py, seed_demo.py, rotate_secret.py)
└── ops/runbooks/                   # outage, rotation, DR, injection-incident…
```

**Enforced dependency direction** (`import-linter` contracts in CI):

```
api, workers  → application → domain
application   → ports
conversation  → application, ports, domain
adapters      → ports only (+ vendor SDKs)
infrastructure→ ports only
composition   → everything (wiring only)
domain        → NOTHING internal
FORBIDDEN: domain→(fastapi|sqlalchemy|redis|any adapter|any vendor sdk)
FORBIDDEN: application→adapters; api→adapters (except composition)
```

---

## 47. API Design

### 47.1 Conventions

- REST, `/v1/`, resource-oriented; OpenAPI generated from FastAPI = living inventory.
- Auth: `Authorization: Bearer <IdP JWT>` (dashboard) or API key; tenant from claims +
  path `tenant_id` verified against memberships (§12.2).
- **Idempotency:** `Idempotency-Key` required on all POST/PATCH; stored 24 h; same key +
  different body hash → `422 IDEMPOTENCY_CONFLICT`; same key + same body → original
  response replayed.
- Pagination: cursor-based (`?cursor=…&limit≤100`), stable `created_at,id` ordering.
- **Error model:** RFC 9457 `application/problem+json`:
  `{"type":"https://api.…/errors/slot-conflict","title":"Slot no longer available",
   "status":409,"code":"SLOT_CONFLICT","trace_id":"…","detail":{…}}`
  Stable machine `code` enum documented; `detail` never leaks internals/PII.
- Versioning: path `/v1`; breaking changes → `/v2` with 12-month overlap + sunset headers;
  additive changes anytime.
- Rate limits: plan-based headers (`X-RateLimit-*`), 429 + `Retry-After`.

### 47.2 Resource map

| Area | Endpoints (prefix `/v1`) | Key permissions |
|---|---|---|
| Auth | `POST /auth/invites`, `GET /auth/me` (IdP handles login) | — |
| Tenants | `GET/PATCH /tenants/{t}` | owner/admin |
| Businesses | CRUD `/tenants/{t}/businesses` | admin |
| Users/Members | CRUD `/tenants/{t}/members` | `member:manage` |
| Customers | CRUD + search `/tenants/{t}/customers?phone=` | staff |
| Doctors | CRUD `/tenants/{t}/doctors` + hours/leave subresources | admin |
| Services | CRUD `/tenants/{t}/services` | admin |
| Appointments | `GET /appointments?doctor=&from=&to=`; `POST /appointments`; `POST /appointments/{id}/cancel`; `POST /appointments/{id}/reschedule` | staff; same domain services the agent uses |
| Availability | `GET /availability?service=&doctor=&date=` | staff (public-widget scoped key later) |
| Calls | `GET /calls`, `GET /calls/{id}` (transcript redacted), `GET /calls/{id}/recording-url` (signed, audited) | `call:read` |
| Agent config | `GET/PUT /agents/{id}`, `POST /agents/{id}/policies` (publish), `POST /policies/{v}/activate` (rollback) | `policy:publish` |
| Integrations | `POST /integrations/google/start` (OAuth), callback, `DELETE`, status | `integration:write` |
| Usage | `GET /usage/summary?period=` (from our ledger) | billing read |
| Billing | `GET /billing/invoices`, `POST /billing/subscription` (Razorpay flow), portal link | `billing:write` owner |
| Audit | `GET /audit?entity=&actor=&from=` (owner only, paginated) | owner |
| Webhooks | `POST /webhooks/{provider}` — see 47.4 | signature-gated |

### 47.3 Example — create appointment (dashboard path; agent path shares the service)

```http
POST /v1/tenants/9c1…/appointments
Authorization: Bearer eyJ…
Idempotency-Key: 01J…ULID
{"customer_id":"c-uuid","doctor_id":"d-uuid","service_id":"s-uuid",
 "start_at":"2026-08-20T04:30:00Z","notes":"first visit"}

201 Created
{"id":"a-uuid","status":"CONFIRMED","confirmation_code":"DM-4F2K",
 "start_at":"2026-08-20T04:30:00Z","end_at":"2026-08-20T05:10:00Z", …}

409 Conflict (problem+json)
{"code":"SLOT_CONFLICT","detail":{"alternatives":["…T05:00:00Z","…T06:30:00Z"]}}
```

Server flow: JWT verify → membership+`appointment:write` → tenant GUC → domain
`BookingService.book` (identical invariants to the agent path — **one booking engine,
two drivers**) → outbox → 201. Audit row written.

### 47.4 Webhook endpoints

| Endpoint | Provider events | Verification |
|---|---|---|
| `POST /webhooks/voice/vapi` | call lifecycle, tool calls, end-of-call | HMAC signature header + secret from SM; raw-body verify; `provider_call_id` dedupe |
| `POST /webhooks/telephony/exotel` | call status, transfer results | provider signature/token; allowlist IPs |
| `POST /webhooks/messaging/whatsapp` | message status, inbound replies | `X-Hub-Signature-256` (app secret) |
| `POST /webhooks/payments/razorpay` | subscription/payment/refund events | `X-Razorpay-Signature` HMAC-SHA256 raw body |
| `POST /webhooks/calendar/google` | watch channel pushes | channel token bound to connection id in URL path (unguessable) + sync-token check |

All webhooks: ACK fast (<300 ms) after persisting a `webhook_inbox` row (raw, verified);
heavy work offloaded to `q:webhooks-in`. This makes every webhook **replayable from our
own inbox** — debugging and provider-migration gold.
