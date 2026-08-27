---
name: performance-reliability
description: Track and optimize call, STT, LLM, TTS, API, and database latency plus timeout, retry, error, and fallback behavior using measurements, not intuition
whenToUse: For latency, throughput, cost, or reliability work across the voice or backend path
---

# Performance & Reliability

## Purpose
Reduce latency, error rate, and cost per call while preserving graceful degradation under
provider failure.

## When to use
- Streaming pipeline work, model choice, timeout/retry tuning, capacity, or outage hardening.

## Required inspection
- `src/receptionist/adapters/voice/exotel/agentstream.py` (per-stage timing).
- `src/receptionist/adapters/llm/router.py`, `adapters/stt/*`, `adapters/tts/*`.
- `docs/features/latency-streaming-pipeline.md`, `docs/KNOWN_ISSUES.md`.

## Procedure
1. Instrument: call setup, STT, LLM, TTS, end-to-end response, API, DB latency; timeout, retry,
  error, transfer-failure, abandonment, provider-failure, cost-per-call rates.
2. Evaluate timeouts, retries, fallback, degraded modes, reconnects, provider outages, graceful
  failure against rule 9.
3. Optimize using measurements, not intuition; re-measure after each change.

## AI Reception-specific considerations
- Current voice path is non-streaming and sequential (5–30 s/turn); the streaming design is
  planned, not built.
- Per-turn `httpx.AsyncClient`, no circuit breaker on STT/TTS/telephony, and N+1 slot queries are
  known P2s.

## Expected outputs
- A before/after measurement report (latency, error, cost) and the changes made.

## Failure handling
- Do not claim improvement without before/after numbers.

## Rules
- Measure, then optimize; add a circuit breaker to every external call.

## Evidence requirements
- Latency/error/cost claims cite instrumented measurements.