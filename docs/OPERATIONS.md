# OPERATIONS.md — Setup, Run, Deploy, Troubleshoot

## 1. Prerequisites

- Docker + docker compose; Python 3.12 (for local host runs); `ngrok` (for Exotel/Vapi ingress).
- `.env` from `.env.example` (set `APP_SECRET`, `SARVAM_API_KEY`, `LLM_PROVIDER`+key, etc.).

## 2. Local setup & run

```bash
cp .env.example .env          # then fill in secrets
docker compose up -d postgres redis
make migrate seed             # PYTHONPATH=src alembic upgrade head + scripts/seed_demo.py
docker compose up -d api worker
```

- API: `http://localhost:8000` (`uvicorn receptionist.api.main:app`).
- Worker: `arq receptionist.workers.main.WorkerSettings` (outbox dispatcher + jobs).
- Optional: `livekit` + `voice-agent` services (not the active voice path).

## 3. Makefile targets (VERIFIED from `Makefile`)

```
up down migrate seed test test-unit test-db test-integration test-api
test-concurrency lint typecheck simulate eval lang
```

## 4. Exposing the voice endpoint

```bash
ngrok http 8000
# point Exotel AgentStream streamurl at: wss://<ngrok-host>/agentstream
```

## 5. Health checks & monitoring

- `GET /health/live` → `{"status":"ok"}` (liveness).
- `GET /health/ready` → `{"postgres":"ok","redis":"ok"}` (503 if either fails; 0.5 s timeouts).
- Logs: `docker logs ai-reciption-api-1` (structlog JSON). Key events:
  `agentstream_connected`, `agentstream_start`, `agentstream_media`, `agentstream_silence`,
  `agentstream_turn_trigger`, `agentstream_stt`, `agentstream_llm`, `agentstream_tts`,
  `agentstream_outbound`, `agentstream_turn_failed` (with `stage`), `llm_retry`, `llm_failover`,
  `agentstream_tenant_resolved`.
- Telemetry: OTel → Grafana Cloud when `OTEL_EXPORTER_OTLP_ENDPOINT` set; otherwise in-process no-op.

## 6. Useful DB checks

```bash
docker exec ai-reciption-postgres-1 psql -U app -d receptionist -c "\dt"
# bookings:
docker exec ai-reciption-postgres-1 psql -U app -d receptionist -c \
  "SELECT status, confirmation_code, start_at FROM appointments ORDER BY created_at DESC LIMIT 5;"
# tool executions:
docker exec ai-reciption-postgres-1 psql -U app -d receptionist -c \
  "SELECT tool_name, status FROM tool_executions ORDER BY created_at DESC LIMIT 5;"
```

## 7. Troubleshooting (see `INCIDENTS.md` for full detail)

| Symptom | Likely cause | Action |
|---|---|---|
| Call connects, no AI reply | turn never fires (continuous media) | check `agentstream_silence` present; VAD threshold |
| Turn 2+ Gemini 400 "Unknown name content" | history format | `adapters/llm/gemini.py` translator |
| `agentstream_turn_failed stage=llm ... 503` | LLM provider throttled | verify key tier; fallback provider |
| Sarvam "exceeds 30 seconds" | long pause accumulated | 25 s buffer cap (already applied) |
| WebSocket crashes on start | tenant resolution/session factory | check `agentstream_tenant_resolved`; `session_factory()()` |
| `agentstream_no_number` | Exotel number not in `phone_numbers` | run `make seed` (seeds `+914048956896`) |

## 8. Recovery / redeploy

```bash
docker compose build api && docker compose up -d api   # after code changes (source baked into image)
```

## 9. Production deployment

Design only (`docs/architecture/12-deployment-cicd-scaling-cost.md`): AWS `ap-south-1`, ECS
Fargate, RDS PostgreSQL 16 (Multi-AZ + PITR), ElastiCache Redis 7, S3+KMS, Secrets Manager,
Terraform, GitHub Actions CI/CD. **Not built** — no Terraform/ECS config exists in-repo (UNVERIFIED).
