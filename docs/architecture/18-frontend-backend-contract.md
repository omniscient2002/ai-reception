# 18 — Frontend ↔ Backend Contract

Status: **VERIFIED against the running API** (`http://localhost:8000/openapi.json`, seeded demo
tenant, admin key `rcpt_dev-admin-key-change-me-000`). Labels follow the repo convention
(VERIFIED / INFERRED / UNVERIFIED / TODO).

Purpose: the single source of truth for how the `web/` frontend maps to the FastAPI backend, and
what is missing before the frontend is production-real.

## 1. Auth plane (VERIFIED — `src/receptionist/api/auth.py`)

Two credential planes, both resolved server-side; tenant identity is **never** derived from input:

| Plane | Header | Tenant source | Role |
|---|---|---|---|
| Machine / admin API key | `X-Admin-Key` | the key's row | `admin` (hardcoded `API_KEY_ROLE`) |
| Dashboard user JWT | `Authorization: Bearer <jwt>` | JWT `sub` → `User` → `Membership`(s) | `Membership.role` |

- JWT is verified via JWKS against a managed OIDC IdP (`jwt_issuer` / `jwt_audience` /
  `jwt_jwks_uri`). All three unset ⇒ JWT plane **disabled**, API keys only (VERIFIED —
  `config.py`, `jwt_jwks.py`).
- Multi-tenancy: `X-Tenant-Id` is only a **selector** across verified memberships; a single
  membership picks that tenant automatically (VERIFIED — `authenticate_request`).
- There is **no login endpoint** and no `/me` (session/permissions) endpoint in the backend today
  (VERIFIED — OpenAPI paths). Auth is delegated to the external IdP; the frontend must not invent a
  password flow.

## 2. Roles → permissions (VERIFIED — `domain/rbac.py`)

Roles: `owner`, `admin`, `staff`, `viewer`. Permissions (capability strings):

```
billing:write  integration:write  member:manage  member:remove_owner  policy:publish
appointment:read  appointment:write  customer:read  customer:write
call:read  calendar:read  usage:read  tool:read  dsr:write
```

- `owner` = all · `admin` = all − {billing:write, member:remove_owner} · `staff` = appointment/customer/call/calendar subset · `viewer` = read-only.
- Frontend RBAC is UX-only; the backend enforces via `require()` (VERIFIED — `admin.py`).

## 3. Existing endpoints → frontend screens

| Endpoint | Method | Returns (VERIFIED shape) | Screen |
|---|---|---|---|
| `/v1/admin/calls` | GET | `{items:[{id, provider_call_id, status, transcript}]}` | Calls (status is `ENDED`, uppercase; transcript is one string) |
| `/v1/admin/calls/{id}` | GET | `{id, status, transcript, outcome}` | Call detail |
| `/v1/admin/customers?phone=` | GET | `{items:[{id, name, phone_e164}]}` | Customers |
| `/v1/admin/appointments` | GET | `{items:[{id, status, start_at, end_at, confirmation_code}]}` | Appointments |
| `/v1/admin/appointments/{id}/cancel` | POST | `{id, status}` | Cancel appointment |
| `/v1/admin/usage/summary` | GET | `{minutes, messages}` | Billing (partial) |
| `/v1/admin/tool-executions` | GET | `{items:[{id, tool_name, status, result}]}` | Call actions (partial) |
| `/v1/admin/dsr` | GET/POST | `{items:[…]}` / `{id, status}` | DSR flow |

Auth for all of the above: `X-Admin-Key` or Bearer JWT. Rate-limited (`admin_rate_limit_per_minute`).
Errors are RFC-7807 problem+json: `{type, title, status, code, request_id, trace_id?}` (VERIFIED —
`main.py`).

## 4. What the UI needs that the backend does NOT yet provide (TODO / UNVERIFIED)

Read models and capabilities the current UI shows via mock that have **no backend** today:

| UI surface | Missing backend |
|---|---|
| Overview KPIs, activity, accomplishments, needs-attention | `GET /v1/admin/overview` read model |
| Analytics (business + AI quality) | `GET /v1/admin/analytics/summary` |
| Live calls + transcript stream | `GET /v1/admin/live` + SSE/WS |
| Call summary/sentiment/lead/timeline/actions (rich detail) | enrich `/v1/admin/calls/{id}` |
| Receptionist config (voice/languages/skills/hours/transfer) | config read/write + versioning |
| Knowledge sources + unanswered questions | knowledge CRUD + sync status |
| Inbox conversations | conversation list/detail endpoints |
| Automations | automation CRUD |
| Integrations / phone numbers / team / billing (rich) | respective CRUD |
| Organization switching | memberships list endpoint |

## 5. Frontend integration strategy (this phase)

- `NEXT_PUBLIC_API_MODE`: `"mock"` (dev/demo fixtures — explicit, never a silent fallback) vs
  `"live"` (real HTTP to the backend via a Next.js BFF proxy at `/api/bff/...`).
- The BFF attaches `X-Admin-Key` / `Authorization` from an **HttpOnly** session cookie so the
  credential never reaches client JS; it also propagates `X-Request-ID`.
- Runtime validation with **Zod** for every backend response before it enters product state.
- Server state via **TanStack Query**; UI state stays in components.
- Env: `NEXT_PUBLIC_APP_URL`, `NEXT_PUBLIC_ENV`, `NEXT_PUBLIC_API_MODE` (public);
  `API_INTERNAL_URL`, `SESSION_SECRET` (server-only).

## 6. Migration order (feature-by-feature)

`mock → API contract → backend impl → frontend integration → E2E → remove mock path`.
Per §107, Calls/Customers/Appointments/Usage/Tool-executions integrate first; advanced features
(Overview/Analytics/Live/Receptionist/Knowledge/Inbox/Automations/Integrations) need §4 backend
work first and stay explicitly mock-backed until then.
