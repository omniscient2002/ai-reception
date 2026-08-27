---
name: observability
description: Require correlation ids and stage-level instrumentation so production issues can be answered from logs and metrics without reproducing the call
whenToUse: When adding or changing logging, metrics, tracing, or troubleshooting a production issue
---

# Observability

## Purpose
Make the system answerable: can you determine, for any call, what happened, where latency went,
and why it ended?

## When to use
- Log/metric/trace changes, correlation-id work, and incident troubleshooting.

## Required inspection
- `src/receptionist/_logging.py`/`telemetry.py` (structlog, redaction, OTel).
- Per-stage logging in `adapters/voice/exotel/agentstream.py`.
- `docs/OPERATIONS.md` for the current log/trace story.

## Procedure
1. Require correlation ids: call id, session id, request id, provider request ids, timestamps.
2. Track stage transitions, errors, model, tool calls, latency, token usage (where available).
3. Minimize sensitive data in logs (redaction must cover secrets, E.164, transcript bodies).
4. Verify the production checklist is answerable.

## Production questions (must be answerable)
- Did the call arrive? Did media connect? Did STT work? Did the LLM run? Did TTS run? Was audio
  returned? Where was latency? Why did the call terminate?

## AI Reception-specific considerations
- Structlog redaction masks secrets/E.164; never log audio bytes or transcript bodies.
- The global 500 handler and tool `except Exception` currently log nothing — observable gaps to fix.

## Expected outputs
- Correlation-id thread through the path plus dashboards/alerts or a documented gap list.

## Failure handling
- If a stage cannot be observed, that is itself a finding; add instrumentation before debugging.

## Rules
- Log redaction is mandatory; correlation ids are mandatory on the realtime path.

## Evidence requirements
- Show sample log lines/metrics proving each production question is answerable.