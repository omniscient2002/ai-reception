# 7. Security, privacy, observability, evaluation

## §19. Security + AI security — defense by location

| Threat | Defense | Lives in |
|---|---|---|
| Prompt injection (customer/business text) | untrusted input treated as data; tool manifest is authorization surface; output validation | conversation/policy layer + capability gate |
| Malicious business knowledge | knowledge is content, not instructions; system prompt compiled & isolated; never executed | prompt compiler |
| Malicious customer input | schema-validated tool args; state-machine transitions; memory never supplies args | capability gate + domain |
| Data exfiltration | read capabilities are scoped; no arbitrary-URL tool; output redaction | capability registry + connectors |
| Cross-tenant access | RLS + tenant_id-leading indexes + four-layer isolation (app, DB, object-store prefix, cache keys) | DB + infra |
| Tool abuse | per-call permission-scoped manifest; rate limits; risk tiers | capability gate |
| Replay attacks | webhook signature + timestamp + dedupe | webhook ingress |
| Webhook forgery | HMAC/SHA256 raw-body verification | webhook ingress |
| SSRF | connector host/method allowlist + egress proxy | connector runtime |
| Privilege escalation | JWT claims server-derived; RBAC; no tenant from input | auth + app |
| Hallucinated actions | LLM proposes, capability validates; risk tiers; confirmation gate | capability gate + policy |
| Poisoned memory | memory not executed; typed/verified only; never tool args | memory layer |
| Compromised integration | per-integration scoped OAuth/keys, least privilege, revocation, audit | integration layer |

**The through-line:** the *authorization surface* (what the model can see/call) is the primary
security boundary, built per-call from server-derived identity + permissions — never from anything
the caller said.

## §20. Privacy

- **Consent** is first-class (per Person, per channel, per purpose), captured explicitly for
  recordings and outbound contact; India-first means DPDP-aligned defaults, but the model supports
  regional variants (GDPR-style erasure/export as capabilities).
- **Recordings/transcripts:** encrypted at rest (S3 SSE-KMS), metadata in DB; **redaction** at ingest
  and on read (PII/E.164 scrubbed in logs and transcripts by default).
- **Retention** is **tenant-configurable** with a default + hard ceiling; deletion is a real operation
  (DB + S3 + embeddings + caches), not a flag flip.
- **Export/erasure:** a `subject-request` capability producing a portability bundle or full deletion
  across all stores.
- **Subprocessors** surfaced per tenant; data residency per tenant (region pin); no cross-region
  movement without policy.

**No compliance claim here** — the *architecture* supports it (purpose limitation, consent, erasure,
minimization, residency), but compliance is a legal+ops program, not a schema.

## §21. Observability

**Metrics** (the actual KPI list): answer rate, call success, p95 turn latency, STT latency,
first-token latency, TTS first-byte latency, tool latency, hallucination rate, tool correctness,
escalation accuracy, booking success, conversion, CSAT, cost per interaction, gross margin per
interaction, provider failure rate, workflow failure rate, barge-in rate.

**Tracing:** a single `trace_id` threaded through
`customer → call → conversation → model → tool → DB → event → worker → external provider`, with spans
at every capability execution, model call, and workflow step. OTel with OTLP export (vendor-neutral).

**Non-negotiables:** every external call has timeout + retry + circuit breaker + a `degraded` signal;
every turn has structured logs (`agentstream_*`, `llm_*`, `turn_failed`); every action has an audit row.

## §22. AI evaluation

**Measure:** intent accuracy, entity extraction, tool selection, tool arguments, policy compliance,
hallucination rate, escalation correctness, language quality, naturalness, latency, cost.

**Signals:**

1. **Offline datasets** per template (golden conversations + edge cases).
2. **Synthetic conversations** generated from template schema + adversarial injection cases.
3. **Real anonymized failures** (every `ActionExecution` with `outcome != expected`, every turn where
   `guard_reply` fired, every escalation) replayed as regression cases.
4. **Model comparison** A/B through the same harness.
5. **Canary deployment** (route N% of a tenant to a new model/prompt, compare KPIs, auto-rollback on
   regression).

**Quality gates (realistic, gated on data):**

| Metric | Gate to ship | Gate to auto-promote |
|---|---|---|
| Intent accuracy | ≥ 95% | ≥ 98% |
| Tool-argument correctness | ≥ 97% | ≥ 99% |
| Fabricated confirmations | **0** (hard gate) | 0 |
| Escalation correctness | ≥ 95% | ≥ 97% |
| p95 turn latency | ≤ 1.5 s | ≤ 1.0 s |

The **zero fabricated confirmations** gate is non-negotiable and permanent — the single most
brand-damaging failure mode.
