---
name: release-management
description: Gate a release with status, diff, tests, lint, type checks, build, security and dependency review, migrations, docs, and a rollback plan
whenToUse: Before tagging or shipping a release
---

# Release Management

## Purpose
Ship only after a verified gate, with a recorded release report and rollback plan.

## When to use
- Any versioned release or production change pre-publish.

## Required inspection
- `git status`/`git diff`, `Makefile` (`test`, `lint`, `typecheck`), CI workflow,
  `docs/CHANGELOG.md`, migrations.

## Procedure
1. Run the gate: git status, git diff, test suite, integration tests, lint, type checks, build,
  security review, dependency review, migrations, documentation, changelog.
2. Produce a release report: version, changes, validation, known issues, deployment steps,
  rollback plan, final verification.

## AI Reception-specific considerations
- The 100-concurrent booking test, RLS isolation tests, and eval (zero fabricated confirmations)
  are release blockers if red.

## Expected outputs
- A release report with the full gate results and a rollback plan.

## Failure handling
- A red gate blocks the release; report exactly what failed, do not ship anyway.

## Rules
- Never claim a gate passed without executing it.

## Evidence requirements
- Attach command outputs (test counts, lint/typecheck results) to the report.