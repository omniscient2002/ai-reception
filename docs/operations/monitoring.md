# Monitoring

Logging/metrics conventions: `docs/OPERATIONS.md` + `src/receptionist/_logging.py`
(`telemetry.py`: structlog, redaction, OTel).

## What must be observable per call (`observability` skill)
- Call/session/request/provider ids, timestamps, stage transitions, errors, model, tool calls,
  latency, token usage where available.

## Answerable-in-production checklist
- Did the call arrive? Did media connect? Did STT work? Did the LLM run? Did TTS run? Was audio
  returned? Where was latency? Why did the call terminate?

## Known gaps
- Global 500 handler and tool `except Exception` log nothing (P2).

## Alerting
- Grafana Cloud (OTel) per architecture docs; alert on turn failures, provider errors, outbox
  backlog.