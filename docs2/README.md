# Universal AI Front Office / AI Employee Platform — Architecture

> A production-grade platform that works for almost any business — starting with an AI voice
> receptionist, becoming a complete AI-operated front office.

This is a **new** platform architecture (v2), deliberately independent of the existing dental-first
`docs/architecture/` spec. Where the old spec is vertical-first, this one is *horizontal-first*:
one generic core, every industry expressed as **data** (templates + schemas + policies).

## The one-sentence thesis

> Build a **capability-and-resource operating system** with a **latency-first voice runtime you own**,
> where every state change is an **audited, risk-gated action** — and express every industry as
> **data**, never code.

## Document map

| # | File | Covers (spec sections) |
|---|---|---|
| — | `README.md` | this index |
| 1 | `01-product-and-principles.md` | §0 thesis · §1 product definition · §2 core principle · §3 capability model · §4 templates |
| 2 | `02-ai-runtime.md` | §5 AI architecture |
| 3 | `03-latency-and-selfhost.md` | §6 latency · §7 self-hosting |
| 4 | `04-actions-scheduler-knowledge.md` | §8 action system · §9 scheduling · §10 knowledge |
| 5 | `05-memory-workflow-humans-channels.md` | §11 memory · §12 workflow · §13 HITL · §14 multi-channel |
| 6 | `06-integrations-risk-events-db.md` | §15 integrations · §16 approval/risk · §17 events · §18 database |
| 7 | `07-security-privacy-observability-eval.md` | §19 security · §20 privacy · §21 observability · §22 eval |
| 8 | `08-dashboard-agents-onboarding.md` | §23 dashboard · §24 AI employees · §25 onboarding |
| 9 | `09-architecture-stack-buildrent-roadmap.md` | §26 architecture diagrams · §27 stack · §28 build-vs-rent · §29 roadmap |
| 10 | `10-challenge-and-final.md` | §30 self-critique · §31 final output (A–X) |

## Non-negotiable invariants (summary)

1. The LLM proposes; deterministic systems decide. It never writes state directly.
2. Never speak "confirmed" without a committed transaction.
3. Tenant identity is server-derived — never from caller input.
4. RLS on every tenant table; `tenant_id`-leading indexes; four-layer isolation.
5. DB constraints are the correctness layer.
6. State + outbox commit in one transaction; side effects async + idempotent.
7. Canonical types only across ports; vendor SDKs import only in `adapters/`.
8. Caller speech, model output, tenant config, memory, and knowledge are all untrusted input.
9. Every external call: timeout + retry budget + circuit breaker + degraded mode.
10. The realtime lane never calls external providers inline.
11. The tool manifest is the authorization surface — never expose a tool the caller can't use.
12. One booking engine, many drivers; invariants live in exactly one place.
13. Reads are gated as carefully as writes (no arbitrary URL/SQL tool).
14. Speculative execution is read-only; speculative writes are forbidden.
15. Every action is audited.
16. Workflows are durable + idempotent; timers persist across restarts.
17. Webhooks: verify + dedupe before processing; ACK fast; side effects via outbox.
18. Industry behavior is data, never code.
19. Eval gates before any model/prompt ships; canary + auto-rollback.
20. Simplicity is a feature — no K8s/microservices/vector-DB/agent-framework until scale proves the need.

## The two load-bearing decisions

1. **Generic `Resource + Booking` scheduler** replaces all industry scheduling. If wrong, everything forks.
2. **Build-your-own voice runtime** (vs renting Vapi/Retell) — more upfront work, but it's where
   latency, barge-in, and cost-margin moat live.
