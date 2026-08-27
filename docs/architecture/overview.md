# Architecture — Overview (navigator)

This file is a table of contents, not a duplicate of the real architecture documents.

## Where the authoritative detail lives
- Master index (18 docs, 56 sections): `docs/architecture/00-index.md`.
- Executive architecture + live Exotel voice path: `docs/ARCHITECTURE.md`.
- Repository & API layout, dependency direction: `docs/architecture/14-repository-api.md`.
- The 20 engineering rules: `docs/architecture/17-adrs-checklist-rules.md`.
- Independent architect-level review (bugs, risks, roadmap): `docs/CODEBASE_ANALYSIS.md`.

## Decisions
- ADRs (decision records) and their rationale: `docs/DECISIONS.md`.
- New ADRs are filed in `docs/architecture/decisions/` (see `_template.md`).

## Ground rule
`api/workers → application → domain ← ports; adapters implement ports; domain imports nothing
internal; only composition.py wires adapters to services.` When this changes, update the real
architecture docs — this file stays a pointer.