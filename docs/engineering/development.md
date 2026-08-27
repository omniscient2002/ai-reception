# Development Guide

Setup, run, and daily commands are documented in `docs/OPERATIONS.md` and the root `AGENTS.md`
(Important commands). The build-by-phase guide is `docs/build/00-overview-and-setup.md`.

## Daily loop
1. Load `project-discovery` to orient (or refresh) before changing code.
2. `make up migrate seed` for a seeded local DB (+ demo Exotel number).
3. Implement with tests; `make test-unit` while iterating.
4. `make lint typecheck` and the relevant integration suites before review.
5. Request `code-review`; update docs/changelog; review `git status`/`git diff`.

## Voice path note
The live path is Exotel AgentStream (`wss://<host>/agentstream`), not Vapi/LiveKit. Read the
the AGENTS.md section, and `adapters/voice/exotel/agentstream.py` before touching voice code.

## Environment
Copy `.env.example` to `.env` (never commit `.env`; never echo secret values).