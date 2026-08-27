---
name: frontend-engineering
description: Analyze and enforce frontend component boundaries, state, error/loading states, accessibility, and security with reusable patterns
whenToUse: For any UI work in this repository's frontend or admin surface
---

# Frontend Engineering

## Purpose
Ensure any UI is consistent, accessible, and testable, reusing existing patterns rather than
reinventing them.

## When to use
- Admin dashboard, booking UI, or any client-side surface (existing or new).

## Required inspection
- Determine the current frontend state before assuming: inspect repo for any UI (`apps/`, `web/`,
  static assets, or admin templates). Note: the analysis found no dedicated frontend app in-repo —
  verify before building.
- `src/receptionist/api/routes/admin.py` (the served API surface the UI would consume).

## Procedure
1. Identify component boundaries and state management; reuse existing patterns.
2. Enforce API integration with: loading, empty, error, and success states.
3. Confirn accessibility, responsive behavior, performance, security, and observability.
4. Test important user journeys.

## AI Reception-specific considerations
- The UI is tenant- and role-scoped (admin API key or JWT; RBAC in `domain/rbac.py`).
- Never render or log transcripts/PII without authorization and redaction.

## Expected outputs
- UI with the four states (loading/empty/error/success), accessibility notes, and journey tests.

## Failure handling
- API errors surface clearly; never dump raw backend errors to users.

## Rules
- Avoid duplicated logic; reuse existing components and auth patterns.

## Evidence requirements
- User-journey tests or manual-verification steps are documented with results.