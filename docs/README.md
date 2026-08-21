# Documentation Index

AI Voice Receptionist (dental-first) — engineering record. Start here.

> Labels used across `/docs`: **VERIFIED** (observed), **INFERRED** (from design+code),
> **UNVERIFIED** (claimed but not demonstrated), **TODO** (planned).

## Core

| File | Purpose |
|---|---|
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

## Reference (deeper, existing)

- `docs/architecture/00-index.md` — master spec (18 docs, 56 sections) + the 20 engineering rules
  (full text in `docs/architecture/17-adrs-checklist-rules.md`).
- `docs/build/00-overview-and-setup.md` — prototype build package (Phases 0–7).
- `ops/runbooks/demo-script.md`, `ops/vapi/assistant-config.md` — runbooks and provider quirks.
- `AGENTS.md` (repo root) — rules future AI agents must follow.

## Repo at a glance

- Source: `src/receptionist/` · Tests: `tests/` · Deploy: `docker-compose.yml`,
  `deploy/local/api.Dockerfile` · CI: `.github/workflows/ci.yml` · Migrations: `db/migrations/`.
