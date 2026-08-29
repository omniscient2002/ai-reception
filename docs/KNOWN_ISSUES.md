# KNOWN_ISSUES.md — Unresolved Problems & Technical Debt

Each item: **severity · status · evidence**.

## Latency (HIGH · PARTIAL)

- The voice pipeline is **non-streaming and sequential** (one-shot STT → LLM → TTS). Measured
  per-turn ~5–30 s; the LLM is the dominant cost.
- **Streaming STT (Priority #1) is now implemented** (`conversation/stt_stream.py` +
  `deepgram_streaming.py` finalize-driven + `AgentStreamSession`): audio streams during speech and
  finalizes at end-of-turn instead of retranscribing the buffer. **UNVERIFIED** against a live
  Deepgram key — no real STT-latency/FMR numbers measured yet (see `CHANGELOG.md`).
- Primary LLM `deep-deepseek-v4-pro` is a **reasoning model** (`reasoning_content`) — one turn
  logged `llm_retry … openai timed out` then 27 s `check_availability` latency.
- Fix path (design exists in `docs/architecture/02-call-lifecycle-realtime.md`): streaming LLM,
  streaming/sentence-chunked TTS, non-reasoning flash model.
  Detailed implementation plan: `docs/features/latency-streaming-pipeline.md`.

## Model choice (HIGH · TODO)

- `deep-deepseek-v4-pro` is reliable but slow and inconsistent about emitting tool calls without
  a strong prompt. A non-reasoning function-calling model (e.g. deepseek-chat/v3 or a flash model)
  is recommended. Needs a decision from the project owner (see `DECISIONS.md` D-04 trade-off).

## `import-linter` not enforced (MEDIUM · TODO)

- `docs/architecture/14-repository-api.md` and doc 17 reference `import-linter` in CI to enforce
  the dependency rule, but it is **not** in `requirements*.txt` or `.github/workflows/ci.yml`
  (VERIFIED). Boundaries are convention-only today.

## `.env.example` drift (MEDIUM · RESOLVED)

- `.env.example` now documents `OPENAI_BASE_URL`, `SARVAM_API_KEY`/`SARVAM_STT_MODEL`/
  `SARVAM_TTS_MODEL`/`SARVAM_VOICE`, `STT_PROVIDER`, `TTS_PROVIDER`, and the Exotel/
  AgentStream keys; model/voice names now match `config.py` defaults. (VERIFIED.)

## Raw `print()` in src (LOW · RESOLVED)

- `policy.py` now logs `sanitized_prompt_content` via structlog (stripped-char count, not raw
  text); the dormant `voice/exotel/worker.py` (which contained the last print) was deleted.
  No `print()` remains in `src/`. (VERIFIED.)

## Standalone Exotel worker (LOW · RESOLVED)

- The dormant gap-based `voice/exotel/worker.py` (port 5001) was deleted; the active path is the
  API `/agentstream` route (content-VAD + tool loop). (VERIFIED.)

## Model-name drift (LOW · RESOLVED)

- `.env.example` now matches `config.py` default `gemini-3.6-flash`. (VERIFIED.)

## Not yet demonstrated (UNVERIFIED · TODO)

- Full `make test` (db/integration/api/security/concurrency) green in a clean env.
- Live Vapi webhook path, real WhatsApp Cloud API, Google/MS calendar sync, Razorpay webhook.
- Production deployment (Terraform/ECS) — no config exists in-repo.

## Recording/transcript retention & DPDP workflows

- Designed (`docs/architecture/10-privacy-dpdp.md`); storage adapter is a stub. Not implemented.
