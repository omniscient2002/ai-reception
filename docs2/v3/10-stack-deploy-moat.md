# 10 — Build vs Rent, Stack, Deployment, Failure, Moat, Roadmap

## §38. Build vs rent

| BUILD / OWN (the moat) | RENT / BUY (replaceable) |
|---|---|
| **Business Runtime + control loop** (correctness) | Telephony/PSTN (Exotel/Plivo) |
| **Voice control loop** (latency, barge-in) | STT (Deepgram/Sarvam) — self-host later |
| **Resource graph + scheduling engine** | LLM (frontier) — self-host small later |
| **Capability + risk/approval system** | TTS (ElevenLabs/Sarvam) — self-host later |
| **Conversation engine + guardrails + eval harness** | Payment gateway (Razorpay) |
| **Knowledge + memory architecture** | Email/SMS/WhatsApp transport |
| **Workflow engine** | IdP (Cognito/Clerk) |
| **Multi-tenant RLS data + event spine** | Calendar/CRM/ERP connectors |
| **Template system + schema governance** | Object storage (S3) |
| **Per-tenant accumulated Business data + evals** (data moat) | — |

**The moat is the deterministic control loop + the compounding business-specific data**, not the AI.

**Migration triggers (when to move a "rent" row to "build"):** each component has a quantified trigger
across five axes — *cost* (monthly spend > GPU+ops amortized), *latency* (provider p95 > SLO), *volume*
(concurrency justifies batching), *reliability* (provider outage rate > threshold), *sovereignty*
(customer residency/air-gap requirement). Strategic importance overrides none of these alone; a
component moves only when at least one trigger fires *and* the reliability implication is acceptable.

## §39. Technology stack

| Layer | Choice | WHY | Replace when |
|---|---|---|---|
| Backend | Python 3.12 + FastAPI + Pydantic v2 | async, AI ecosystem, schemas double as tool contracts | Go if CPU-bound DSP dominates |
| DB | PostgreSQL 16 + pgvector | RLS, exclusion constraints, JSONB, outbox, one cluster | never, short of fundamental need |
| Cache/coordination | Redis 7 | holds, rate limits, pub/sub | — |
| Queue/workers | transactional outbox + arq | simplest durable async | Temporal only at high workflow complexity |
| Voice runtime | **self-built WS loop** | the moat | never rent the loop |
| WebRTC/web-voice | LiveKit (optional, under the loop) | media transport only | swap freely behind `VoiceTransport` |
| STT | Deepgram Nova / Sarvam | Indian accents, Indic langs | self-host at volume |
| LLM (fast) | 7–8B (deepseek/gemma/qwen), self-host target | cost + latency | — |
| LLM (strong) | GPT-4o / Claude / Gemini Pro / DeepSeek-V3 | tool-calling + reasoning | swap freely (it's a port) |
| TTS | ElevenLabs Flash / Sarvam | quality + streaming | self-host at volume |
| Storage | S3 + KMS | recordings, knowledge, exports | — |
| AuthN | managed IdP behind port | MFA, rotation | swap by port |
| Frontend | React + TypeScript | ecosystem | — |
| Observability | OTel → Grafana Cloud / LGTM | vendor-neutral OTLP | — |
| Deployment | Docker on VPS / ECS Fargate | no K8s until justified | K8s at multi-region/scale |
| IaC | Terraform | reproducible | — |

**Why these and not alternatives:** Postgres+pgavector over a separate vector DB (fewer moving parts);
arq over Celery/Temporal (simplest durable async); FastAPI over Node/Go (AI ecosystem + typed tool
contracts); LiveKit *under* the loop rather than as the loop (you keep control). Everything behind a
port so any provider swap is behavior-neutral and provable via evals.

## §40. Deployment

- **Early:** single VM or small ECS, one Postgres + one Redis + one S3. No K8s, no replicas.
- **Production:** ECS Fargate HA, RDS Multi-AZ, ElastiCache, S3, canary deploys.
- **Scale:** introduce *in order, only when measured* (each step names its trigger metric):
  1. **Read replicas** — when read:write ratio > 20:1 *and* primary CPU > 70%.
  2. **Partitioning** — when time-series tables (events/usage/messages) exceed a size threshold (e.g.,
     >50 GB or >1B rows) *and* pruning/archival alone no longer keeps hot scans fast.
  3. **Dedicated inference** (vLLM GPU) — when small-model concurrency consistently exceeds managed
     quota *and* GPU+ops amortized < monthly managed LLM spend.
  4. **Dedicated voice infrastructure** — when p95 turn latency breaches SLO attributable to media
     egress/ingress, not the model.
  5. **Message broker** — when arq/Redis queue depth or redelivery rate becomes the p99 latency driver.
  6. **Multi-region** — only when a *real* market requires latency/residency the current region fails.
  7. **Service extraction** — only when a component's scaling profile *diverges* (e.g., voice media
     scales with calls, not requests) and co-deployment actively wastes capacity.
  8. **Tenant isolation tiers** — a "platinum" tier (dedicated schema/pool) only when an enterprise
     customer contractually requires it; default is shared-schema RLS.

