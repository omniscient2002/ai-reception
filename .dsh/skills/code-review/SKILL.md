---
name: code-review
description: Perform an adversarial senior-level review reporting correctness, regression, concurrency, security, performance, and maintainability findings with severity and evidence
whenToUse: Before merge, as the Reviewer role, or on demand for any non-trivial change
---

# Code Review

## Purpose
Catch defects and design problems another engineer would care about, adversarially and without
meaningless praise.

## When to use
- Every non-trivial change, pre-release, and as an independent check on implementation.

## Required inspection
- The full diff, surrounding call sites, tests, schema/migrations, and the rules in
  `docs/architecture/17-adrs-checklist-rules.md`.

## Procedure
1. Check: correctness, regressions, concurrency, state management, security, performance,
  maintainability, test coverage, API compatibility, observability, documentation, configuration.
2. For each finding record: severity, file, symbol/line, issue, impact, evidence, recommended fix,
  verification method.
3. Distinguish confirmed defects from concerns; do not report speculation as defect.

## AI Reception-specific considerations
- Pay attention to RLS scope leaks, the confirmation guard, tool authority, and the outbox
  idempotency lifecycle (dispatched vs. done).

## Expected outputs
- A severity-ordered review report with actionable, evidenced findings.

## Failure handling
- If a defect is not reproducible, say so; recommend the verification, do not assert.

## Rules
- Do not spend review space on meaningless praise; findings need evidence.

## Evidence requirements
- Each finding cites file/symbol/line and impact; recommendations include a verification method.