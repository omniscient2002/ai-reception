---
name: deployment-operations
description: Inspect and verify runtime, Docker, environment, secrets, CI/CD, health, migrations, rollback, and monitoring before and during deployment
whenToUse: For any deploy, environment change, or operational runbook work
---

# Deployment & Operations

## Purpose
Deploy safely with verification, and operate the system with known health and rollback paths.

## When to use
- Builds, releases, environment/config changes, and runbook authoring.

## Required inspection
- `docker-compose.yml`, `deploy/local/api.Dockerfile`, `.github/workflows/ci.yml`, `Makefile`.
- `src/receptionist/config.py`, `.env.example` (names only), migration tooling.
- `docs/OPERATIONS.md` (setup/run/deploy/health/recovery).

## Procedure
1. Inspect runtime, Docker, environment, secrets, CI/CD, infrastructure, health checks, startup,
  shutdown, migrations, rollback, monitoring.
2. Before deploy verify: build, tests, configuration, secrets, migration safety, health checks,
  rollback strategy, observability.

## AI Reception-specific considerations
- Dependency surfaces differ: CI installs `requirements.txt`; Docker installs
  `requirements-lock.txt` (boto3 currently missing from the lock — S3/SES break in-image).
- Migrations run via Alembic; destructive or irreversible migrations require explicit approval.

## Expected outputs
- A deploy plan with verification checklist and rollback steps, then the executed result.

## Failure handling
- Never deploy blindly; abort and report when any pre-flight check fails.

## Rules
- Production/irreversible actions require approval; keep secrets out of configs.

## Evidence requirements
- Record the commands run and their outputs for build/test/migration verification.