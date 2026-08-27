# Deployment

Operational runbooks, health, and recovery live in `docs/OPERATIONS.md`. This file is the
deployment checklist companion.

## Local (docker compose)
- `deploy/local/api.Dockerfile` installs `requirements-lock.txt` (note: CI installs
  `requirements.txt` — reconcile; boto3 missing from lock breaks S3/SES in-image).
- Services: postgres (5433) · redis · api (8000) · worker (arq); livekit/voice-agent not run.
- `docker compose build api && docker compose up -d api` after code changes.

## Pre-deploy verification (never deploy blindly)
1. Build passes. 2. Tests pass (unit + integration + concurrency + RLS isolation).
3. Config + secrets present (names, never values). 4. Migration safety + rollback plan.
5. Health checks. 6. Observability (correlation ids, metrics).

## Migration policy
Destructive or irreversible Alembic migrations require explicit approval.