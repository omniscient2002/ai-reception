---
name: backend-engineering
description: Apply the repository's backend conventions for validation, errors, timeouts, retries, idempotency, logging, and provider abstraction
whenToUse: Before and during any change to API, application, domain, infrastructure, or worker code
---

# Backend Engineering

## Purpose
Keep the FastAPI/SQLAlchemy monolith consistent and resilient: structured errors, explicit
timeouts, safe retries, idempotency, and provider isolation.

## When to use
- Any `src/receptionist` backend change.

## Required inspection
- `src/receptionist/api/main.py` (app, middleware, error handlers) and `api/deps.py`, `api/auth.py`.
- `src/receptionist/application/*` (services, unit-of-work), `src/receptionist/domain/errors.py`.
- `src/receptionist/infrastructure/db/{engine,models,repositories}.py`.
- `src/receptionist/_logging.py`/`telemetry.py` for log/metric conventions.

## Procedure
1. Inspect patterns, service boundaries, error handling, tests, and dependency usage first.
2. Implement with: input validation, structured (Problem+JSON) errors, explicit timeouts, safe
  retries, idempotency keys, structured logging + correlation ids, metrics, provider abstraction.
3. Ensure an external provider failure degrades gracefully and does not crash unrelated work.

## AI Reception-specific considerations
- Side effects go through the outbox (state + outbox in one transaction), executed by arq workers.
- Tenant writes always run under RLS as `app_user`; trusted paths use the owner role.
- `except Exception:` must not swallow silently — log before returning UNAVAILABLE.

## Expected outputs
- Working code + tests + any schema/migration + updated doc/changelog entry.

## Failure handling
- External call failures follow rule 9 (timeout + retry + circuit breaker + degraded mode).

## Rules
- Domain imports nothing internal; adapters own vendor SDKs; only `composition.py` wires them.

## Evidence requirements
- Tests executed (`make test-unit` minimum) and reported with results, not claims.