# ADR-003 — /agentstream tenant isolation + endpoint authentication

> Status: accepted.

## Context
The live Exotel AgentStream WebSocket (`/agentstream`) resolves a tenant from the destination `to`
number and attaches a tenant-scoped tool executor. As built: (1) if the destination number had no
matching active `PhoneNumber`, the resolver fell back to the FIRST active phone number of any
tenant; (2) the WebSocket was accepted with no authentication at all.

## Problem
Invariant #3: tenant identity is server-derived, never guessed. The fallback routed a call to an
arbitrary tenant's agent; the unauthenticated socket let anyone reach a live tenant agent and
consume STT/LLM/TTS.

## Decision
1. Resolve the destination ONLY by exact E.164 match (`_resolve_phone`); an unknown destination
   resolves to no tenant and the session stays speech-only (no tool executor). The "first active
   number" fallback is removed.
2. Authenticate the WebSocket with a shared query token (`?token=`, settings `agentstream_token`),
   verified constant-time before `accept()`. Missing/mismatched/unconfigured token fails closed
   (close 1008).
3. Extract both into small, unit-testable helpers (`_agentstream_authorized`, `_resolve_phone`).

## Alternatives Considered
- IP allowlist for Exotel egress: brittle, provider-specific, unverifiable in dev.
- Reuse `app_secret`: works, but conflates a general secret with the voice-plane credential.
- Reject unknown-destination calls outright: rejected — a silent speech-only session is louder to
  debug than a wrong-tenant attach and still never exposes any tenant's tools.

## Why This Decision
Exact-match resolution is the only safe reading of "tenant identity comes from the dialed number";
a query token is the provider-agnostic way to authenticate a provider-initiated WebSocket (the
token rides in the URL Exotel already dials).

## Consequences
- Unknown dialed numbers no longer reach any tenant's tools; the live endpoint now requires a
  shared token (`.env.example` documents `AGENTSTREAM_TOKEN`).

## Risks
- The token rides in a URL (visible in Exotel config and access logs); mitigate by keeping it a
  dedicated secret and not logging query strings.
- Fail-closed drops all live calls if the token is unset in a deployment — acceptable for a safety
  boundary; documented in `.env.example`.

## Verification
- `_agentstream_authorized` unit tests (fail-closed, constant-time).
- `_resolve_phone` integration test (unknown dest → None, no fallback; known dest → exact match).
- Full suite `pytest` green (228 passed); `ruff` + `mypy --strict` clean.