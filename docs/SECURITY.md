# SECURITY.md — Threat Model & Controls

Design source: `docs/architecture/09-security.md` + trust boundaries in
`docs/architecture/01-executive-architecture.md` §4. This file records the implemented state
(VERIFIED where noted) and the designed-but-not-built controls.

## 1. Trust boundaries

| Boundary | Crossing threat | Implemented control (VERIFIED unless noted) |
|---|---|---|
| Internet → edge | bots, credential stuffing | TLS via ngrok (dev), request-size cap (1 MB in `api/main.py` middleware) |
| Provider → edge | forged/replayed webhooks | Vapi: HMAC `Authorization: Bearer <VAPI_WEBHOOK_SECRET>` compare; Razorpay: HMAC-SHA256; raw-body dedupe via `webhook_inbox` |
| Edge → app | tenant spoofing, escalation | tenant resolution server-derived (destination number → `phone_numbers`; admin → API key / JWT claims) |
| App → data | SQLi, cross-tenant reads, secret theft | SQLAlchemy parameterized queries; PostgreSQL RLS via `app.tenant_id` GUC (UoW); separate `app_user` RLS role; `owner` role only for trusted paths |
| App → LLM lane | prompt injection via caller audio | caller text untrusted; tool allowlist; server-side validation; confirmation guard |

## 2. Secrets & config

- All secrets come from `.env` via pydantic-settings (`config.py`); `.env` is gitignored
  (VERIFIED: `.gitignore` line 2). `.env.example` is the committed template.
- Structlog redaction processor (`logging.py`) masks keys matching
  `(secret|token|password|authorization|api_key)` and E.164 phone numbers.
- **INCIDENT/TODO**: `conversation/policy.py:17` still uses a raw `print()` of sanitized prompt
  content — should be structlog (INC-7). Not a secret leak, but violates logging discipline.

## 3. Authentication & authorization

- **Admin API**: `X-Admin-Key` API key (hashed at rest via `api_key_service.create_api_key`), plus
  optional OIDC JWT (JWKS) when `JWT_ISSUER/AUDIENCE/JWKS_URI` are all set (`api/auth.py`,
  `adapters/identity/jwt_jwks.py`).
- **Webhooks**: Vapi Bearer token; Razorpay HMAC.
- **Tenant isolation**: four-layer model per design (API key/JWT identity → RBAC →
  application `WHERE tenant_id` → PostgreSQL RLS backstop). RLS is exercised by tests
  (`tests/security/test_rls_isolation.py`) via an `app_user`-role engine.

## 4. Network exposure (dev)

- API on `:8000` (Docker), exposed publicly only via `ngrok http 8000`. Postgres `:5433`,
  Redis `:6379` published on the host for local dev (see `OPERATIONS.md`). **Not production-safe**
  (see risks below).

## 5. Risks & mitigations

| Risk | Status | Mitigation |
|---|---|---|
| `.env` committed | mitigated | gitignored + `.env.example` template; pre-push secret scan (TODO: automate in CI) |
| ngrok/dev ports exposed | accepted (dev) | production: ALB+WAF, private subnets, no public PG/Redis |
| Free-tier LLM key in `.env` | accepted (dev) | Secrets Manager in prod; key rotation |
| Prompt injection via caller | mitigated | guard + tool validation + `must_not_claim_confirmed` tagging |
| Cross-tenant read | mitigated | RLS + tests; `import-linter` not yet enforced (TODO) |

## 6. UNVERIFIED (designed, not yet demonstrated)

- WAF, TLS 1.2+ policy, security headers, CORS allowlist, egress allowlist, source-IP allowlist.
- Secrets/image/dependency scanning in CI (design lists them; CI file only runs ruff+mypy+pytest).
- Break-glass access audit, redaction canary test, pentest.
