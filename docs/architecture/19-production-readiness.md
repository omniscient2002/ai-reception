# 19 — Production Readiness Matrix (PRC-1)

Status as of 2026-08-30. Every row is labelled with the evidence that backs it; nothing is marked
PASS without executed proof. `PARTIAL` means the foundation/read path is real but the full
production lifecycle is not.

## Architecture summary

- **Auth** — Next.js BFF holds an HttpOnly/SameSite (Secure-in-prod) session cookie
  (`/api/auth/{login,logout,session}`); `middleware.ts` protects private routes in live mode; the
  BFF proxy `/api/bff/[...path]` attaches `X-Admin-Key`/`Authorization` so credentials never reach
  client JS. Backend (`authenticate_request`) resolves tenant server-side via API key or JWKS-verified
  JWT + memberships.
- **Tenant model** — server-derived only; `X-Tenant-Id` is a membership selector, never trusted
  alone. Postgres RLS (app_user role) enforces isolation at the data layer.
- **RBAC** — capability strings in `domain/rbac.py` (backend `require()`) mirrored by `lib/auth/permissions.ts`
  (`can()`). Frontend checks are UX-only.
- **REST / read models** — purpose-built `/v1/admin/{overview,calls,customers,appointments,
  analytics/summary,live,conversations}` returning UI-shaped aggregates, all RLS-scoped, Zod-validated
  on the frontend.
- **State** — TanStack Query provider (retry keyed off `ApiError.retryable`); UI state stays local.
- **Realtime** — 3s polling on `/live` (honest, not event-driven). SSE/WS not yet implemented.

## Implemented (VERIFIED)

- Frontend: 17 screens (all nav routes) + onboarding; design system; command palette; drawers; audio
  player; login page.
- Backend admin surface: overview, calls (enriched), call detail, customers (enriched),
  appointments (enriched) + cancel, live, analytics/summary, conversations (list + detail),
  usage/summary, tool-executions, dsr.
- Foundation: env config, HTTP client (request-id/timeout/abort), `ApiError` + RFC-7807 mapping,
  Zod runtime schemas, permission model, TanStack Query, BFF, middleware, demo-data hygiene script.
- Live-mode gating: mock-only screens render an explicit "not backed by the API yet" state in
  `NEXT_PUBLIC_API_MODE=live` (no silent mock fallback).

## Readiness matrix

| Capability | Status | Evidence / gap |
|---|---|---|
| Authentication | PASS (partial) | Cookie session + route protection verified via curl + live-mode middleware 307. Gap: no OIDC login/refresh/signup (backend has no `/login`; IdP delegated). |
| Session security | PASS | HttpOnly/SameSite/Secure cookie; no tokens in localStorage. |
| RBAC | PASS (partial) | `can()` + backend `require()`; gap: no `/me` endpoint, so JWT role defaults to `viewer` (unknown to client). |
| Tenant isolation | PASS | RLS + cross-tenant tests (overview, calls, customers, analytics, live, inbox) all green; 51 api tests. |
| API contracts | PARTIAL | Zod schemas for every real endpoint; gap: no OpenAPI→TS generation / contract CI. |
| Backend integration | PARTIAL | Overview/Calls/Customers/Appointments/Live/Analytics/Inbox real; Receptionist/Knowledge/Automations/Integrations/Phone numbers/Team/Billing/Settings not backed. |
| Realtime | PASS (partial) | SSE server-push for live snapshots (auth + tenant-scoped + reconnect + zod-validated events). Gap: no event-delta/pub-sub; transcript deltas pending. |
| Receptionist config | PARTIAL | Real read model (`/receptionist`). Gap: no write/versioning/publish/rollback; test runner still mocked. |
| Knowledge | FAIL | No knowledge table/endpoints/ingest/gaps. |
| Inbox | PASS (partial) | Real conversations list+detail (read); no mark-read/assign/notes/mutations. |
| Automations | FAIL | No automation model/endpoints; builder is UI-only. |
| Integrations | PARTIAL | Real read (CalendarConnection); no OAuth connect/disconnect flow. |
| Phone numbers | PARTIAL | Real read (PhoneNumber); no assign/release mutations. |
| Team | PARTIAL | Real read (User+Membership); no invite/role-change endpoints. |
| Billing | PARTIAL | Real read (Subscription/Invoice/UsageRecord + usage/summary); no plan limits/entitlements UI. |
| Audit log | FAIL | `SecurityEvent` table exists; no read endpoint/UI. |
| Security headers / CSP / CORS | FAIL | Not configured at the deployment boundary (no reverse-proxy config in-repo). |
| XSS | PASS | All user content rendered as text; no `dangerouslySetInnerHTML`. |
| CSRF | PARTIAL | SameSite=Lax cookie; no CSRF-token scheme for cookie mutations (BFF mutations would need it). |
| File security | FAIL | No knowledge upload backend. |
| Performance | PARTIAL | Lists small (no virtualization); no large-data benchmarks run. |
| Accessibility | PARTIAL | Radix semantics + focus states present; no browser keyboard testing. |
| Mobile | FAIL | No bottom-nav/collapsed-sidebar responsive pass. |
| Playwright / browser E2E | FAIL | Not established; verification has been SSR/curl + unit/api tests only. |
| Visual regression | FAIL | Not established. |
| Contract tests | PARTIAL | Zod + api tests; no CI contract gate. |
| Observability | PARTIAL | Request IDs + structlog backend; no frontend error/route instrumentation. |
| CI/CD | FAIL | No CI pipeline wiring for frontend+backend+E2E. |
| Staging / production deployment | FAIL | No staging env; production config not validated. |

## Remaining (by impact)

1. **Realtime SSE/WS** — replace polling; needs an authenticated, tenant-scoped event channel and
   an AgentStream→publish path.
2. **Receptionist/Knowledge/Automations backends + versioning/audit** — the largest remaining
   product surface (new tables + migrations + publish/rollback + audit).
3. **Workspace backends** (Integrations/Phone numbers/Team/Billing/Settings) — models mostly exist;
   add read/write endpoints + authz.
4. **Security boundary** — CSP/HSTS/CORS/CSRF at the reverse proxy; signed recordings.
5. **Browser testing** — Playwright (auth, tenant isolation, workflows, realtime, failure) + visual
   regression + mobile pass.
6. **Ops** — CI gate, staging, fail-fast env validation, secret scan, `README`/runbooks.
