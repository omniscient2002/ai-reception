# 10. Self-critique & final output

## §30. Challenge my own design

### 10 architectural risks

1. The single scheduler must truly stay generic or it silently forks.
2. RLS misses a table → cross-tenant leak.
3. JSONB entities become an unindexed EAV swamp if ungoverned.
4. The workflow engine grows into a badly-built Temporal.
5. Capability registry bloat / version sprawl.
6. Voice-runtime complexity (barge-in/VAD) is under-estimated.
7. Speculative execution causes wrong-tool side effects.
8. Memory poisoning via shared prompts.
9. Outbox/queue at-least-once bugs cause double-sends.
10. A single Postgres cluster becomes the scaling ceiling.

### 10 product risks

1. Businesses won't trust AI to act.
2. Hallucinated confirmations (the killer).
3. Accent/language gaps (Hinglish, Indic).
4. Onboarding friction.
5. Template quality varies wildly.
6. Latency feels robotic.
7. "AI answered but booked wrong" is worse than "didn't answer".
8. Escalation feels like a dead-end.
9. Per-minute cost kills margin.
10. Churn when the AI errs in front of the owner's customer.

### 10 unnecessary complexities to avoid

1. Kubernetes before it's needed.
2. Microservices before they're needed.
3. A separate vector DB (use pgvector).
4. A custom ML ops platform.
5. An LLM "agent orchestrator" framework on top of the LLM.
6. EAV for everything.
7. Per-tenant databases.
8. Temporal day one.
9. Building STT/TTS in-house day one.
10. A no-code workflow UI before the engine proves itself.

### 10 missing capabilities (don't forget)

1. Recordings/transcript review UI.
2. Consent capture UX.
3. Data export/erasure.
4. Rate-limit + fair-use enforcement.
5. Provider failover drills.
6. Multi-language routing (detect language per turn).
7. Customer opt-out ("never call me").
8. Offline/resilience when a provider is down.
9. Tenant backup/restore.
10. Synthetic-call canary running continuously in prod.

### 10 vendor lock-in risks (mitigation: canonical types at ports + eval proving a swap is neutral)

1. Exotel AgentStream wire format.
2. LLM tool-call format.
3. STT streaming format.
4. TTS voice IDs.
5. WhatsApp template lock-in.
6. Razorpay webhook format.
7. Calendar sync semantics.
8. Cloud-specific RLS/partitioning.
9. IdP claim shape.
10. Provider-specific prompts.

### 10 latency hazards

1. Reasoning models in the hot path.
2. Serial STT→LLM→TTS.
3. Cold tool calls.
4. Per-call HTTP clients.
5. No speculative availability.
6. Full-reply TTS before first byte.
7. No barge-in.
8. Cross-region model calls.
9. N+1 availability queries.
10. An LLM in the router.

### 10 reliability hazards

1. Missing outbox dedupe.
2. No dead-letter.
3. No circuit breakers.
4. Webhook replay without dedupe.
5. Single provider-of-truth drift.
6. Workflow timers in memory.
7. No cross-tenant RLS tests.
8. No canary rollback.
9. Silent tool failures.
10. Cache/store inconsistency on holds.

### Revisions after self-review

- Add a **continuous synthetic-call canary** as a *P0* product, not an afterthought.
- Make **speculative execution read-only by default** — speculative availability is a *read*;
  speculative *writes* are forbidden.
- Make the **template SDK + schema linting** a first-class V2 item to prevent entity-swamp.
- Keep the **confirmation gate + zero-fabrication eval** as a permanent, non-negotiable invariant.
- Resolve the Postgres ceiling *by design* (partitioning + read replicas), but *not* prematurely —
  the ceiling is far.

## §31. Final output

### A. One-page overview

A modular-monolith, capability-and-resource operating system for any business: customers reach it
over phone/WhatsApp/SMS/email/web; a latency-first voice runtime you own turns speech into *proposed
actions*; a capability gate + risk engine turns proposals into *safe, audited* actions; a generic
resource scheduler, Business Brain, memory, and durable workflows provide *business context*;
industry templates provide all *vertical behavior as data*. Providers (STT/LLM/TTS/telephony/pay) are
swappable and progressively self-hostable. The moat is the trusted control loop + the compounding
Business Brain.

