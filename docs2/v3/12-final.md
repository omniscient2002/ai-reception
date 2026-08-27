# 12 — Final output

## Executive thesis

A **Business Operating System for AI Employees**: a deterministic Business Runtime turns customer
interactions into safe, audited actions in milliseconds; the AI is a replaceable I/O device; every
industry is data (schemas + templates + policies), never code.

**The AI is the interface. The Business Runtime is the control system. The domain is the authority.
The business data becomes the moat.**

## The 18 non-negotiable invariants

1. AI never directly mutates authoritative state.
2. State transitions are deterministic.
3. PostgreSQL is authoritative.
4. Redis is never authoritative.
5. Speculation is read-only.
6. Stale decisions cannot mutate newer state.
7. Duplicate delivery cannot cause duplicate irreversible effects.
8. Intent never automatically becomes a mutation.
9. Policies remain configurable data.
10. Hard invariants remain domain/database logic.
11. Human interventions are authoritative.
12. Provider replacement does not require domain changes.
13. New industries are templates/data, not code forks.
14. AI employees never inherit authority during handoff.
15. Production failures feed evaluation.
16. Critical regressions can disable affected capabilities.
17. The system can operate in Safe Mode.
18. The platform remains a modular monolith until measured scale proves otherwise.

## The 40 most important engineering rules

1. The AI proposes; deterministic systems decide. It never writes state directly.
2. Never speak "confirmed" without a committed transaction (zero-fabrication is a hard invariant).
3. Tenant + person identity is server-derived — never from caller input.
4. RLS on every tenant table; `tenant_id`-leading indexes; four-layer isolation.
5. DB constraints (exclusion + unique + idempotency) are the correctness layer.
6. State + outbox commit in one transaction; side effects async + idempotent.
7. Canonical types only across ports; vendor SDKs import only in `adapters/`; lint-enforced.
8. Caller speech, model output, config, memory, and knowledge are all untrusted input.
9. Every external call: timeout + retry budget + circuit breaker + degraded mode.
10. The realtime lane never calls external providers inline.
11. The compiled tool manifest is the authorization surface — never expose a tool the caller can't use.
12. One booking engine, many drivers; invariants live in exactly one place.
13. Reads are gated as carefully as writes; no arbitrary URL/SQL tool.
14. Speculative execution is read-only; speculative writes are forbidden.
15. Every action writes an `ActionExecution` answering "why did the system do this?".
16. Decision Engine is pure; Execution Engine owns authoritative state — no god-object.
17. Trust is separate from auth; phone number alone never authorizes sensitive actions.
18. Workflows are durable + idempotent; timers persist across restarts.
19. Webhooks: verify + dedupe before processing; ACK fast; side effects via outbox.
20. Industry behavior is data; "needs code" = a missing generic capability.
21. Policy is data; state invariants are code/constraints — keep them in different places.
22. The router is deterministic; never an LLM deciding which LLM to call.
23. Truth has a hierarchy; customer claims may cite only layers 1–3 (§6).
24. Memory may influence tone, never tool arguments or state transitions.
25. Eval gates (intent, args, zero-fabrication, latency) before any model/prompt ships; canary + auto-rollback.
26. Synthetic monitoring runs continuously in prod and can disable a regressed capability/model.
27. Use compensation (sagas) only for multi-external flows; single-aggregate state is a DB transaction.
28. One promotion rule governs Level B → Level A; extensible objects can't silently rot.
29. Replacing a provider changes an adapter, not the domain — prove swaps behavior-neutral via evals.
30. Simplicity is a feature: no K8s/microservices/vector-DB/agent-framework until scale proves the need.
31. Intent is never equal to action — an inferred intent requires clarification + confirmation before any write.
32. Delivery is at-least-once; execution is idempotent; ownership is a lease — "exactly-once" is a lie, "exactly-once-in-effect" is the contract.
33. Every mutating capability has a kill switch (ENABLED/DEGRADED/DISABLED) and a safe, staged recovery.
34. The Context Engine budgets every block and tags provenance; nothing unauthorized enters the model.
35. Redis is a latency optimization, never the final authority; Postgres is the single source of truth.
36. Every irreversible external action is fenced by an execution claim — no two workers may perform it.
37. Stale approvals are voided by state-version; stale speculative reads are rejected by the DB constraint.
38. Human interventions are authoritative domain events; the AI resumes from state, not memory.
39. A Safe Mode exists that can disable high-risk/financial/destructive actions platform-wide without a deploy.
40. Every production failure is a regression test.

## The 30 most important product rules

1. Latency that feels human (p50 ~700 ms, p95 ~1.2 s first audio, barge-in).
2. Correctness businesses can *see* (audit trail, no fabrications).
3. Risk/approval controls that earn trust.
4. A scheduler that serves any resource type.
5. Templates as data → new verticals without code forks.
6. The compounding per-tenant Business data (data moat).
7. Self-host-friendly economics (own the loop, rent then own models).
8. Unified identity + conversation across channels.
9. Real human escalation with instant context, and clean handback.
10. Sandboxed custom integrations (connect anything, safely).
11. Durable workflows for real operations.
12. The "what needs attention" dashboard (an ops tool, not CRUD).
13. Speculative *reads* for instant answers.
14. Tiered routing (pay for intelligence only when needed).
15. A rigorous eval + canary system (measured quality, not vibes).
16. Privacy/consent first-class (DPDP-ready).
17. Provider portability as a *demonstrated* capability.
18. Onboarding in minutes with "42 passed, 2 warnings, 1 blocking".
19. Multi-agent teams sharing context safely.
20. Continuous synthetic monitoring so regressions never reach customers.
21. Business simulation before every publish.
22. Trust levels that gate risk proportionally.
23. Truth hierarchy that makes answers defensible.
24. An Offering model that binds price/duration/resources.
25. Provenance on every important fact.
26. Operational state is derived, never "remembered".
27. Cost-per-interaction visible to the owner, daily.
28. A compensation story for long-running flows.
29. Failure that degrades gracefully, never disconnects.
30. The AI asks before it acts on ambiguity — clarification is a feature, not friction.

## What I explicitly refuse to build

- **Not** a vertical/dental product — a generic core with templates.
- **Not** Kubernetes, microservices, or a service mesh before a measured reason exists.
- **Not** a separate vector database (pgvector suffices).
- **Not** an EAV model or "everything is JSON" (graduated A/B/C instead).
- **Not** per-tenant databases.
- **Not** in-house LLM/STT/TTS on day one (rent, then self-host on economics).
- **Not** a no-code workflow UI before the engine proves itself.
- **Not** an "agent framework" layered on the LLM (the platform *is* the runtime).
- **Not** arbitrary-URL or raw-SQL tools for the model, ever.
- **Not** speculative writes, auto-retry of mutations, or an LLM in the router.
- **Not** a giant "Business Brain" bucket (five explicit categories instead).
- **Not** renting the voice *control loop* (Vapi/Retell) — the loop is the moat (media transport may be rented).
- **Not** a "god-object" Business Runtime — Decision and Execution are separate engines.
- **Not** literally "exactly-once" execution — at-least-once + idempotency + leases instead.
- **Not** a generic "AI SaaS" — a category-defining AI Front Office.
