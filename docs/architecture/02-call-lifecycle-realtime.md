# 5. Complete Phone Call Lifecycle · 6. Realtime Voice Architecture

---

## 5. Complete Phone Call Lifecycle

Scenario: customer dials the clinic's number and says *"Hello, mujhe kal dentist ka
appointment chahiye."*

### 5.1 End-to-end sequence

```mermaid
sequenceDiagram
    autonumber
    participant CU as Customer
    participant TEL as Telephony (Exotel)
    participant VP as Voice Provider (Vapi)
    participant ALB as ALB (edge)
    participant WH as Webhook Intake
    participant CE as Conversation Engine
    participant TR as Tool Router
    participant APP as Application Layer
    participant PG as PostgreSQL
    participant OB as Outbox→Workers
    participant WA as WhatsApp
    participant GC as Google Calendar

    CU->>TEL: Dials clinic number (PSTN)
    TEL->>VP: SIP/RTP handoff (number → assistant route)
    VP->>ALB: POST /webhooks/voice/vapi (call.started, signed)
    ALB->>WH: TLS + size/rate checks pass
    WH->>WH: Verify HMAC signature + timestamp + dedupe
    WH->>APP: Resolve tenant via phone_number mapping
    APP->>PG: INSERT calls row (status=RINGING) + audit
    WH-->>VP: 200 OK (<300 ms)
    VP->>CU: AI greeting (TTS stream)
    CU->>VP: "mujhe kal dentist ka appointment chahiye"
    VP->>VP: STT streaming (Deepgram) → transcript
    VP->>ALB: tool.call webhook (book_appointment req) 
    Note over VP,WH: OR assistant-message events depending on mode
    WH->>CE: Load conversation state (PG/Redis)
    CE->>CE: Policy check: is tool allowed in this state?
    CE->>TR: book_appointment(args, context)
    TR->>TR: authn(webhook ctx) → authz(tool) → validate(schema)
    TR->>APP: BookingService.book(cmd, idempotency_key)
    APP->>PG: BEGIN; slot-hold check; INSERT appointment;<br/>exclusion constraint enforced; outbox row; COMMIT
    PG-->>APP: appointment_id (authoritative)
    APP-->>TR: ToolResult(success, slot, confirmation_code)
    TR-->>VP: 200 JSON result (<1.5 s total)
    VP->>VP: LLM verbalizes result → TTS
    VP->>CU: "Aapka appointment kal subah 10 baje confirm ho gaya"
    VP->>ALB: call.ended webhook (duration, transcript ref)
    WH->>PG: UPDATE calls (status=ENDED, metrics) + audit
    PG-->>OB: dispatcher picks AppointmentBooked + CallEnded events
    OB->>WA: WhatsApp confirmation (idempotent send)
    OB->>GC: Calendar sync (create event, store mapping)
```

### 5.2 The three paths, explicitly

| Path | Runs in | Latency budget | What it does | What it must NEVER do |
|---|---|---|---|---|
| **Realtime** | webhook intake → tool router → application → DB | webhook ACK < 300 ms (non-tool events); tool call < 1,500 ms p95 | Verify, normalize, resolve tenant, persist call/tool state, execute domain ops, return tool result | Call WhatsApp/Calendar/analytics inline; wait on any external provider; LLM calls from our backend in tool path |
| **Synchronous** | dashboard REST API | < 500 ms p95 | Tenant CRUD, reads, manual ops | Long polling of providers; unbounded queries (paginate everything) |
| **Asynchronous** | outbox dispatcher → arq → workers | seconds–minutes, retry-tolerant | Confirmations, calendar sync, billing metering, analytics rollups, reconciliation, retries | Hold DB transactions open across provider calls; mutate state outside the application layer |

### 5.3 Step-by-step with failure semantics

