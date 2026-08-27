# 9. Architecture diagrams, tech stack, build-vs-rent, roadmap

## §26. Universal architecture (diagrams)

### 26.1 Executive architecture

```text
                      ┌─────────────────────────────────────────────┐
                      │              OPERATOR DASHBOARD              │
                      └─────────────────────────────────────────────┘
      Channels                 PLATFORM CORE (you own)                 Integrations
 ┌─────────────────┐   ┌─────────────────────────────────────────┐   ┌──────────────┐
 │ Phone (Exotel)  │   │  Voice Runtime  ·  Conversation Engine  │   │ Google/MS    │
 │ WhatsApp / SMS  │──▶│  Capability Gate ·  Risk/Approval      │◀──│ Calendar     │
 │ Email           │   │  Business Brain ·  Memory              │   │ CRM / ERP    │
 │ Web chat / voice│   │  Scheduler      ·  Workflow Engine     │   │ Shopify/Woo  │
 └─────────────────┘   │  AI Router (det/small/large/human)     │   │ Payments     │
        ▲              └─────────────────────────────────────────┘   │ Custom conn. │
        └────────────  Data (Postgres+RLS) · Events (outbox) · Cache  └──────────────┘
                       Providers (rentable): STT · LLM · TTS · Telephony · Pay · Email
```

### 26.2 Component architecture

```text
api (FastAPI: ws /agentstream, /v1, webhooks)  ·  workers (arq)
        │                                                   ▲
        ▼                                                   │ (outbox dispatch)
 application (use cases: booking, entity, workflow, approval, knowledge, memory)
        │                                                   │
        ▼                                                   │
 domain (resource/scheduling, state machines, policy, risk) │
        │                                                   │
        ▼                                                   │
 ports (capability interfaces + canonical DTOs)  ◀──────────┘
        │
        ▼
 adapters (stt/llm/tts/telephony/calendar/crm/pay/storage)  — the ONLY vendor code
        │
 composition.py  (the only module that wires adapters → services)
```

Dependency rule: `api/workers → application → domain ← ports; adapters implement ports; composition
wires.`

### 26.3 Runtime architecture

Three lanes: **Realtime** (voice WS + tool calls, DB+Redis only, no inline external calls),
**Synchronous** (dashboard REST), **Asynchronous** (outbox → workers → side effects).

### 26.4 Data architecture

See §18. Core tables: `tenants, locations, persons, resources(+types), bookings, conversations,
messages, ai_employees, capabilities/config, action_executions, entities, knowledge_items,
memory_entries, policy_rules, workflows(+instances), integrations, outbox_events, payments, usage`.
Everything tenant-scoped + RLS; events/usage/messages time-partitioned.

### 26.5 AI architecture

See `02-ai-runtime.md` pipeline diagram.

### 26.6 Realtime voice architecture

```text
PSTN → Exotel → wss://host/agentstream (bidirectional PCM16)
  → WS handler: start (tenant resolve) · media (streaming STT + VAD endpointing)
  → turn worker (asyncio.Queue serialized)
      partials → router → speculative availability → model → tool loop (capability gate)
      → guard_reply → sentence-chunked TTS → outbound media frames
  → barge-in cancels TTS/LLM
```

### 26.7 Workflow architecture

Durable state machine in Postgres, steps idempotent, timers durable, triggered by events, executed by
workers (§12).

### 26.8 Integration architecture

Common port, managed connectors + sandboxed custom connector runtime (host/method allowlist,
schema-validated, proxied, audited) (§15).

### 26.9 Security architecture

See §19 defense-location table.

### 26.10 Deployment architecture

See §29 + §27 stack; modular monolith containers, not microservices.

## §27. Recommended tech stack

