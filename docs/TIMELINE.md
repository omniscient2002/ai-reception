# TIMELINE.md — Chronological Record

Dates are IST (2026-08-21); container log timestamps are UTC (2026-08-20 late evening), which
reconcile to 2026-08-21 IST (UTC+05:30). The repository has **no git commit history**
(VERIFIED: `git log` → "does not have any commits yet"); all files are staged as a single
uncommitted snapshot. This timeline records the live-voice debugging/booking session.

## Session: "AI never responds" → end-to-end booking (2026-08-21)

1. **Symptom reported**: caller says "Hello", call stays connected, AI never responds; Exotel
   media confirmed reaching `/agentstream`.
2. **Initial instrumentation**: added per-stage structured logs (media → PCM → STT → LLM → TTS →
   outbound) and per-stage exception capture (`agentstream_turn_failed` with `stage`), replacing
   silent exception swallowing in the asyncio turn task.
3. **Discovery 1 (turn never fires)**: live logs showed `agentstream_media` chunks arriving
   continuously (640 B / 20 ms) with **no** `agentstream_silence`/`agentstream_stt`. Root cause:
   end-of-turn was detected as "800 ms gap between messages", but Exotel streams audio (silence
   included) non-stop, so the gap never occurred. **Fix**: content-based VAD (D-01).
4. **Discovery 2 (turn-2 LLM 400)**: after VAD fix, first turn worked; second turn failed with
   Gemini `400 … Unknown name "content"`. Root cause: `GeminiAdapter` passed `{role, content}`
   history through unchanged; Gemini needs `{role, parts:[{text}]}` and `assistant`→`model`.
   **Fix**: D-02.
5. **Discovery 3 (provider outage)**: Gemini began returning `503` on every call (free-tier
   throttle). Added retry/failover (D-03); user supplied an aihubmix OpenAI-compatible endpoint
   and key → aihubmix primary, Gemini fallback (D-04).
6. **Discovery 4 (barge-in turn drop)**: caller's second utterance during turn-1 processing was
   silently discarded (`_ready_signaled` lockout + `turn_task.done()` guard). **Fix**: serialize
   turns through an `asyncio.Queue` worker.
7. **Discovery 5 (booking out of scope)**: "it talks but can't book" — the AgentStream loop was
   speech-only. Implemented tool loop (`run_turn`), adapter tool-history serialization, tenant
   resolution + `execute_tool` wiring, seeded Exotel number (D-05).
8. **Discovery 6 (STT 30 s limit)**: Sarvam rejected > 30 s audio on long-pause turns. **Fix**:
   25 s buffer cap (D-06).
9. **Discovery 7 (session factory)**: `TypeError: 'async_sessionmaker' … async context manager`
   crashed the WebSocket; fixed the `session_factory()()` call (D-07).
10. **Outcome**: full booking flow verified live — `check_availability=success` →
    `book_appointment=success` → `appointments` row `CONFIRMED` with confirmation code.
11. **Latency analysis**: measured STT ~0.5–1.2 s, LLM 2–27 s (reasoning model), TTS 2–5 s,
    all sequential/one-shot. Documented production streaming targets (`docs/architecture/02`).

## Verification milestones (observed)

- `pytest tests/unit` → 128 passed (last full run).
- `ruff check` and `mypy --strict` clean on all changed files.
- DB verification: `appointments` `CONFIRMED` rows present; `tool_executions` recording
  `check_availability`/`book_appointment` `success`.

## Not yet done (UNVERIFIED / TODO)

- Full `make test` (db/integration/api/security/concurrency) in a clean container run.
- Live Vapi path, WhatsApp Cloud API (real), calendar sync, Razorpay.
