# KNOWN_ISSUES.md — Unresolved Problems & Technical Debt

Each item: **severity · status · evidence**.

## Latency (HIGH · TODO)

- The voice pipeline is **non-streaming and sequential** (one-shot STT → LLM → TTS). Measured
  per-turn ~5–30 s; the LLM is the dominant cost.
- Primary LLM `deep-deepseek-v4-pro` is a **reasoning model** (`reasoning_content`) — one turn
  logged `llm_retry … openai timed out` then 27 s `check_availability` latency.
- Fix path (design exists in `docs/architecture/02-call-lifecycle-realtime.md`): streaming STT
  (VAD endpointing), streaming LLM, streaming/sentence-chunked TTS, non-reasoning flash model.

## Model choice (HIGH · TODO)

- `deep-deepseek-v4-pro` is reliable but slow and inconsistent about emitting tool calls without
  a strong prompt. A non-reasoning function-calling model (e.g. deepseek-chat/v3 or a flash model)
  is recommended. Needs a decision from the project owner (see `DECISIONS.md` D-04 trade-off).

## `import-linter` not enforced (MEDIUM · TODO)

- `docs/architecture/14-repository-api.md` and doc 17 reference `import-linter` in CI to enforce
  the dependency rule, but it is **not** in `requirements*.txt` or `.github/workflows/ci.yml`
  (VERIFIED). Boundaries are convention-only today.

## `.env.example` out of date (MEDIUM · TODO)

- `.env.example` does not document `OPENAI_BASE_URL`, `SARVAM_API_KEY`/`SARVAM_STT_MODEL`/
  `SARVAM_TTS_MODEL`/`SARVAM_VOICE`, `STT_PROVIDER`, `TTS_PROVIDER`, or the Exotel/AgentStream
  keys that the live path requires; its commented model names (`gemini-2.5-flash`,
  `saarika:v2`, `bulbul:v1`) diverge from `config.py` defaults (`gemini-3.6-flash`,
  `saarika:v2.5`, `bulbul:v3`).

## Raw `print()` in policy.py (LOW · TODO)

- `src/receptionist/conversation/policy.py:17` prints sanitized prompt content via `print()`
  instead of structlog. Should become a `logger.warning`. (INC-7.)

## Standalone Exotel worker not updated (LOW · TODO)

- `src/receptionist/adapters/voice/exotel/worker.py` (port 5001) still uses the old gap-based
  silence logic and does not receive the VAD/tool-loop fixes. It is a separate, currently-unused
  entrypoint; the active path is the API `/agentstream` route. Consider deleting or syncing it.

## Model-name drift (LOW · INFO)

- `config.py` defaults `gemini-3.6-flash`; docs and `.env.example` reference `gemini-2.5-flash`.
  Unify when the model is finalized.

## Not yet demonstrated (UNVERIFIED · TODO)

- Full `make test` (db/integration/api/security/concurrency) green in a clean env.
- Live Vapi webhook path, real WhatsApp Cloud API, Google/MS calendar sync, Razorpay webhook.
- Production deployment (Terraform/ECS) — no config exists in-repo.

## Recording/transcript retention & DPDP workflows

- Designed (`docs/architecture/10-privacy-dpdp.md`); storage adapter is a stub. Not implemented.
