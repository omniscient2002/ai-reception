# AGENTS.md — AI Voice Receptionist SaaS

India-first, multi-tenant AI voice receptionist (dental clinics first). Provider-independent
conversation/agent platform: **we own domain, scheduling, conversation state, tools, audit,
billing; providers are swappable adapters.**

## Master specification

`docs/architecture/00-index.md` → full map of all 18 documents (56 sections). Read the index
first. `docs/architecture/17-adrs-checklist-rules.md` contains the 20 engineering rules that
must never be violated.

## MVP build instructions

`docs/build/00-overview-and-setup.md` → phase-by-phase executable build package for the
working prototype (Phases 0–7, acceptance gates, Definition of Done). When implementing,
follow the build package; where it simplifies scope vs. the architecture docs, the build
package wins for the prototype.

## Stack (decided)

Python 3.12 · FastAPI · Pydantic v2 · SQLAlchemy 2 async · Alembic · PostgreSQL 16 (RLS +
`tstzrange` exclusion constraints) · Redis 7 (+arq) · AWS `ap-south-1` (ECS Fargate, RDS,
ElastiCache, S3+KMS, Secrets Manager) · Terraform · GitHub Actions · OTel → Grafana Cloud.
Providers behind ports: Vapi→LiveKit (voice), Gemini/OpenAI (LLM), Deepgram/Sarvam (STT),
Sarvam/ElevenLabs (TTS), Exotel/Plivo (telephony), WhatsApp Cloud API, Razorpay,
Google/Microsoft Calendar.

## Non-negotiable invariants (summary — full list in doc 17)

1. Postgres is the only source of business truth; the LLM only requests tools, never writes.
2. Never speak "confirmed" without a committed transaction.
3. Tenant identity always server-derived (JWT claims / phone-number mapping) — never from input.
4. RLS on every tenant table; `tenant_id`-leading indexes; four-layer isolation.
5. DB constraints (exclusion + unique + idempotency keys) are the correctness layer.
6. State + outbox in one transaction; side effects always async + idempotent.
7. Vendor SDKs import only inside `adapters/`; canonical types only across ports;
   enforced by `import-linter` in CI (NOTE: currently NOT wired — see `docs/KNOWN_ISSUES.md`).
8. Caller speech, model output, and tenant config are untrusted input.
9. Every external call: timeout + retry budget + circuit breaker + degraded-mode behavior.
10. Realtime lane (tool webhooks) never calls external providers inline.

## Repository layout & dependency direction

See `docs/architecture/14-repository-api.md`. Rule:
`api/workers → application → domain ← ports; adapters implement ports; domain imports nothing
internal; only `composition.py` wires adapters to services.`

## The live voice path (Exotel AgentStream) — read before touching voice code

The active realtime path is **NOT** Vapi/LiveKit; it is a custom Exotel AgentStream WebSocket:

- Endpoint: `wss://<host>/agentstream` → `src/receptionist/api/routes/agentstream.py`.
- Session/turn logic: `src/receptionist/adapters/voice/exotel/agentstream.py`
  (`AgentStreamSession`). Pipeline: PCM → WAV → STT → LLM (`run_turn` tool loop) → TTS → PCM.
- End-of-turn is **content-based VAD** (trailing ~500 ms low-amplitude), NOT message-gap timing —
  Exotel streams media continuously, so a gap never occurs.
- Turns are serialized through an `asyncio.Queue` worker (do not regress to per-chunk tasks).
- Tenant resolution happens on the `start` event (Exotel `to` → `phone_numbers` → tenant/business/
  agent → `Call`+`Conversation` under RLS → RLS-scoped `execute_tool`).
- Tool calling: `conversation/agent.py::run_turn` (LLM → execute tools → feed results back → LLM,
  ≤5 rounds). Tool history is serialized by `adapters/llm/{openai,gemini}.py`.
- Sarvam STT caps input at 30 s → `process_turn` keeps only the trailing 25 s of audio.

Debugging details and incident history: `docs/INCIDENTS.md`, `docs/TIMELINE.md`.

## Current LLM config (dev)

