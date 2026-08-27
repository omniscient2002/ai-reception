---
name: voice-ai-design
description: Treat the receptionist as a real-time distributed system and define expected behavior for every stage of the voice pipeline
whenToUse: When designing or changing the realtime voice path, STT/LLM/TTS, turn detection, or conversation latency
---

# Voice AI Design

## Purpose
Model the full caller loop as a latency-bounded, failure-isolated pipeline and define behavior per
stage before writing code.

## When to use
- Voice pipeline work, latency/barge-in fixes, model/provider changes, streaming migration.

## Required inspection
- `src/receptionist/adapters/voice/exotel/agentstream.py` (active path).
- `src/receptionist/conversation/agent.py` (`run_turn` tool loop).
- `src/receptionist/adapters/stt/*`, `adapters/tts/*`, `adapters/llm/*`.
- `docs/features/latency-streaming-pipeline.md`, `docs/KNOWN_ISSUES.md`.

## Procedure
1. Trace: caller → telephony → media → STT → turn detection → conversation state → LLM → tools →
  response → TTS → playback → caller.
2. For every stage define: expected behavior, latency budget, failure mode, retry, fallback.
3. Specify turn detection semantics (content VAD here, trailing ~500 ms) and serialization.
4. Specify interruption/barge-in, silence, partial vs. final transcripts, context window.
5. Specify hallucination and escalation handling.

## AI Reception-specific considerations
- Live turn latencies today are 5–30 s (non-streaming, sequential).
- Sarvam STT caps input at 30 s; `process_turn` keeps the trailing 25 s.
- Turns serialize through an `asyncio.Queue`; do not regress to per-chunk tasks.
- The confirmation gate is English-only; a 12-language gate is a documented P0.

## Expected outputs
- A stage-by-stage behavior and latency table plus a failure-isolation map and escalation matrix.

## Failure handling
- If a stage fails, define degradation (silence, retry, human transfer) — never crash the call.

## Rules
- Telephony, STT, LLM, TTS, playback are separate failure boundaries.
- Never claim a latency number without measuring it.

## Evidence requirements
- Latency/budget claims cite measurement or benchmark; behavior claims cite the code path.