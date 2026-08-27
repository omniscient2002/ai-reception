---
name: telephony-exotel
description: Own Exotel-specific engineering for routing, webhooks, media, call state, authentication, and systematic call debugging
whenToUse: For any Exotel AgentStream, number routing, webhook, or call-flow work or debugging
---

# Telephony — Exotel

## Purpose
Engineer and debug the Exotel integration as a governed boundary: authenticated, idempotent,
retry-safe, and observable.

## When to use
- Exotel AgentStream changes, number/tenant mapping, call routing, transfer, recording, or outage
  debugging.

## Required inspection
- `src/receptionist/api/routes/agentstream.py` (WebSocket endpoint + tenant resolution).
- `src/receptionist/adapters/voice/exotel/agentstream.py` (`AgentStreamSession`).
- `src/receptionist/config.py` (Exotel settings), `.env.example` (key names only).
- Seed: `scripts/seed_demo.py` (Exotel demo number), `docs/INCIDENTS.md`.

## Procedure
1. Document numbers, routing, flows, callbacks, and auth for the relevant path.
2. Webhook/WS handling must be: authenticated, validated, idempotent, retry-safe, observable.
3. Debug a live call stage by stage.

## Debug ladder (call arrival → termination)
call arrival → routing → webhook/ws → media → STT → LLM → TTS → playback → transfer/termination
→ callback → post-call processing. Identify last-working and first-failing stage with evidence.

## AI Reception-specific considerations
- Exotel streams media continuously; end-of-turn is content VAD, not a message gap.
- Tenant resolution maps Exotel `to` → `phone_numbers`; there is a known any-tenant fallback
  risk (`_resolve_tenant_and_setup`) to be removed, not relied upon.
- The WebSocket has no authentication today — treat as a P1 to close.

## Expected outputs
- Exotel boundary documentation; a call trace with timestamps and the first failing stage.

## Failure handling
- Never expose credentials; never log media bytes; correlate by call/session id.

## Rules
- Webhook/WS: authenticate, validate, dedupe, retry-safe, observable.

## Evidence requirements
- Debug conclusions cite logs/timestamps; every stage marked confirmed vs. suspected.