# CHANGELOG.md

The repository has **no commit history** (VERIFIED). This changelog records the cumulative state
and the changes made during the 2026-08-21 live-voice/booking session. Format:
`What changed → Why → Evidence → Result` (summary; full rationale in `DECISIONS.md`, incidents in
`INCIDENTS.md`).

## 2026-08-21 — live voice path + booking (session work)

### Added

- Content-based VAD turn detection in `adapters/voice/exotel/agentstream.py` (D-01).
  Why: gap-based silence never fired. Evidence: live logs. Result: turns trigger.
- Per-stage structured logging + per-stage exception capture (`agentstream_turn_failed` with
  `stage`) across media/STT/LLM/TTS/outbound. Result: failing stage is now observable.
- `asyncio.Queue` turn serialization in `api/routes/agentstream.py` (fixes barge-in turn drop).
- `run_turn` tool loop + `respond_with_history` in `conversation/agent.py` (D-05).
- Tool-call/tool-result history serialization in `adapters/llm/openai.py` and `adapters/llm/gemini.py`.
- Tenant resolution + `Call`/`Conversation` creation + RLS-scoped `execute_tool` in
  `api/routes/agentstream.py`.
- `openai_base_url` setting (`config.py`) and wiring in `composition.py`.
- Exotel phone number seed (`scripts/seed_demo.py`): `+914048956896`.

### Changed

- `GeminiAdapter` history translation (`content`→`parts`, `assistant`→`model`) (D-02).
- `LlmRouter` retry + backoff + failover (D-03).
- `.env`: `LLM_PROVIDER=openai` (aihubmix primary), `LLM_FALLBACK_PROVIDER=gemini`,
  `OPENAI_MODEL=deep-deepseek-v4-pro`, `OPENAI_BASE_URL=https://aihubmix.com/v1`.
- `AgentStreamSession.process_turn`: 25 s buffer cap before STT (D-06); default `silence_ms` 500.
- `canonical.py`: `LLMToolCall.id` added; `LLMTurnRequest.history` widened to `list[dict[str, Any]]`.

### Fixed

- INC-1 (turn never fires), INC-2 (Gemini history 400), INC-3 (Gemini 503 → retry+fallback),
  INC-4 (barge-in drop), INC-5 (STT 30 s), INC-6 (`session_factory()()`).

### Verification

- `pytest tests/unit` → 128 passed; `ruff` + `mypy --strict` clean on changed files.
- Live call verified end-to-end booking (DB `CONFIRMED` rows, `tool_executions success`).

## Pre-session (baseline, VERIFIED present but no dated history)

- Full hexagonal prototype per `docs/build/*` and `docs/architecture/*`: domain, ports, application,
  conversation + 9 tools, adapters (STT/LLM/TTS/telephony/voice/messaging/calendar/billing/storage/
  identity), infrastructure (DB/RLS/Redis/outbox), API (health/admin/agent/agentstream/webhooks),
  workers (arq), tests (unit/db/integration/api/security/concurrency), evals, CI workflow.
