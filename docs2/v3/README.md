# V3 — Business Operating System for AI Employees

> A production-grade platform that works for almost any business — starting with an AI voice
> receptionist, becoming a complete AI-operated front office. This is the authoritative baseline
> specification. It supersedes the earlier V2 spec in `docs2/` (flat files at the parent level).

## Executive thesis

> Build a **deterministic Business Runtime** that turns a customer interaction into a **safe, audited
> business action** in milliseconds. The AI (STT/LLM/TTS) is a replaceable *input/output device*; the
> runtime — Decision/Execution, trust, policy, capabilities, domain transitions, events, audit — is
> the product. Express every industry as **data** (schemas + templates + policies), never code.

The platform is a **Business Operating System**: the AI employee is the *front end*; the OS is the
control loop that makes "a customer said something" become "the right thing happened, provably".

**The AI is the interface. The Business Runtime is the control system. The domain is the authority.
The business data becomes the moat.**

## The core loop (read first)

```text
customer signal ─▶ Situation ─▶ Context Engine ─▶ AI (propose) ─▶ Clarification (if ambiguous)
                                                                      │
                                          ┌───────────────────────────┴──────────────┐
                                          ▼                                           ▼
                              DECISION ENGINE (pure)                     EXECUTION ENGINE (authoritative)
        CapabilityResolve → Identity → Trust → Authorize → Policy →    ExecutionClaim (lease) → DomainTransition
        Preconditions → Idempotency → Decision                          → Commit (state+outbox) → SideEffects → Done
                                                                      │
                                                        ActionExecution (audit, why?)
```

The AI never has authority. Decision/Execution is the only path to a state change, and every state
change leaves an `ActionExecution` that answers "why did the system do this?".

## The spine (what a small team builds first, and never gets wrong)

The architecture is a **narrow, deeply-correct write gate** with everything else attached to it:

```text
THE SPINE (build first, correctness-critical):            EVERYTHING ELSE (attaches to the spine):
  Proposal → Decision → Execution → Domain →               channels, templates, workflows, integrations,
  Transaction → Outbox → SideEffects → Audit               memory, knowledge, dashboard, evals, monitoring
```

- **The spine is small and deterministic.** It is the only path to a state change, and it is fully
  unit-testable without an LLM or a DB (Decision is pure; Execution is explicit idempotent steps).
- **Everything else is read or trigger plumbing.** Channels *deliver* proposals; templates *configure*
  capabilities/policies; workflows *schedule* capabilities through the same gate; integrations *carry*
  side effects. None of them is a second path to mutation.
- **Rule of the spine:** if a feature needs to write state, it must route through the spine or it is
  rejected at review. This is the single property that keeps the system correct as it grows.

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

## Audit of the current V3 (A–L)

**A. What V3 gets right.** The "AI proposes / deterministic decides" thesis; the Decision/Execution
split; the compiled tool manifest as the authorization surface; truth categories + hierarchy; the
graduated A/B/C domain model; trust separate from auth; read-only speculative execution; one booking
engine with DB-enforced overlap; the deterministic 5-path router; Postgres+RLS+outbox spine;
execution leases; templates-as-data; Safe Mode; synthetic monitoring as P0.

**B. What must remain unchanged.** The thesis and the proposal→decision→execution→domain→transaction→
outbox→side-effects→audit flow; the capability gate; the truth hierarchy; the graduated domain model;
the resource graph + Offering (no graph DB); the deterministic router; the modular monolith; the
"templates never contain code" rule.

**C. Real contradictions (now resolved).**
1. Decision used to also mutate (stage 8–9) — resolved by the Decision/Execution split.
2. "Stateless runtime" vs "records the ActionExecution" — resolved: engines are stateless; audit is a
   lifecycle artifact written by the Execution Engine.
3. Situation "immutable" yet "refreshed per turn" — resolved by the derived-view contract (§3).
4. Latency budget said "prefetched tool = 0 ms" while commit re-validates — resolved: re-validation is
   explicitly the price of speculation (§42).
5. `confirmation: required` was binary — resolved with NEVER/OPTIONAL/REQUIRED + provider (§7).

**D. Real missing abstractions (now added in this revision).** `StateSnapshot` (§2), `ExecutionAttempt`
(distinct from the claim, §8), transaction classes (ATOMIC / IDEMPOTENT_EXTERNAL / SAGA / HUMAN_COMMIT,
§7), an explicit identity-resolution pipeline (contact point → evidence → identity → trust, §9), the
interaction budget (§3), provider-health routing (§22), a shared WorkItem contract + customer lifecycle
+ a deliberate non-addition of BusinessGoal (§25).

**E. Over-engineered areas (kept simple on purpose).** No graph database (the resource graph is
relations in Postgres); no Temporal (Postgres + arq workflows); no per-tenant DBs; no separate vector
DB (pgvector); no microservices day one; compensation bounded to sagas only; no no-code workflow DSL
before the internal engine proves itself.

**F. Under-specified areas (now tightened).** Crash recovery (leases + fencing + heartbeat); stale
approval/decision (state-version voiding); concurrency for irreversible actions (execution ownership);
Situation persisted-vs-ephemeral; capability health precedence + staged recovery; provider health in
routing; what exactly enters LLM context (Context Engine budgets + provenance).

**G. Security weaknesses → fixes.** Prompt injection, memory poisoning, malicious knowledge/templates,
schema poisoning, tool abuse, confused deputy, cross-agent privilege escalation, SSRF, webhook
forgery/replay, stale authorization/approval, provider compromise, data exfiltration — each mapped to
its defense location in §28/§28.1; the through-line is "the authorization surface is the boundary."