### B–R. Diagrams/models

Provided inline across `01`–`09`: architecture diagrams (§26), domain/tool/scheduling/memory/workflow/
HITL/multi-channel/integration/risk/event/DB/AI-employee models (§1/3/8/9/11/12/13/14/15/16/17/18/24).

### S. Deployment architecture

Docker images (api, worker) on a single host or ECS Fargate → Postgres (RDS, RLS) + Redis
(ElastiCache) + S3 → OTel to Grafana Cloud → Terraform IaC → GitHub Actions CI/CD (lint/type/test/eval
gates + canary). No Kubernetes until multi-region or multi-tenant capacity demands it.

### T. Roadmap

See §29.

### U. Recommended stack

See §27.

### V. The 20 most important engineering rules

1. The LLM proposes; deterministic systems decide. It never writes state directly.
2. Never speak "confirmed" without a committed transaction (zero-fabrication is a hard invariant).
3. Tenant identity is server-derived (JWT/phone mapping) — never from caller input.
4. RLS on every tenant table; `tenant_id`-leading indexes; four-layer isolation.
5. DB constraints (exclusion + unique + idempotency keys) are the correctness layer.
6. State + outbox commit in one transaction; side effects async + idempotent.
7. Canonical types only across ports; vendor SDKs import only in `adapters/`; enforced by linter.
8. Caller speech, model output, tenant config, memory, and knowledge are all untrusted input.
9. Every external call: timeout + retry budget + circuit breaker + degraded mode.
10. The realtime lane never calls external providers inline.
11. The tool manifest is the authorization surface — never expose a tool the caller can't use.
12. One booking engine, many drivers; invariants live in exactly one place.
13. Reads are gated as carefully as writes (no arbitrary URL/SQL tool).
14. Speculative execution is read-only; speculative writes are forbidden.
15. Every action is audited (who, what, input, output, decision, outcome).
16. Workflows are durable + idempotent; timers persist across restarts.
17. Webhooks: verify signature + dedupe before processing; ACK fast; side effects via outbox.
18. Industry behavior is data (templates), never code; "needs code" = a missing generic capability.
19. Eval gates (intent, tool-args, zero-fabrication, latency) before any model/prompt ships; canary +
    auto-rollback.
20. Simplicity is a feature: no K8s/microservices/vector-DB/agent-framework until scale proves the need.

### W. The 20 most important product differentiators

1. Latency that feels human (≤ ~1 s first audio, barge-in).
2. Correctness that businesses can *see* (audit trail + no fabrications).
3. Risk/approval controls that make AI trustworthy.
4. A scheduler that serves any resource type.
5. Industry templates as data → new verticals without code forks.
6. The compounding Business Brain (data moat).
7. Self-host-friendly economics (own the loop, rent then own the models).
8. Unified identity across channels.
9. Real human escalation with instant context.
10. Sandboxed custom integrations (connect anything, safely).
11. Durable workflows for real operations (missed call → callback → booking).
12. The "what needs attention" dashboard (an ops tool, not CRUD).
13. Speculative execution for instant answers.
14. Tiered AI routing (pay for intelligence only when needed).
15. A rigorous eval + canary system (measured quality, not vibes).
16. Privacy/consent as first-class (DPDP-ready).
17. Provider portability as a *demonstrated* capability (not a claim).
18. Onboarding in minutes with automatic conflict detection.
19. Multi-agent teams that share context safely.
20. One control loop from "answered a call" to "ran the business's front office."

### X. What I would NOT build

- **Not** a dental/vertical product — a generic core with templates.
- **Not** Kubernetes, microservices, or a service mesh before scale requires it.
- **Not** a separate vector database (pgvector is enough).
- **Not** an EAV model or "everything is JSON."
- **Not** per-tenant databases.
- **Not** an in-house LLM/STT/TTS *on day one* (rent, then self-host when economics justify).
- **Not** a no-code workflow *UI* before the workflow *engine* proves itself.
- **Not** an "agent framework" layered on the LLM (the platform *is* the agent runtime).
- **Not** arbitrary-URL or raw-SQL tools for the model, ever.
- **Not** a generic "AI SaaS" — a category-defining AI Front Office.
