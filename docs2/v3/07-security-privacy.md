# 07 — Security & Privacy

## §28. Security — defense by location

| Threat | Defense | Lives in |
|---|---|---|
| Prompt injection (customer/business text) | untrusted input is data; tool manifest is the authorization surface; output validation | runtime + capability gate |
| Malicious business content | knowledge is content, never executed; compiled & isolated system prompt | prompt compiler |
| Poisoned memory | memory never executed; typed/verified only; never tool args | memory layer |
| Cross-tenant access | RLS + tenant_id-leading indexes + 4-layer isolation (app, DB, object prefix, cache keys) | DB + infra |
| Tool abuse | per-call permission-scoped manifest; rate limits; risk tiers | capability gate |
| Privilege escalation | JWT claims server-derived; RBAC; no tenant from input | auth + app |
| Webhook replay / forgery | HMAC/SHA256 raw-body verify + timestamp + dedupe | webhook ingress |
| SSRF | connector host/method allowlist + egress proxy | connector runtime |
| Malicious connectors | schema-validated, host-allowlisted, proxied, audited | connector runtime |
| Data exfiltration | read capabilities scoped; no arbitrary-URL tool; output redaction | registry + connectors |
| Compromised integrations | per-integration scoped OAuth/keys, least privilege, revocation, audit | integration layer |
| Hallucinated actions | LLM proposes, runtime validates; risk tiers; confirmation gate | runtime + policy |

**Through-line:** the *authorization surface* (the compiled tool manifest) is the primary boundary,
built per-call from server-derived identity + permissions — never from anything the caller said.

## §28.1 Safe Mode (platform-wide safety/degraded state)

A single, operator-visible platform state that can be triggered manually or automatically (synthetic
monitor regression, provider outage, security incident):

```text
SAFE MODE
  read operations:      ALLOWED
  low-risk actions:     ALLOWED
  high-risk actions:    DISABLED
  financial operations: DISABLED
  destructive actions:  DISABLED
  human escalation:     ENABLED (forced for anything above low-risk)
```

**Triggers:** manual kill-switch (dashboard), synthetic-monitor critical regression, payment/telephony
outage, detected data-exfiltration attempt. **Recovery:** staged — audit what ran → restore providers →
re-enable by risk tier (low → high) with canary verification, never all-at-once. Safe Mode is a *capability
scope override* implemented in the same mechanism as per-capability kill switches (§7.1), not a separate
code path.

**Precedence (explicit, evaluated in order — first wins):**

```text
1. Safe Mode            (platform-wide, overrides ALL capability states below it)
2. global kill switch   (GLOBAL scope)
3. tenant kill switch   (TENANT scope)
4. AIEmployee kill switch (AGENT scope; may only reduce, never elevate)
```

A capability is usable only if it is `ENABLED` (or `DEGRADED`, within its degraded constraints) at every
scope above, and Safe Mode does not forbid its risk tier. A lower scope can never re-enable what a higher
scope disabled.

## §29. Privacy

- **Consent** first-class (per Person, per channel, per purpose), captured explicitly for recordings and
  outbound contact; India-first (DPDP-aligned) defaults, adaptable internationally.
- **Recording disclosure** at call start (configurable per tenant/jurisdiction).
- **Recordings/transcripts** encrypted at rest (S3 SSE-KMS), metadata in DB; **redaction** at ingest and
  read (PII/E.164 scrubbed in logs and transcripts by default).
- **Retention** tenant-configurable with default + hard ceiling; **deletion** is a real operation
  (DB + S3 + embeddings + caches), not a flag flip.
- **Export/erasure:** a `subject-request` capability producing a portability bundle or full deletion.
- **Data residency** per tenant (region pin); no cross-region movement without policy; **subprocessors**
  surfaced per tenant.
- **Channel opt-out / "never contact me"** is a first-class, tenant-honored flag across all outbound.
- **No compliance claim here** — the architecture *supports* DPDP/GDPR (purpose limitation, consent,
  erasure, minimization, residency); compliance is a legal+ops program, not a schema.