| # | Step | Network boundary crossed | State written (owner) | Failure → behavior |
|---|---|---|---|---|
| 1 | Customer dials | PSTN → Exotel | — | Telco outage → caller hears network message; nothing we control. Monitor via provider status webhook |
| 2 | Telephony receives | Exotel edge | Exotel call leg (theirs) | Exotel down → **provider failover**: number re-pointed to backup trunk (Plivo) via runbook; callers may hear busy |
| 3 | Route to voice infra | Exotel → Vapi SIP | Vapi call (theirs) | Vapi unreachable → Exotel fallback route plays recorded apology + captures voicemail → worker creates callback task |
| 4 | Identify tenant | — | — | Number→assistant mapping is **our DB table** `phone_numbers`, not Vapi config; Vapi only carries an opaque `assistant_id` we issued |
| 5 | call.started webhook | Vapi → ALB | — | Signature invalid → 401 + `security_events` row + alert; duplicate delivery → dedupe on `provider_call_id` (unique index) → 200 no-op |
| 6 | Call record created | — | `calls` row, status `RINGING` (**we own**) | DB unavailable → return 503; Vapi retries per its policy; if it gives up, call continues blind → `call.ended` arrives later and we reconcile (create-then-close upsert) |
| 7 | Greeting | Vapi→TTS→caller | conversation state `GREETING` (ours) | TTS failure → Vapi fallback TTS config (second provider) or SSML fallback text via telephony-native TTS |
| 8–9 | Speech → STT | caller → Vapi → Deepgram | transcript chunks (transient) | STT garbage/empty → engine enters `CLARIFYING`; 2 consecutive low-confidence turns → offer language switch or human handoff |
| 10 | Engine processes turn | Vapi ↔ our webhook lane | `conversation_state` updated (ours) | Our API slow >1.5 s → Vapi per-tool timeout fires → its retry hits our **idempotency layer** → same result, no duplicate execution |
| 11 | Intent/tool decision | inside Vapi (Gemini) | — | Malformed tool JSON → schema validation fails → return structured `ToolError(validation)` → LLM re-asks caller; never crash the call |
| 12 | Informational answer | Vapi | FAQ content from **our DB** injected via policy payload | FAQ lookup misses → safe fallback: "Let me note that and have the clinic confirm" → `HANDOFF`/`callback_requested` |
| 13 | Tool requested | Vapi → ALB | `tool_executions` row `RECEIVED` | Unknown tool name → reject `unknown_tool`; tool not allowed in current state → reject `forbidden_in_state` (policy violation logged) |
| 14–16 | Authn + tenant resolve | ALB → app | — | Signature fail → 401; number→tenant mapping missing → reject + page on-call (config drift) |
| 17–19 | Authz + schema + business rules | app → domain | — | Rule violation (outside hours, unknown service) → `ToolResult(rejected, reason, alternatives)` — LLM verbalizes alternatives; **never** a silent failure |
| 20–21 | Domain op in tx | app → PG | `appointments` + `appointment_events` + `outbox_events` (one tx) | Slot raced → exclusion constraint violation → catch → recompute alternatives → return `conflict` result with 2–3 fresh slots |
| 22 | Authoritative result | — | status `CONFIRMED` | Only now may the agent say "confirmed". The confirmation phrase is gated on `success=true` in the tool result — see §9 anti-hallucination |
| 23–25 | Verbalize + TTS + caller hears | Vapi lane | — | TTS timeout → Vapi fallback voice; caller interrupts (barge-in) → Vapi cancels playback; our state unaffected |
| 26 | Loop turns | — | state machine transitions | Max 25 turns safety cap → graceful close + callback offer |
| 27 | Human handoff | Vapi → Exotel transfer | `calls.status=TRANSFERRING`, handoff context blob | No human answers in 30 s → return to AI, apologize, capture callback request (creates `callback_tasks` row) |
| 28 | call.ended persisted | Vapi → ALB → PG | final transcript ref, metrics, outcome | Webhook delayed/lost → **reconciliation worker** polls Vapi API hourly for calls we show `ACTIVE` >2 h and closes them (out-of-order safe: `ENDED` is terminal, guarded by state check) |
| 29 | Async side effects | workers | outbox consumers | WhatsApp down → retry 5× exp backoff → DLQ → booking stays `CONFIRMED`; dashboard flags "confirmation pending" |
| 30 | Side-effect isolation | — | — | Calendar sync conflict → `calendar_syncs.status=CONFLICT` → reconciliation job + dashboard banner; **booking unaffected** |

### 5.4 Retry behavior matrix (realtime lane)

| Failure | Retry? | Who retries | Backoff | Cap | Final state |
|---|---|---|---|---|---|
| Webhook signature invalid | No | — | — | — | 401 + security event |
| Our 5xx on call.started | Yes | Vapi (provider) | provider's own | provider cap | Reconciled at call.end |
| Tool call: validation error | No (logical) | LLM re-prompts with corrected args | — | 3 attempts/turn | Clarify or handoff |
| Tool call: slot conflict | No (logical) | LLM offers alternatives | — | — | Caller picks alt slot |
| Tool call: DB timeout | Yes | our app (1 retry in-tx safe ops) | 100 ms + jitter | 1 | 503 → Vapi tool timeout → idempotent retry |
| Tool call: idempotency hit | No | return cached result | — | — | Same `ToolResult` as first execution |
| Outbox consumer failure | Yes | worker | `2^n` s + jitter | 10 → DLQ | DLQ alert + manual/auto replay |

### 5.5 Observability hooks per step

