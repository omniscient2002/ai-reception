# INCIDENTS.md — Bugs & Problems

Each incident: **Symptom → Root cause → Investigation → Fix → Prevention**. All were observed
in the 2026-08-21 session unless noted. No private reasoning is recorded — only observable
evidence (logs, traces, test output).

---

## INC-1: "Caller says Hello, AI never responds" (turn never fires)

- **Symptom**: Exotel media reached `/agentstream`, but `process_turn()` never ran — no STT, no
  LLM, no TTS, no response.
- **Root cause**: end-of-turn detection used "800 ms with no WebSocket media message", but Exotel
  streams audio continuously (silence included). The silence task was cancelled/rescheduled every
  ~20 ms and never fired.
- **Evidence**: logs showed `agentstream_media` (chunk 640 B) arriving every ~20 ms with no
  `agentstream_silence`; `media_format = {encoding: base64, sample_rate: "16000", bit_rate: 128kbps}`.
- **Fix**: content-based VAD (amplitude threshold 500, 500 ms trailing silence) in
  `adapters/voice/exotel/agentstream.py` (D-01).
- **Prevention**: unit tests `test_vad_*` in `tests/unit/test_agentstream.py`.

## INC-2: Second turn fails — Gemini 400 "Unknown name content"

- **Symptom**: first turn OK; every subsequent turn returned
  `gemini error 400: Invalid JSON payload … Unknown name "content" at 'contents[0]'`.
- **Root cause**: `GeminiAdapter.complete_turn` passed history `{role, content}` verbatim into
  Gemini `contents`, which requires `{role, parts:[{text}]}` (and `assistant`→`model`).
- **Fix**: `_to_gemini_content` translator (D-02).
- **Prevention**: `test_gemini_history_translated_to_parts` in `tests/unit/test_llm_adapters.py`.

## INC-3: Gemini free-tier 503s / slowness

- **Symptom**: intermittent then constant `503 Service Unavailable` on Gemini LLM calls; successful
  calls took ~2–4.6 s. Turns failed (`agentstream_turn_failed stage=llm error=gemini unavailable: 503`).
- **Root cause**: external — Gemini free-tier throttling/overload (not our code). Direct probe
  reproduced 503s.
- **Fix**: LLM retry/failover (D-03) + aihubmix as primary (D-04).
- **Prevention**: a paid/stable LLM key or fallback provider is required for production
  (see `KNOWN_ISSUES.md`).

## INC-4: Second utterance dropped while a turn is in flight (barge-in)

- **Symptom**: caller spoke again while the AI was still processing; that utterance was lost and
  never answered.
- **Root cause**: the route did `if session.on_media(...) and (turn_task is None or turn_task.done())`
  — when busy, the ready signal was discarded, and `_ready_signaled` locked out re-triggering.
- **Fix**: single `asyncio.Queue` + one turn worker serializes turns (no drop).
- **Prevention**: manual multi-turn live test (VERIFIED both turns reply).

## INC-5: Sarvam STT "Audio duration exceeds 30 seconds"

- **Symptom**: `sarvam error 400: Audio duration exceeds the maximum limit of 30 seconds` on
  turns where the caller paused a long time.
- **Root cause**: the input buffer accumulates all inbound audio between turns (including long
  silences), exceeding Sarvam's 30 s cap.
- **Fix**: cap the STT input to the trailing 25 s (D-06).
- **Prevention**: long-pause turns now succeed (VERIFIED).

## INC-6: WebSocket crash — `async_sessionmaker` not an async context manager

- **Symptom**: call hung up after ~1 s; traceback `TypeError: 'async_sessionmaker' object does not
  support the asynchronous context manager protocol`.
- **Root cause**: `async with session_factory() as owner` — `session_factory()` returns an
  `async_sessionmaker`, which must be *called* to yield an `AsyncSession`.
- **Fix**: `async with session_factory()() as owner` (D-07).
- **Prevention**: tenant-resolution path now exercised on every call.

## INC-7 (pre-existing, not from this session): raw `print()` in policy.py

- `src/receptionist/conversation/policy.py:17` uses `print(f"sanitized_prompt_content: {text}")`
  instead of structlog — leaks prompt content to stdout. **TODO** (see `KNOWN_ISSUES.md`).
