# Security — Threat Model

Authoritative detail: `docs/SECURITY.md` (threat model, trust boundaries, secrets, auth, risks).
This file records the live-lane threat model and current status.

## Trust boundaries
- Internet → edge (TLS via ngrok dev; 1 MB cap).
- Provider → edge (Vapi Bearer + hmac; Razorpay HMAC-SHA256).
- Edge → app (server-derived tenant via Exotel `to` or JWT/API key).
- App → DB (RLS; app_user role). App → providers (allowlisted tools).

## Top threats & status
| Threat | Control | Status |
|---|---|---|
| Fabricated confirmation (esp. non-English) | server guard `conversation/agent.py` | **P0 gap**: English-only regex |
| Cross-tenant misroute | server-side tenant resolution | **P1 gap**: any-tenant fallback + no WS auth |
| Forged tool results on `/v1/agent/turn` | guard trusts status | **P1 gap**: dormant Vapi path |
| Caller prompt/tool injection | allowlist tools, policy rules | Partial |
| Orphaned/ref-integrity corruption | RLS + unique indexes only | **P1 gap**: no foreign keys |

See `docs/CODEBASE_ANALYSIS.md` §7 (Security issues) for the full classified list.