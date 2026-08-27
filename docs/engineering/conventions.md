# Engineering Conventions

Canonical rules live in `AGENTS.md` and `docs/architecture/17-adrs-checklist-rules.md` (the 20
rules). This file records team-wide conventions for daily work.

## Language & layout
- Python 3.12; type hints everywhere (`mypy --strict` clean is part of done).
- Dependency direction: `api/workers → application → domain ← ports`; adapters implement ports.
- Vendor SDKs import only inside `adapters/`; canonical types only across ports.

## Code
- Structured (Problem+JSON) errors; explicit timeouts on every external call.
- Structured logging via structlog with correlation ids and redaction.
- Provider calls behind ports; only `composition.py` wires adapters.

## Data
- Postgres is the source of truth; RLS on tenant tables; `tenant_id`-leading indexes.
- State + outbox in one transaction; side effects async + idempotent.

## Done
- `make lint typecheck` clean; tests run and reported; see `docs/company/quality-bar.md`.