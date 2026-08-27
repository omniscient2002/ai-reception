---
name: incident-response
description: Produce an evidence-based incident report covering impact, detection, timeline, root cause, mitigation, permanent fix, regression tests, and prevention
whenToUse: For serious failures or when an incident report entry is required
---

# Incident Response

## Purpose
Extract durable lessons from failures without stopping at a superficial explanation.

## When to use
- A production or correctness failure serious enough to warrant a record and permanent fix.

## Required inspection
- Logs/traces (`docker logs`, structlog), `docs/INCIDENTS.md` format, `docs/operations/incidents/`.

## Procedure
1. Record: summary, impact, detection, timeline, affected systems, last known healthy state,
  first failure, root cause, contributing factors, mitigation, permanent fix, regression tests,
  preventive actions.
2. File `docs/operations/incidents/INC-YYYY-NNN.md` and link it in `docs/INCIDENTS.md`.
3. Ensure mitigation (stop bleeding) precedes permanent fix.

## AI Reception-specific considerations
- Correlate the pipeline stages (telephony → STT → LLM → TTS → playback) to localize the first
  failing stage.

## Expected outputs
- A complete incident report with a regression test to prevent recurrence.

## Failure handling
- Never stop at a superficial explanation; keep asking why until a preventive action is defined.

## Rules
- Evidence-based; timeline uses timestamps; root cause is confirmed, not guessed.

## Evidence requirements
- Timeline entries cite logs; root cause cites the failing code path; regression test is named.