# Documentation Index

AI Voice Receptionist (dental-first) — engineering record. Start here.

> Labels used across `/docs`: **VERIFIED** (observed), **INFERRED** (from design+code),
> **UNVERIFIED** (claimed but not demonstrated), **TODO** (planned).

## Core

| File | Purpose |
|---|---|
| [`MASTER.md`](MASTER.md) | **master reference — the whole Phases 1–8 system, every decision, the security model, and the file map. Read this first.** |
| [`PROJECT.md`](PROJECT.md) | purpose, scope, requirements, status, goals, constraints |
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | system architecture, components, data flow, the live Exotel voice path |
| [`REQUIREMENTS.md`](REQUIREMENTS.md) | functional/non-functional requirements + implementation/test status |
| [`GLOSSARY.md`](GLOSSARY.md) | project terminology |

## Decision & history

| File | Purpose |
|---|---|
| [`DECISIONS.md`](DECISIONS.md) | ADRs + session decisions (what/why/evidence/alternatives/trade-offs) |
| [`TIMELINE.md`](TIMELINE.md) | chronological record of the debugging/booking session |
| [`CHANGELOG.md`](CHANGELOG.md) | dated changes and reasons |
| [`INCIDENTS.md`](INCIDENTS.md) | bugs: symptom → root cause → investigation → fix → prevention |
| [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) | unresolved problems, tech debt, next actions |

## Engineering

| File | Purpose |
|---|---|
| [`TESTING.md`](TESTING.md) | test suites, commands, verified results, failures |
| [`INTEGRATIONS.md`](INTEGRATIONS.md) | external services, config keys, protocols (no secrets) |
| [`SECURITY.md`](SECURITY.md) | threat model, trust boundaries, secrets, auth, risks |
| [`OPERATIONS.md`](OPERATIONS.md) | setup, run, deploy, health, logs, troubleshooting, recovery |
| [`CODEBASE_ANALYSIS.md`](CODEBASE_ANALYSIS.md) | architect-level repository analysis: bugs, risks, security, perf, debt, roadmap |

## Feature plans

| File | Purpose |
|---|---|
| [`features/latency-streaming-pipeline.md`](features/latency-streaming-pipeline.md) | sub-1 s streaming voice pipeline (design + phased implementation) |
| [`features/sub-500ms-ttfa-integration.md`](features/sub-500ms-ttfa-integration.md) | sub-500ms TTFA architecture + strangler-fig integration of the voice path onto the spine |
| [`features/sub-500ms-ttfa-implementation-plan.md`](features/sub-500ms-ttfa-implementation-plan.md) | detailed phase-by-phase plan (Phases 9–14) to execute the sub-500ms + spine integration |

## Company operating system (DSH)

| File | Purpose |
|---|---|
| [`COMPANY_AI_OPERATING_SYSTEM.md`](COMPANY_AI_OPERATING_SYSTEM.md) | how the project is operated as a company atop DSH |
| [`DSH_SETUP_REPORT.md`](DSH_SETUP_REPORT.md) | what this setup created / modified / validated |
| [`company/charter.md`](company/charter.md) · [`company/operating-model.md`](company/operating-model.md) · [`company/roles.md`](company/roles.md) · [`company/quality-bar.md`](company/quality-bar.md) | mission, operating model, roles, definition of done |
| [`product/vision.md`](product/vision.md) · [`product/roadmap.md`](product/roadmap.md) | product lens (technical roadmap: `CODEBASE_ANALYSIS.md` §13) |
| [`architecture/decisions/`](architecture/decisions/) | new ADR files + template |
| [`engineering/`](engineering/) · [`security/threat-model.md`](security/threat-model.md) · [`operations/`](operations/) · [`project-management/`](project-management/) | conventions, threat model, deploy/monitor/incidents, milestones/status/sessions |

DSH-native company config lives at the repo root: `.dsh/skills/` (20 skills), `.dsh/roles/`
(9 role mandates), `.dsh/workflows/` (8 workflows), `.dsh/presets/cto-orchestrator/` (preset
source; live copy registered at `~/.dsh/.agent-presets/cto-orchestrator/`). Current state:
`.company/`.

## Reference (deeper, existing)

- `docs/architecture/00-index.md` — master spec (18 docs, 56 sections) + the 20 engineering rules
  (full text in `docs/architecture/17-adrs-checklist-rules.md`).
- `docs/build/00-overview-and-setup.md` — prototype build package (Phases 0–7).
- `ops/runbooks/demo-script.md`, `ops/vapi/assistant-config.md` — runbooks and provider quirks.
- `AGENTS.md` (repo root) — rules future AI agents must follow.

## Repo at a glance

- Source: `src/receptionist/` · Tests: `tests/` · Deploy: `docker-compose.yml`,
  `deploy/local/api.Dockerfile` · CI: `.github/workflows/ci.yml` · Migrations: `db/migrations/`.
