---
name: product-requirements
description: Convert a business request into problem statement, requirements, constraints, acceptance criteria, and success metrics
whenToUse: When a new feature, change, or product decision is requested
---

# Product Requirements

## Purpose
Turn a vague ask into an implementable, verifiable specification. Never invent requirements the
business did not state; surface assumptions and open questions explicitly.

## When to use
- Before any feature work. The output feeds system-architecture and the implementation plan.

## Required inspection
- `docs/PROJECT.md`, `docs/REQUIREMENTS.md`, `docs/architecture/00-index.md` for existing scope.
- `docs/KNOWN_ISSUES.md` and `docs/CODEBASE_ANALYSIS.md` for current constraints.

## Procedure
1. Restate the request as a problem statement (who, what, why now).
2. Enumerate users: callers, business staff, administrators.
3. List goals and non-goals; list constraints (regulatory, infra, existing invariants).
4. Write requirements with acceptance criteria per requirement.
5. Define measurable success criteria (latency, success rate, cost per call).
6. Enumerate edge cases and open questions; tag each open question with an owner.

## AI Reception-specific considerations
- Cover: caller identity, supported intents (booking, info, transfers), unsupported intents,
  escalation-to-human, confirmation semantics (server-derived, never spoken without commit).
- The invariant 'never speak confirmed without a committed transaction' shapes acceptance criteria.
- Caller-facing truth must come from Postgres, never from the model.

## Expected outputs
- A requirements note with problem, users, goals, non-goals, requirements, constraints, acceptance
  criteria, success metrics, edge cases, open questions.

## Failure handling
- If the request conflicts with a documented invariant, flag it and record the tension; do not
  silently rewrite the invariant.

## Rules
- Never invent requirements; mark each as stated vs. inferred.
- Acceptance criteria must be testable.

## Evidence requirements
- Link each requirement to the source (request, doc, rule). Acceptance criteria cite the test that
  will verify them.