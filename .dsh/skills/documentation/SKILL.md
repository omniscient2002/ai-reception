---
name: documentation
description: Keep README, architecture, API, deployment, config, testing, security, ADRs, changelog, incidents, and status docs consistent with the actual code
whenToUse: When code changes meaning, a decision is made, an incident occurs, or docs drift
---

# Documentation

## Purpose
Keep institutional knowledge truthful: documentation reflects actual code, not aspiration.

## When to use
- Any non-trivial change, decision, or incident.

## Required inspection
- `docs/README.md` (index), `docs/ARCHITECTURE.md`, `docs/REQUIREMENTS.md`, the changelog and ADR
  conventions.

## Procedure
1. When architecture changes → update architecture docs.
2. When a decision changes → create/update an ADR in `docs/architecture/decisions/`.
3. When an incident occurs → create `docs/operations/incidents/INC-YYYY-NNN.md`.
4. Keep status/milestones current in `docs/project-management/` and `.company/`.

## AI Reception-specific considerations
- Respect the separation: AGENTS.md = permanent rules, skills = procedures, docs = knowledge,
  ADRs = decisions, sessions = history, incidents = failure lessons.

## Expected outputs
- Updated docs with the change reflected, registered in the index and changelog.

## Failure handling
- Do not fabricate history; mark claims VERIFIED/INFERRED/UNVERIFIED.

## Rules
- Documentation must reflect actual code; avoid duplication across layers.

## Evidence requirements
- Docs cite code paths and record the verification basis for factual claims.