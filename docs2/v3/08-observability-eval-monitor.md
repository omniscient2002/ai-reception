# 08 — Observability, Synthetic Monitoring, Evaluation

## §30. Observability

**Tracing** threads one `trace_id` through:
`customer → interaction → situation → model → capability → action → database → event → workflow →
integration`.

**Track:** latency (turn, STT, first-token, TTS, tool), model/STT/TTS provider, cost per interaction,
outcome, errors, escalations, conversion, hallucination rate, workflow failures.

**Non-negotiables:** every external call has timeout + retry + circuit breaker + degraded signal; every
turn logs structured events (`agentstream_*`, `llm_*`, `turn_failed`); every action writes an
`ActionExecution`.

## §31. Continuous synthetic monitoring (P0)

The production system **continuously tests itself** with synthetic calls/conversations.

**Scenarios:** booking, cancellation, FAQ, human transfer, unsupported question, Hindi, ambiguity,
tool failure, provider failure.

**Detection:** latency regression, tool failure, hallucination, policy regression, provider failure.

**Response lifecycle (kill-switch integration, §7.1):**

```text
DETECT regression ─▶ DISABLE (capability/model, scoped) ─▶ ALERT ─▶ FALLBACK (safe path) ─▶ RE-EVALUATE ─▶ RE-ENABLE (via DEGRADED, canary-only)
```

A critical regression (zero-fabrication breach, unsafe action, tool-failure storm) flips the affected
capability/model to `DISABLED`/`DEGRADED`, alerts on-call, and routes traffic to a safe fallback path.
Re-enable is **never** direct: it must pass `DEGRADED` on a canary tenant for N green windows first.

**Isolation (hard rule):** synthetic tests run against a **canary tenant + a shadow copy of the real
config**, exercising the *real* Decision/Execution engines but **never touching real customer state**.
Synthetic `ActionExecution`s are flagged `synthetic=true` and excluded from analytics/billing.

## §32. Evaluation system (provider/model-independent)

**Measure:** intent, entity extraction, capability selection, arguments, state transition,
hallucination, policy violations, escalation, naturalness, language quality, latency, cost.

**Signals:**
1. **Offline datasets** per template (golden + edge cases).
2. **Synthetic conversations** from template schema + adversarial injection cases.
3. **Real anonymized failures** — every `ActionExecution` with `outcome != expected`, every `guard_reply`
   firing, every escalation — converted into a regression test. **Every production failure is a test.**
4. **Model comparison** A/B through the same harness.
5. **Canary deployment** (N% of a tenant to a new model/prompt, KPI compare, auto-rollback).

**Quality gates:**

| Metric | Ship | Auto-promote |
|---|---|---|
| Intent accuracy | ≥ 95% | ≥ 98% |
| Tool-argument correctness | ≥ 97% | ≥ 99% |
| Fabricated confirmations | **0 (hard)** | 0 |
| Escalation correctness | ≥ 95% | ≥ 97% |
| p95 turn latency | ≤ 1.5 s | ≤ 1.0 s |

The **zero fabricated confirmations** gate is permanent and non-negotiable — the single most
brand-damaging failure mode.
