# AI Voice Receptionist SaaS — Master Technical Specification

**Product:** India-first AI voice receptionist for SMBs (dental clinics first).
**Document status:** Master specification v1.0 — implementation-ready.
**Audience:** Engineers building the system. Treat this as the single source of architectural truth.

This document set is the complete production architecture and engineering plan. It is
deliberately opinionated. Every decision includes rationale, alternatives, failure modes,
tradeoffs, and exit strategy.

---

## How to read this specification

The user's required 56-section output maps onto these files:

| # | Section (requested) | File |
|---|---|---|
| 1–4 | Executive Architecture, Design Principles, High-Level Diagram, Trust Boundaries | `01-executive-architecture.md` |
| 5–6 | Complete Phone Call Lifecycle, Realtime Voice Architecture | `02-call-lifecycle-realtime.md` |
| 7–9 | Conversation Engine, Agent/LLM Architecture, Tool Architecture | `03-conversation-agent-tools.md` |
| 10–11 | Domain Architecture, Scheduling Engine | `04-domain-scheduling.md` |
| 12–13, 46 | Multi-Tenancy, Database Design, Database Schema (DDL) | `05-tenancy-database.md` |
| 14–15 | Event-Driven Architecture, Queue/Worker Design | `06-events-workers.md` |
| 16–23 | Provider Abstractions, Adapters, Telephony, STT, LLM, TTS, Calendar, Messaging | `07-providers-adapters.md` |
| 24 | Payments/Billing | `08-payments-billing.md` |
| 25–28, 30–31, 42 | Authentication, Authorization, Security, AI Security, Secrets, Encryption, Threat Model | `09-security.md` |
| 29 | Privacy/DPDP + Call Recordings | `10-privacy-dpdp.md` |
| 32–34 | Observability, Reliability, Disaster Recovery | `11-observability-reliability.md` |
| 35–36, 43–44 | Deployment, CI/CD, Cost Architecture, Scaling Strategy | `12-deployment-cicd-scaling-cost.md` |
| 37–41 | Testing, AI Evaluation, Load/Concurrency, Chaos, Edge-Case Matrix | `13-testing-evaluation-edgecases.md` |
| 45, 47 | Repository Structure, API Design | `14-repository-api.md` |
| 48–49 | Tool Schemas, State Machines | `03-conversation-agent-tools.md` |
| 50–51 | Provider Migration, Vendor Lock-in Analysis | `15-migration-lockin.md` |
| 52–53 | MVP Scope, Phased Roadmap | `16-mvp-roadmap.md` |
| 54–56 | ADRs, Production Readiness Checklist, Final Recommended Architecture + **THE 20 MOST IMPORTANT ENGINEERING RULES** | `17-adrs-checklist-rules.md` |

---

## Recommended product/model per layer (analysis summary)

Full rationale, alternatives, and switching costs are in `07-providers-adapters.md` and
`15-migration-lockin.md`. Prices are intentionally **not** hardcoded — they change;
measure with the internal usage/cost ledger (`08-payments-billing.md`).

