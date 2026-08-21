# GLOSSARY.md

| Term | Meaning |
|---|---|
| **Port** | A provider-agnostic interface (Protocol) in `src/receptionist/ports/`. |
| **Adapter** | A concrete provider implementation behind a port (`src/receptionist/adapters/`). |
| **Canonical type** | Provider-neutral DTO defined in `ports/canonical.py`; the only type allowed across a port. |
| **Domain core** | `src/receptionist/domain/` — business rules; imports nothing internal. |
| **Unit of Work (UoW)** | `application/uow.py` — async transaction scope; sets the `app.tenant_id` RLS GUC per tx. |
| **RLS** | PostgreSQL Row-Level Security; the tenant-isolation backstop (migration 0002). |
| **Outbox** | `outbox_events` table + dispatcher: business mutation and its event commit in one tx; a worker dispatches side effects. |
| **arq** | Async Redis job queue used by the worker (`workers/main.py`). |
| **Tool router** | `conversation/tools/router.py` — validates + executes LLM tool requests with authz/idempotency/audit. |
| **Tool call / tool result** | LLM requests a tool (name+args); the router returns a `ToolResult{status,data,error_code,caller_message_hint,alternatives}`. |
| **run_turn** | `conversation/agent.py` — agentic loop: LLM → execute tools → feed results back → LLM. |
| **Confirmation guard** | `guard_reply`/`guard_tool_result` — server replaces any "confirmed" claim unless `book_appointment` returned `success`. |
| **AgentStream** | Exotel's bidirectional WebSocket realtime-audio protocol (PCM16 base64 JSON frames). |
| **VAD** | Voice-activity detection — here, amplitude-based trailing-silence detection. |
| **Slot hold** | A short-TTL Redis key (`hold:<tenant>:<doctor>:<start>`) reserving a slot during a call; DB exclusion constraint is the real guarantee. |
| **SlotOffer / SlotSearchResult** | `application/dto.py` — offered slots (service/doctor ids, `start_utc`, `hold_token`, `expires_at`) and the search result (`offers`, `next_available`, `caller_existing_appointments`). |
| **E.164** | Canonical phone-number format (`+91…`). |
| **Idempotency key** | Stable key (hash of call+tool+args, or `dedupe_key`) making retries safe via unique indexes. |
| **Exclusion constraint** | `appointments` `no_double_booking` — `tstzrange &&` overlap prohibition on `(tenant_id, doctor_id, slot)`; the anti-double-booking guarantee. |
| **Composition root** | `composition.py` — the only place adapters are wired to services. |
| **Tenant resolution** | Server-side mapping of a call/number/credential to `tenant_id` (never from caller/LLM input). |
| **Outbox dispatcher** | `infrastructure/outbox/dispatcher.py` — polls PENDING outbox rows and enqueues arq jobs. |
| **Webhook inbox** | `webhook_inbox` table — raw verified webhook bodies for dedupe/replay. |
| **GUC** | PostgreSQL session configuration variable (`app.tenant_id`) used to scope RLS. |