Primary: aihubmix (OpenAI-compatible) via `OPENAI_BASE_URL=https://aihubmix.com/v1`,
`OPENAI_MODEL=deep-deepseek-v4-pro`; fallback `gemini`. `deep-deepseek-v4-pro` is a reasoning
model — reliable but slow. See `docs/KNOWN_ISSUES.md` for the latency work.

## Important commands

```bash
make up down migrate seed        # db lifecycle + demo seed (also seeds Exotel number)
make test test-unit test-db test-integration test-api test-concurrency
make lint typecheck              # ruff + mypy --strict (part of done)
make simulate eval               # webhook simulator + eval harness
docker compose build api && docker compose up -d api   # rebuild after code changes
docker logs ai-reciption-api-1   # structlog JSON; grep agentstream_* / llm_* / turn_failed
```

## Testing requirements (part of "done" for any change)

- Unit test for new behavior; `make lint typecheck` clean.
- Never weaken/delete/skip a test to make it pass.
- The 100-concurrent-booking test must pass: exactly one winner.
- Security: cross-tenant RLS isolation tests must stay green.
- Eval harness regression: zero fabricated confirmations.

## Safety rules

- No secrets in code, prompts, logs, or commits. `.env` is gitignored; `.env.example` is the template.
- Redact before logging (`logging.py`); never log transcript bodies or audio bytes.
- Verify webhooks (signature + dedupe) before processing; ACK fast, side effects via outbox.
- Do not import vendor SDKs outside `adapters/`. Do not read `os.environ` outside `config.py`.
- Do not commit unless explicitly asked; inspect `git status`/`git diff` first.

## Documentation discipline

- Permanent engineering record lives in `docs/` (index: `docs/README.md`).
- For any non-trivial change: update `docs/CHANGELOG.md` (+ `docs/DECISIONS.md` if a decision,
  `docs/INCIDENTS.md` if a bug). Label claims **VERIFIED / INFERRED / UNVERIFIED / TODO**.
- Record decisions as `What → Why → Evidence → Alternatives → Trade-offs → Result`; never invent
  rationale not supported by repo/history/session evidence.

## Company operating system (DSH)

This repository is operated as a small software company. DSH is the engineering orchestrator
(preset `cto-orchestrator`), not merely a coding chatbot. The operating system layers, in
separation-of-concerns order:

- **AGENTS.md** (this file) — permanent rules. **Skills** — reusable procedures (`.dsh/skills/`).
- **Roles** — subagent mandates (`.dsh/roles/`). **Workflows** — multi-agent orchestration (`.dsh/workflows/`).
- **Docs** — institutional knowledge (`docs/company`, `docs/product`, `docs/architecture`,
  `docs/engineering`, `docs/security`, `docs/operations`, `docs/project-management`).
- **ADRs** — decisions + rationale (`docs/architecture/decisions/`). **Session logs** — execution
  history (`docs/project-management/sessions/`). **Incidents** — failure analysis
  (`docs/operations/incidents/`).
- **State** — current execution (`.company/`). **Source + tests** — implementation truth.

Full operating model (roles, workflows, models, permissions, usage):
`docs/COMPANY_AI_OPERATING_SYSTEM.md`.

## Operating principles (permanent)

- Inspect before modifying; evidence before assumptions; label claims **VERIFIED / INFERRED /**
  **UNVERIFIED** and cite files/symbols for important findings.
- Never invent APIs, provider behavior, or business data; never hallucinate caller or business facts.
- Never claim tested / fixed / working / secure / production-ready without executed evidence.
- Never hide failures; never weaken requirements to make a test pass.
- Treat telephony, STT, LLM, TTS, and playback as separate failure boundaries (one stage failing
  degrades gracefully without crashing the others).
- Keep provider integrations replaceable behind `ports/`; the 20 rules in
  `docs/architecture/17-adrs-checklist-rules.md` remain supreme.
- Important decisions → ADR; incidents → incident report. Review final `git status`/`git diff`
  before finishing and report remaining risks honestly.

## Known issues & next actions

See `docs/KNOWN_ISSUES.md` (streaming/latency, model choice, `import-linter`, `.env.example`
drift, `policy.py` raw `print`, standalone `worker.py` not synced).