Every webhook and tool call emits: `trace_id` (OTel span per webhook, child spans for
authn/authz/validation/domain/DB), `call_id`, `tenant_id`, `conversation_id`,
`tool_execution_id`, provider latency, result code. A full-call trace must be
reconstructable from `call_events` alone (event sourcing-lite: every webhook appended as
immutable `call_events` row before processing).

---

## 6. Realtime Voice Architecture

### 6.1 Two operating modes (both supported, behind `VoiceProvider`)

**Mode A — Provider-orchestrated (Vapi, MVP):** Vapi runs STT→LLM→TTS loop itself. We
receive (a) lifecycle webhooks, (b) tool-call webhooks, (c) end-of-call artifacts.
Our brain is the **Tool Router + policy payload** we push into Vapi assistant config.
Fast to ship, least control.

**Mode B — Self-orchestrated (LiveKit/Pipecat, scale):** media streams to us; our
Conversation Engine runs the turn loop against STT/LLM/TTS ports directly. Maximum
control, provider mix-and-match per tenant, lower unit cost. The domain/application
layers are **identical** in both modes — only the voice adapter and the conversational
loop location change.

### 6.2 Latency budget (voice quality)

Measured from caller-end-of-speech to first-audio-byte of reply:

| Segment | Target p50 | Target p95 | Techniques |
|---|---|---|---|
| STT finalization | 300 ms | 600 ms | Streaming STT w/ endpointing (VAD), interim results, `endpointing_ms` tuned per language |
| LLM first token | 400 ms | 900 ms | Gemini Flash / GPT-4.1-mini class; streaming; concise policy prompt; pre-warmed connections |
| Tool round-trip (when needed) | 600 ms | 1,500 ms | Webhook ACK fast; DB query indexed; Redis slot-hold check first; **no external calls inline** |
| TTS first audio byte | 250 ms | 600 ms | Streaming TTS, sentence-chunked synthesis, low-latency tier (Flash/Bulbul/Sonic) |
| Network (India) | 100 ms | 250 ms | Provider PoPs in India; Vapi/LiveKit edge selection; TLS session reuse |
| **Total: simple reply** | **~1.0 s** | **≤ 2.0 s** | |
| **Total: tool-assisted reply** | **~1.6 s** | **≤ 3.0 s** | Filler phrase ("ek second, check kar rahi hoon…") streamed *while* tool executes if >800 ms |

**Pause-minimization techniques:** streaming everything end-to-end; speculative TTS of
filler acknowledgment on tool-call start; barge-in support (cancel TTS on caller VAD);
keep-alive gRPC/WS connections from voice provider to STT/LLM/TTS (adapter config, not
our code in Mode A); regional PoPs; avoiding our backend in the pure-conversation path
entirely in Mode A (backend only sees tool calls).

### 6.3 Interruption, overlap, noise

- **Barge-in:** voice provider cancels TTS playback on caller speech; emits
  `speech.interrupted` event → we log it, no state change (the in-flight tool result is
  still delivered; LLM re-plans from new transcript).
- **Speech overlap / crosstalk:** STT diarization off (single caller assumption); on
  persistent overlap, engine asks one-at-a-time clarification.
- **Background noise:** Deepgram `smart_format`+noise suppression; 2 consecutive
  low-confidence (<0.5) transcripts → `CLARIFYING`; 3 → offer callback/human.
- **Language switch mid-call:** STT language set to multi (`en-IN`+`hi` code-mixed mode
  where supported); policy prompt explicitly bilingual; LLM mirrors caller's latest
  language. Unexpected language (e.g., Tamil in MVP) → detect → polite "we'll call you
  back with someone who speaks Tamil" → callback task with `language_preference` tag.

### 6.4 Deployment during active calls

Webhooks are stateless; conversation state lives in Postgres/Redis, **not** in process
memory. Rolling deploys: ALB connection draining (30 s) → in-flight tool webhooks finish;
new webhooks hit new tasks. A call spanning a deploy sees zero disruption. Schema
migrations are expand-only during traffic (see CI/CD) so old and new code coexist.

### 6.5 Voice runtime failure modes

| Failure | Detection | Behavior |
|---|---|---|
| Vapi full outage | health-check probe + webhook silence + provider status | Exotel fallback audio route: apology + voicemail → callback task; status page update; **no state corruption possible** (nothing committed mid-call except via completed tool calls, which are transactional) |
| Webhook flood/replay storm | rate anomaly alert | per-provider rate limiter + dedupe index absorb it |
| Tool webhook arriving after call ended | `calls.status` check | Accept idempotently (booking may legitimately commit at the buzzer); mark event `late_arrival=true` for metrics |
| Clock skew on signatures | skew metric | ±5 min tolerance; alert at >2 min provider skew |