**H. Concurrency weaknesses → fixes.** Double-execution of irreversible effects (execution ownership +
fencing tokens); duplicate workflows (concurrency policy §19); stale slot holds (holds are DB rows, not
Redis-only); heartbeat/liveness for long runs (§8).

**I. Latency weaknesses → fixes.** Reasoning model in hot path (route to fast model); serial pipeline
(overlap); cold reads (speculative read-only); per-call HTTP (pooled + keepalive); no barge-in (owned
control loop). SLOs are p50/p95/p99, never guarantees (§14).

**J. Database weaknesses → fixes.** No giant EAV (typed Level A + schema-validated JSONB Level B); no
everything-as-JSON; tenant_id-leading indexes; exclusion constraints for booking correctness; selective
time-partitioning only for append-only tables (§26).

**K. Developer-experience problems → fixes.** The Decision Engine is pure (unit-testable without DB/LLM);
execution is explicit idempotent steps; capability registry bounded (~40 atomic); templates are data with
linting + eval scenarios; §50 gives each subsystem its interface/invariants/tests so a coding agent never
invents contracts.

**L. Product-level gaps → fixes.** Intent≠action (Clarification Engine); confirmation friction
(NEVER/OPTIONAL/REQUIRED); trust gating by scope; the "what needs attention" dashboard; onboarding with
PASSED/WARNING/BLOCKING; business simulation before publish; continuous synthetic monitoring.

## What changed in this revision (vs. the previous V3)

- `StateSnapshot` + optimistic-concurrency stale-decision rejection (§2, §4).
- `ExecutionAttempt` (one decision → N attempts) + transaction classes (§7, §8).
- Confirmation semantics NEVER/OPTIONAL/REQUIRED + provider (§7).
- Identity → authentication → trust → authorization pipeline + trust evidence/expiration/downgrade (§9).
- Interaction budget with graceful exhaustion (§3).
- Provider-health routing (§22).
- WorkItem shared contract, customer lifecycle, and the deliberate non-addition of BusinessGoal (§25).
- Machine-readable `source_truth_level` provenance enum (AUTHORITATIVE … GENERATED, §6).
- `SideEffectReceipt` + desired-vs-observed reconciliation (§8).
- `execution_mode` (SYNC | ASYNC | HYBRID) and capability `visibility` (AI/HUMAN/SYSTEM/INTERNAL/HIDDEN, §7).
- Capability-specific idempotency (no universal key formula) + `state_machine_version` checks (§7, §8).
- Shared `Lease` primitive (execution + workflow) + capability×template×version compatibility matrix (§8, §36).
- Safe Mode precedence (Safe Mode > global > tenant > agent, §28.1).
- Voice runtime: own the **control abstraction**, rent the transport initially, migrate later (§16).
- Implementation-readiness contract for every subsystem (§50).
- Phased self-critique (10×7 with MVP/V2/SCALE) and the 18 invariants locked in.

**Final convergence pass** (resolving the last tensions): `Situation` (view) vs `StateSnapshot`
(correctness) explicitly separated; a closed set of safe `transaction_class × execution_mode`
combinations; one reconciliation subsystem (not several) driven by `SideEffectReceipt`; reads gated
everywhere including the State/Fact path; workflows and humans execute through the *same* spine (no
backdoor to mutation); and "the spine" named as the small, never-wrong core.

## Document map

| File | Sections |
|---|---|
| `00-executive.md` | §1 thesis · §2 Decision/Execution + StateSnapshot · §2.5 Context Engine · §3 Situation + interaction budget · §4 graduated domain · §5 truth categories · §6 truth hierarchy |
| `01-capabilities.md` | §7 capability system (packs, kill switches, action contract, confirmation, transaction classes) · §8 Action lifecycle + ExecutionAttempt · §9 identity/trust · §10 resource graph + scheduler · §11 Offering |
| `02-ai-runtime.md` | §12 AI runtime · §12.1 Clarification Engine · §13 routing · §14 latency · §15 self-hosting · §16 voice runtime · §22 provider health |
| `03-memory-knowledge.md` | §17 memory · §18 knowledge |
| `04-workflow-humans-channels.md` | §19 workflow (+concurrency) · §20 HITL · §21 multi-channel |
| `05-integrations-risk-agents.md` | §22 integrations · §23 risk/approval · §24 multi-agent |
| `06-data-events.md` | §25 business model (+WorkItem, lifecycle, goals) · §26 database · §27 events · §42 speculation · §43 compensation · §44 event model |
| `07-security-privacy.md` | §28 security · §28.1 Safe Mode · §29 privacy |
| `08-observability-eval-monitor.md` | §30 observability · §31 synthetic monitoring · §32 evaluation |
| `09-dashboard-onboarding-templates.md` | §33 dashboard · §34 onboarding · §35 templates · §36 schema governance · §37 simulation |
| `10-stack-deploy-moat.md` | §38 build-vs-rent · §39 stack · §40 deployment · §41 failure/degradation · §45 moat · §46 roadmap |
| `11-diagram-repo-critique.md` | §47 final diagram · §48 repository · §49 self-critique |
| `12-final.md` | final output (40 eng rules · 30 product rules · 18 invariants · refuse-to-build) |
| `13-implementation-readiness.md` | §50 implementation contracts for every subsystem |
