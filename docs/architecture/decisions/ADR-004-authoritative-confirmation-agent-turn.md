# ADR-004 — Authoritative confirmation + `/v1/agent/turn` fail-closed

> Status: accepted.

## Context
Invariant #2: never speak "confirmed" without a committed transaction. The conversation agent's
`guard_reply` gate existed, but authority still derived from the LLM's prose (regex-matching
heuristics). Separately, the async `/v1/agent/turn` endpoint accepted a client-supplied
`tool_results` list and counted a bare `status == "success"` as a committed booking, so a client
could mint a confirmation without any database write.

## Problem
A confirmation must be provably server-derived: the model may *request* tools but never *write*
or *assert* state. Two leaks: (1) the positive-confirmation path checked model text rather than the
committed tool result; (2) the turn API trusted client claims of tool success.

## Decision
1. The only positive confirmation the caller ever hears is built server-side from the committed
   booking's `confirmation_code` (`authoritative_confirmation(code)`). `guard_reply` passes a
   reply through only when (a) it contains no confirmation mention, or (b) it carries the committed
   code and that code appears verbatim in the reply — otherwise the reply is replaced
   (`SAFE_FALLBACK`).
2. `committed_confirmation_code` reads only `ToolResultView(tool_name == "book_appointment",
   status == "success", data.confirmation_code)`; presence without a code is not a confirmation.
3. `/v1/agent/turn` no longer trusts client tool results. `run_turn` executes tools server-side
   (RLS-scoped) and `handle_turn` applies `guard_reply` with those server-derived results; the
   API surface carries no `tool_results` field.

## Alternatives Considered
- Keep regex-only confirmation detection: rejected — heuristic, doesn't bind a confirmation to a
  committed row.
- Allow LLM to speak the code it *intended* to confirm: rejected — unverifiable against the DB.
- Keep client tool results but require a code echo: rejected — still trusts a client-supplied
  status, violating server-derived truth.

## Why This Decision
Postgres is the only source of business truth (invariant #1) and confirmation is a business truth;
the server must author it from the committed transaction, not from model prose or client claims.

## Consequences
- Positive confirmations are always DB-backed and localized from the real code; any hallucinated or
  bare-success confirmation is replaced. `/v1/agent/turn` is now fail-closed (no tool results ⇒ no
  confirmation).

## Risks
- A model that echoes a wrong code when none committed still gets replaced (safe). A model that
  omits the code on a real success gets a server-authored confirmation instead — acceptable.

## Verification
- `tests/unit/test_agent.py`: guard replaces code-less confirmations on success, replaces a wrong
  code, fails closed on bare success; authoritative code path passes through.
- `tests/api/test_agent_turn.py`: `test_agent_turn_cannot_mint_confirmation_from_client_status`.
- Full suite green (this session, before P2/P3 sweep).