**Do not introduce Kubernetes or microservices without a measured reason.** The modular monolith
serves thousands of tenants before any of this.

## §41. Failure / degradation architecture

| Dependency | Timeout | Retry | Fallback | Degraded mode | Human fallback | Reconciliation |
|---|---|---|---|---|---|---|
| LLM | 5–15 s | before first token only | fallback provider | route to fast/human | transfer | — |
| STT | 5 s | bounded | batch STT | "please repeat" | transfer | — |
| TTS | 5 s | bounded | alternate voice/provider | fallback voice | — | — |
| Telephony | — | carrier | alternate carrier | queued callback | human | reconcile call records |
| Database | 3 s | bounded | read replica | serve read-only | — | — |
| Redis | 1 s | bounded | Postgres-backed hold (slower) | degraded holds | — | — |
| WhatsApp | 5 s | bounded | SMS fallback | template retry | — | message-status reconcile |
| Calendar | 5 s | bounded | stale cached + flag | booking without sync | — | sync-token reconcile |
| Payment | 10 s | bounded | alternate method | pending then verify | human | payment-status reconcile |
| Integration | 5 s | bounded | cached + flag | skip non-critical | human | connector reconcile |

**Principle:** fail gracefully — the customer never hears a disconnect; they hear a degraded but
coherent experience, or a human.

## §45. Product moat (ranked)

1. **Business Runtime (Decision → Execution) control loop** — "correctness as a service" is hard to
   copy and hard to trust anyone else with; it's the durable differentiator.
2. **Accumulated business-specific interaction data + evals** — the data network effect: each tenant's
   tuned Situation/policy/knowledge/regression corpus compounds and is non-transferable.
3. **Resource graph + scheduling engine** — the hardest, most valuable generic piece; hard to rebuild
   correctly.
4. **Interaction/latency intelligence** — the owned voice control loop + routing + speculation tuning.
5. **Industry templates + schema-governance ecosystem** — breadth (new verticals) at near-zero marginal
   cost, once the template SDK is public.
6. **Evaluation corpus + synthetic monitor** — measured quality becomes a *selling* point and a
   compounding regression dataset.
7. **Integration ecosystem** — connector breadth (each is cheap to add, collectively a switching cost).

**What becomes hard to reproduce after years of operation:** the *trust ledger* (billions of
`ActionExecution`s proving the AI acted correctly), the *per-vertical eval corpora*, and the *tuned
latency/control loop* — none of which can be copied by a competitor, only re-earned the slow way.

## §46. Roadmap (disciplined)

| Phase | Scope | North star |
|---|---|---|
| **MVP** | voice + one template (dental) on the *generic core*; book/cancel/reschedule; FAQ; trust (IDENTIFIED); escalation; confirmation gate; ActionExecution; attention queue | prove the **trust loop**: real businesses trust it to act |
| **V2** | 5 templates; WhatsApp + web chat; workflow (missed-call/reminder/waitlist); approvals; custom connectors; eval + canary + synthetic monitor | prove **horizontal**: new industry = new data, not new code |
| **Scale** | self-host small LLM; read replicas; partitioning; hundreds of tenants | prove **economics**: gross margin per interaction |
| **Long-term** | orders/payments/quotes/deep CRM; multi-agent teams; self-host STT/TTS; template SDK public | **AI-operated businesses** |

**Not in MVP:** payments, orders, custom connector SDK, self-hosted inference, multi-agent, full
workflow DSL, email/web-voice, multi-region. Ship the trusted booking loop first.
