---
name: project-discovery
description: Build a complete evidence-based mental model of the repository before any substantial work
whenToUse: At the start of any non-trivial task, before modifying any code
---

# Project Discovery

## Purpose
Produce a defensible, cited inventory of the repository so later work is grounded in what actually
exists, not in assumption. This is a read-only activity.

## When to use
- Before implementing a feature, fixing a bug, or reviewing architecture.
- Whenever the session context is stale or a checkpoint was resumed.
- Before delegating to subagents that will not inherit full context.

## Required inspection (this repository)
- Root: `AGENTS.md`, `Makefile`, `pyproject.toml`, `requirements*.txt`, `docker-compose.yml`.
- Docs index: `docs/README.md`, `docs/architecture/00-index.md`, `docs/PROJECT.md`, `docs/ARCHITECTURE.md`.
- Entry points: `src/receptionist/api/main.py`, `src/receptionist/workers/main.py`, `src/receptionist/composition.py`.
- Config: `src/receptionist/config.py`, `.env.example` (names only, never values).
- Data layer: `db/migrations/versions/*`, `src/receptionist/infrastructure/db/models.py`.
- Live voice path: `src/receptionist/api/routes/agentstream.py`, `src/receptionist/adapters/voice/exotel/agentstream.py`.
- Conversation/tools: `src/receptionist/conversation/agent.py`, `src/receptionist/conversation/tools/`.
- Tests: `tests/` tree and the coverage it implies.
- Known state: `docs/KNOWN_ISSUES.md`, `docs/CODEBASE_ANALYSIS.md`, `docs/TIMELINE.md`.

## Procedure
1. Map the tree: `src` module count and layout, tests, migrations, deploy, CI.
2. Identify entry points and the dependency direction (`api/workers → application → domain ← ports`).
3. Trace the live call flow (AgentStream) and the booking flow (availability → book → outbox).
4. Inspect config and environment handling (no `os.environ` outside `config.py`).
5. Run the cheap truth commands only if asked: `make lint`, `make typecheck`, `make test-unit`.
6. Distinguish VERIFIED (read in source) from INFERRED (implied) from UNVERIFIED (docs claim).

## AI Reception-specific considerations
- There are TWO voice implementations: active Exotel AgentStream and dormant Vapi/LiveKit.
- Tenant identity is server-derived; RLS is the isolation layer; bookings are guarded by a
  tstzrange exclusion constraint and `appointments_one_per_day`.
- The confirmation gate is English-only (`connection/agent.py` CONFIRM_RE) — a known P0 risk.

## Expected outputs
- Repository map, architecture summary, live call flow, data flow, integration map.
- Risks and unknowns, plus an affected-files list for the planned task.

## Failure handling
- If a claim cannot be traced to a file, mark it UNVERIFIED; do not invent it.
- If tooling (migrations DB, containers) is unavailable, say so instead of guessing schema.

## Rules
- No code modification during discovery.
- Facts must be distinguishable from inference; cite file/symbol for every important finding.

## Evidence requirements
- Each finding carries a concrete path (and symbol/line where possible).
- Report the evidence basis (read directly, test run, grep result) next to each conclusion.