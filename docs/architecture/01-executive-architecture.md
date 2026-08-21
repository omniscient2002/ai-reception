# 1. Executive Architecture · 2. Design Principles · 3. High-Level Architecture · 4. Trust Boundaries

---

## 1. Executive Architecture

We are building a **provider-independent business-conversation platform** that happens to
ship an AI voice receptionist as its first product. The defining architectural property:

> **All business truth lives in our PostgreSQL. All intelligence is rented behind ports.
> The LLM proposes; the domain disposes.**

The system is a **modular monolith** (single deployable, strict internal module boundaries)
with three lanes of traffic:

1. **Realtime lane** — webhook/event intake from voice/telephony providers, tool execution
   during live calls. Latency-sensitive (tool round-trip budget ≤ 1.5 s), must never block
   on side effects.
2. **Synchronous lane** — dashboard REST API for tenants (CRUD, analytics reads).
3. **Asynchronous lane** — outbox → queue → workers: WhatsApp confirmations, calendar sync,
   billing metering, analytics, retries, reconciliation.

One codebase, one Postgres (source of truth), one Redis (ephemeral coordination), N
interchangeable provider adapters. This is deliberately *not* microservices: a solo founder
gets one deployable, one migration pipeline, one observability story — while hexagonal
module boundaries keep the split-into-services exit open if ever justified.

### Core architectural principle — Hexagonal (ports & adapters)

```
                    ┌────────────────────────────────────────────┐
   driving side     │                DOMAIN CORE                 │   driven side
   (adapters)       │  scheduling · customers · appointments ·   │   (adapters)
 ────────────────▶  │  policy · conversations · events · billing │  ────────────────▶
 HTTP webhooks      │  (zero imports of vendor/infra code)       │  Postgres, Redis,
 REST API           └──────────────┬─────────────────────────────┘  S3, providers
 Vapi/Twilio events               │ depends only on PORTS (interfaces)
                    ┌─────────────▼──────────────┐
                    │      APPLICATION LAYER      │  use-cases, transactions,
                    │  (orchestrates domain,      │  idempotency, authorization,
                    │   owns unit-of-work)        │  outbox writes
                    └─────────────┬──────────────┘
                    ┌─────────────▼──────────────┐
                    │      CONVERSATION ENGINE    │  state machine, agent policy,
                    │  + TOOL ROUTER              │  tool authz, prompt compiler
                    └────────────────────────────┘
```

**Dependency rule (enforced by `import-linter` in CI):**
`api/webhooks/workers → application → domain ← ports; adapters implement ports; domain imports nothing external.`

---

## 2. Design Principles

Each principle lists the failure mode it prevents.

1. **Database is the only source of business truth.** The LLM, Vapi, Google Calendar,
   and the frontend are all *untrusted clients*. *Prevents:* hallucinated bookings,
   calendar drift, tenant tampering.
2. **The LLM never mutates state directly.** It may only emit typed tool *requests*;
   the Tool Router authenticates, authorizes, validates, and executes against the domain.
   *Prevents:* prompt-injection → data corruption/exfiltration.
3. **Tenant identity is always server-derived** (from authenticated JWT claims or the
   provider number→tenant mapping table), never from request body, LLM output, or URL
   alone. *Prevents:* cross-tenant access.
4. **Every state-changing operation is idempotent and concurrency-safe at the DB layer.**
   Uniqueness constraints and exclusion constraints are the last line of defense —
   application checks are advisory only. *Prevents:* double-booking under 100 concurrent
   calls, duplicate webhook processing.
5. **Synchronous path commits business state only; side effects go through the outbox.**
   WhatsApp/calendar/analytics failures can never corrupt or roll back a committed
   booking. *Prevents:* partial-failure inconsistency, provider outage → lost bookings.
6. **Every external call has a timeout, a retry budget, a circuit breaker, and a
   degraded-mode behavior.** *Prevents:* cascading failure, hung calls, retry storms.
7. **Provider types never leak past adapters.** Canonical models (`CanonicalCallEvent`,
   `CanonicalMessage`, …) are the only currency inside. *Prevents:* lock-in, rewrite-on-
   migration.
8. **Everything is tenant-scoped, including logs, metrics labels, queue jobs, cache keys,
   and object-storage prefixes.** *Prevents:* noisy-neighbor and data-leak blast radius.
9. **Secure by default, explicit by design.** Deny-by-default authorization, RLS on,
   encryption at rest, signed URLs, redaction before logs. *Prevents:* the "we'll add
   security later" class of breach.
10. **Optimize for change, not for scale we don't have.** No Kubernetes on day 1, no
    microservices, no custom STT/TTS. Horizontal headroom is designed-in (stateless
    services, queue-based workers, partitioning plan) but not pre-built. *Prevents:*
    death by premature complexity.

---

