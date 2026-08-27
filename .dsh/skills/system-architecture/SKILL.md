---
name: system-architecture
description: Analyze and design service boundaries, APIs, data, queues, caches, and failure/security boundaries with explicit alternatives and tradeoffs
whenToUse: For architectural decisions, new components, or significant change to existing structure
---

# System Architecture

## Purpose
Produce architecture decisions with traceable rationale and minimal unnecessary complexity.

## When to use
- New service/module, cross-cutting change, or when an existing decision no longer fits.

## Required inspection
- `docs/architecture/00-index.md` and the 20 rules in `docs/architecture/17-adrs-checklist-rules.md`.
- `docs/ARCHITECTURE.md`, `docs/architecture/14-repository-api.md`, `src/receptionist/composition.py`.
- Existing dependency direction and DB schema vs. migration history.

## Procedure
1. Document current architecture as fact (vs. docs claim).
2. Define target architecture; where unchanged, say so.
3. List alternatives with tradeoffs (cost, latency, operationa risk, migration).
4. Choose, and specify migration path, testing, observability, and rollback.
5. Verify the dependency rule holds: `api/workers → application → domain ← ports`.

## AI Reception-specific considerations
- Providers (LLM/STT/TTS/telephony/billing/calendar) stay behind `ports/` with adapters swapping.
- The realtime lane must not call external providers inline (outbox + workers).
- Decide each boundary's failure mode: telephony, STT, LLM, TTS, playback are separate.

## Expected outputs
- An ADR (current → target → alternatives → decision → why → consequences → risks → verification).

## Failure handling
- Do not rewrite history; if a decision changes, create a new ADR referencing the prior one.

## Rules
- Prefer modularity without unnecessary complexity; keep provider-specific code inside `adapters/`.

## Evidence requirements
- Every decision cites the constraint/rule it respects and the evidence that motivated it.