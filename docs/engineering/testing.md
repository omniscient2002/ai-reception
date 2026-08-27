# Testing Guide

Canonical testing documentation and verified results live in `docs/TESTING.md`. This file adds
the company layer: philosophy and boundary coverage.

## Philosophy
Evidence → Test → Result → Interpretation. Never claim tested without executing; never weaken/
delete/skip a test to make it pass.

## Suites (`make` targets)
- unit · db · integration · api · concurrency · eval · simulate.

## Release-blocking invariants
- 100-concurrent booking test: exactly one winner.
- Cross-tenant RLS isolation tests green.
- Eval harness: zero fabricated confirmations.

## Boundary coverage
`integration-testing` skill governs telephony/AI/backend/queue boundaries (happy, failure,
timeout, retry, duplicate, degraded). A passing unit suite does not mean the voice system works.