## 3. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph EXT["External World (untrusted)"]
        CUST[📞 Customer phone]
        DASH[🖥️ Tenant dashboard browser]
        GCAL[Google/Microsoft Calendar]
        WA[WhatsApp users]
    end

    subgraph RENT["Rented Provider Infrastructure"]
        TEL[TelephonyProvider<br/>Exotel · Plivo · Twilio]
        VAPI[VoiceProvider<br/>Vapi → LiveKit later]
        STT[STTProvider<br/>Deepgram · Sarvam]
        LLM[LLMProvider<br/>Gemini · OpenAI · Anthropic]
        TTS[TTSProvider<br/>Sarvam · ElevenLabs · Cartesia]
        MSG[MessagingProvider<br/>WA Cloud API · SMS · SES]
        PAY[PaymentProvider<br/>Razorpay]
    end

    subgraph AWS["OUR SYSTEM — AWS ap-south-1"]
        LB[ALB + TLS + WAF-lite]
        subgraph RT["Realtime lane (ECS service 'api')"]
            WH[Webhook intake<br/>signature verify + normalize]
            TR[Tool Router<br/>authn→authz→validate→execute]
            CE[Conversation Engine<br/>state machine + policy]
        end
        subgraph SYNC["Sync lane (same 'api' service)"]
            REST[REST API<br/>tenant dashboard]
        end
        subgraph ASYNC["Async lane (ECS service 'worker')"]
            DISP[Outbox dispatcher]
            WRK[Workers<br/>whatsapp · calendar · billing · reconcile]
        end
        APP[Application layer<br/>use-cases + UoW + idempotency]
        DOM[DOMAIN CORE<br/>scheduling · appointments · customers · policy]
        subgraph DATA["Data plane"]
            PG[(PostgreSQL 16<br/>RLS · outbox · constraints)]
            RD[(Redis<br/>slot-holds · rate limits · arq)]
            S3[(S3 + KMS<br/>recordings · transcripts)]
        end
        SM[Secrets Manager]
        OBS[OTel → Grafana Cloud + Sentry]
    end

    CUST --> TEL --> VAPI
    VAPI <--> STT & LLM & TTS
    VAPI -- "signed webhooks<br/>(call events, tool calls)" --> LB
    TEL -- "call status webhooks" --> LB
    PAY -- "payment webhooks" --> LB
    GCAL -- "sync webhooks" --> LB
    LB --> WH --> CE --> TR --> APP --> DOM --> PG
    DASH --> LB --> REST --> APP
    APP -- "commit + outbox row<br/>(same tx)" --> PG
    DISP -- poll outbox --> PG
    DISP --> RD --> WRK
    WRK --> MSG --> WA
    WRK --> GCAL
    DOM --> RD & S3
    SM -.-> RT & ASYNC
    RT & ASYNC & SYNC -.-> OBS
```

**Read the diagram this way:** the only path to business state is
`Webhook/REST → Application → Domain → Postgres`. Providers never touch the DB.
Workers re-enter the same application layer (no parallel business logic in workers).

### Module map (import direction)

| Module | May import | Must never import |
|---|---|---|
| `domain/` | stdlib, pydantic | anything else in the repo; any SDK |
| `ports/` | `domain/` | adapters, infra, SDKs |
| `application/` | `domain/`, `ports/` | adapters, SDKs, FastAPI |
| `conversation/` | `domain/`, `ports/`, `application/` | vapi/openai SDKs |
| `adapters/` | `ports/`, canonical types, vendor SDKs | `application/` internals, FastAPI |
| `infrastructure/` | `ports/` | `domain/` business rules |
| `api/`, `workers/`, `webhooks/` | `application/`, `ports/`, composition root | `adapters/` concrete classes (wire via DI) |

---

## 4. Trust Boundaries

```mermaid
flowchart LR
    subgraph TB0["TB0 · Internet (hostile)"]
        A[Callers · browsers · attackers]
    end
    subgraph TB1["TB1 · Provider networks (semi-trusted)"]
        B[Exotel · Vapi · Razorpay · Google · Meta]
    end
    subgraph TB2["TB2 · Edge (our DMZ)"]
        C[ALB · TLS termination · WAF · rate limiter]
    end
    subgraph TB3["TB3 · Application (trusted compute)"]
        D[api + worker services]
    end
    subgraph TB4["TB4 · Data plane (most sensitive)"]
        E[(Postgres · Redis · S3 · Secrets)]
    end
    A -- "HTTPS only; nothing trusted" --> C
    B -- "webhooks: HMAC signature + timestamp + schema" --> C
    C -- "verified + normalized + tenant-resolved" --> D
    D -- "RLS-scoped sessions · least-privilege roles" --> E
```

| Boundary | Threat crossing it | Control at the boundary |
|---|---|---|
| TB0→TB2 | Random internet attackers, bots, credential stuffing | TLS 1.2+, security headers, CORS allowlist, rate limits, request-size caps, WAF managed rules |
| TB1→TB2 | Forged/replayed webhooks, provider compromise | HMAC signature verification, timestamp skew ±5 min, nonce/idempotency dedupe, strict Pydantic schema, source allowlist where provider supports static IPs |
| TB2→TB3 | Tenant spoofing, privilege escalation | JWT verification (IdP JWKS), tenant resolution server-side, RBAC + RLS defense-in-depth |
| TB3→TB4 | SQLi, cross-tenant reads, secret theft | Parameterized queries only (SQLAlchemy), RLS enforced by `app.tenant_id` GUC, separate DB roles (migrator/app/readonly), KMS-encrypted storage, secrets fetched at runtime, never logged |
| TB3→TB1 (egress) | SSRF, credential leak to lookalike hosts | Egress allowlist per provider hostname, no user-controlled URLs fetched, per-provider credential scoping |
| TB3 internal (LLM lane) | Prompt injection via caller audio → tool abuse | Caller text is untrusted data; tool allowlist per conversation state; server-side validation; no secrets in prompts (see `09-security.md` §AI Security) |

**Data ownership at each hop:** audio/STT text is *transient* in the voice provider
(DPA + zero-retention flags where offered); recordings/transcripts persist only in *our*
S3; business state exists only in *our* Postgres; providers hold references (IDs), never
canonical records.