| Layer | MVP choice (0–100 clinics) | Scale choice (1,000+ clinics / cost pressure) | Why |
|---|---|---|---|
| Language/runtime | **Python 3.12 + FastAPI** (async, Pydantic v2) | Same | Fast iteration, best AI/LLM ecosystem, typed schemas double as tool contracts |
| Primary DB | **PostgreSQL 16** on AWS RDS `ap-south-1` | RDS + read replicas + partitioning of event/usage tables | Constraints, RLS, `tstzrange` exclusion constraints for anti-double-booking, JSONB where needed |
| Cache / coordination | **Redis 7** (ElastiCache) | Redis + slot-hold keys, rate limits | Slot holds, rate limiting, LLM/tool idempotency cache |
| Queue / jobs | **Transactional outbox (Postgres) + arq (Redis) workers** | SQS or Kafka when throughput demands | Outbox guarantees at-least-once without dual-write; arq is simple, async-native |
| Voice orchestration | **Vapi** behind `VoiceProvider` port | **LiveKit Agents** (self-host) or **Pipecat** for cost/control | Vapi = fastest GTM; LiveKit = open-source, own the media path at scale |
| LLM (primary) | **Gemini 2.5 Flash** (`GeminiAdapter`) | Fine-tuned/self-hosted Qwen/Llama via **vLLM** behind same port | Best latency/cost balance, strong Hindi/Hinglish, huge context for policy+FAQ |
| LLM (fallback) | **OpenAI GPT-4.1-mini / 4o-mini** | Anthropic Claude Haiku for tool-calling-critical flows | Automatic failover via router; contract-tested interchangeably |
| STT | **Deepgram Nova-3** (en-IN) | **Sarvam Saarika** for hi/regional; Google Chirp as alt | Nova-3 strong on Indian English; Sarvam is India-first, 11+ Indic languages |
| TTS | **Sarvam Bulbul v2** (Indic voices) or **ElevenLabs Flash v2.5** | Cartesia Sonic (self-hostable) as cost/latency lever | Bulbul: natural Hindi/regional, India residency; ElevenLabs: quality, low-latency Flash tier |
| Telephony (India) | **Exotel** (TRAI-compliant Indian numbers) | Plivo as backup; direct SIP trunk at volume | India regulatory fit (DLT, number types); Twilio is expensive in India — keep as intl option only |
| WhatsApp | **WhatsApp Business Cloud API** direct (Meta) | Gupshup/Interakt BSP if ops overhead matters | Direct API = least lock-in, cheapest per-message; BSP adds templates UI/support |
| Payments | **Razorpay** (subscriptions + UPI autopay + cards) | Same; add Stripe only for international | India-native: UPI, netbanking, eNACH, GST invoices |
| Calendar sync | **Google Calendar API** adapter; **Microsoft Graph** adapter | Same — internal scheduler remains source of truth | Sync targets, never the booking authority |
| AuthN (dashboard) | **AWS Cognito** (managed JWT) behind `IdentityProvider` port | Clerk/Auth0 acceptable; never hand-rolled crypto | Managed MFA, token rotation; port keeps IdP replaceable |
| Cloud region | **AWS `ap-south-1` (Mumbai)** — ECS Fargate, RDS, ElastiCache, S3+KMS, Secrets Manager | Multi-AZ always; multi-region active-passive later | India data residency + latency; Fargate avoids premature Kubernetes |
| Object storage | **S3 `ap-south-1`, SSE-KMS**, per-tenant prefix + bucket policies | Same + lifecycle tiers | Recordings/transcripts encrypted, signed-URL playback |
| Email | **AWS SES** | Same | Cheap, regional, no lock-in concern behind `MessagingProvider` |
| Observability | **OpenTelemetry → Grafana Cloud** (Prometheus+Loki+Tempo) + **Sentry** | Self-host LGTM stack at scale | Vendor-neutral OTLP; swap backends without code change |
| CI/CD | **GitHub Actions** → ECR → ECS (staging→prod, blue-green) | Same + canary via weighted ALB | Standard, auditable, rollback-safe |
| IaC | **Terraform** | Same | Everything reproducible; secrets never in state files |

**Rule:** every "MVP choice" sits behind a port defined in `07-providers-adapters.md`. No
provider SDK is imported outside `adapters/`.

---

## What we OWN vs what we RENT

**OWN (build once, never delegate):** tenant/business model, customer model, appointment
model + scheduling engine, availability/working-hours/holiday logic, booking & cancellation
policy, conversation state machine, agent policy + prompt compiler, tool definitions,
tool authorization, domain events + outbox, audit log, usage ledger, billing logic,
integration framework, provider abstraction layer, observability model, security model.

**RENT (managed, replaceable):** telephony carriage, realtime voice media infra (initially),
STT, LLM, TTS, cloud compute, WhatsApp/SMS/email transport, external calendars, payment
gateway, identity provider, object storage.

**Bring in-house later (only when economics justify):** voice media stack (LiveKit/Pipecat
self-host ~when Vapi bill crosses eng-salary territory), LLM inference (vLLM on reserved
GPU when per-minute LLM cost > self-host TCO), observability stack. **Never** self-host
telephony/PSTN, payment gateway, or STT/TTS model training before product validation —
that is capital-intensive undifferentiated work.