| Layer | Choice | WHY | Alternatives | Replace when |
|---|---|---|---|---|
| Backend | Python 3.12 + FastAPI + Pydantic v2 | async, AI ecosystem, typed schemas double as tool contracts | Node/TS, Go | Go only if CPU-bound voice DSP dominates |
| DB | PostgreSQL 16 (+ pgvector) | RLS, exclusion constraints, JSONB, outbox, one cluster | MySQL, CockroachDB | never, short of a fundamental need |
| Cache/coordination | Redis 7 | holds, rate limits, pub/sub | Valkey | if you go self-host-free |
| Queue/workers | transactional outbox + arq | simplest durable async | Celery, Temporal | Temporal only at high workflow complexity |
| Voice runtime | **self-built WS loop** (own it) | latency + barge-in is the product | Vapi/Retell (rent) | never rent the loop; rent only STT/TTS/LLM |
| STT | Deepgram Nova / Sarvam | Indian accents, Indic langs | Whisper self-host | self-host at volume |
| LLM (fast) | small 7–8B (deepseek/gemma/qwen), self-host target | cost + latency | — | — |
| LLM (strong) | GPT-4o / Claude / Gemini Pro / DeepSeek-V3 | best tool-calling + reasoning | — | switch freely (it's a port) |
| TTS | ElevenLabs Flash / Sarvam | quality + streaming | XTTS self-host | self-host at volume |
| Storage | S3 (+KMS) | recordings, knowledge, exports | any S3-compatible | — |
| AuthN | managed IdP (Cognito/Clerk) behind port | MFA, rotation | hand-rolled (never) | swap by port |
| Frontend | React + TypeScript (dashboard) | ecosystem, talent | Vue/Svelte | — |
| Observability | OTel → Grafana Cloud / LGTM | vendor-neutral OTLP | Datadog | cost at scale |
| Deployment | Docker on a single VPS / ECS Fargate | no K8s until needed | Kubernetes | at multi-region/scale |
| IaC | Terraform | reproducible | Pulumi | — |

**Through-line:** replaceable providers behind ports, open standards (OTLP, OAuth, S3), and a
deliberate **no-Kubernetes, no-microservices** stance until scale actually demands it.

## §28. What to build vs rent

| BUILD / OWN (the moat) | BUY / RENT (replaceable) |
|---|---|
| Voice runtime + realtime orchestration (barge-in, endpointing) | Telephony/PSTN (Exotel/Plivo) |
| Capability/action system + risk/approval engine | STT (Deepgram/Sarvam) |
| Resource + scheduling engine (exclusion constraints) | LLM (frontier, initially) |
| Conversation engine + guardrails + eval harness | TTS (ElevenLabs/Sarvam) |
| Business Brain + memory architecture | Payment gateway (Razorpay) |
| Workflow engine | Email/SMS/WhatsApp transport |
| Multi-tenant RLS data + event/outbox spine | IdP (Cognito/Clerk) |
| Industry template system | Calendar/CRM/ERP connectors |
| **The per-tenant accumulated Business Brain** (data moat) | Object storage (S3) |

**The moat is: the correctness + latency control loop (build), and the compounding Business Brain
data (build).** Everything commodity is rented and kept swappable. Never rent the loop or the
correctness layer.

## §29. MVP → V2 → Scale → Long-term

| Phase | Scope | North star |
|---|---|---|
| **MVP** | One channel (voice) + one template (dental) but *built on the generic core*; booking/cancel/reschedule; FAQ; customer memory; escalation; confirmation gate; dashboard attention queue | Prove the control loop: real businesses trust it to book |
| **V2** | Templates ×5 (salon, restaurant, home services, legal, real estate); WhatsApp + web chat; workflow engine (missed-call, reminder, waitlist); approvals; custom connectors; eval harness + canary | Prove horizontal: new industry = new data, not new code |
| **Scale** | Self-host small LLM; multi-region; batching; time-partitioning; hundreds of businesses | Unit economics: gross margin per interaction |
| **Long-term** | Full AI front office: orders/payments/quotes/CRM deep integrations; multi-agent teams; self-host STT/TTS; programmatic template SDK | Category: "an AI employee for every SMB" |

**Not in MVP (deliberately):** payments, orders/e-commerce, custom connector SDK, self-hosted
inference, multi-agent teams, the workflow engine's full DSL, email/web-voice channels, multi-region.
Ship the *trusted booking loop* first; everything else builds on it.
