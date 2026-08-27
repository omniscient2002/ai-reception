# 02 — AI runtime, Clarification, routing, latency, self-hosting, voice

## §12. AI runtime (world-class realtime)

```text
audio ──▶ streaming STT ──▶ partial transcripts ──▶ intent/entity (streaming, small model)
   │ (VAD + endpointing)                                    │
   │                                                        ▼
   │                                      speculative READ-ONLY execution (§42)
   │                                      ├─ availability (scheduler)
   │                                      ├─ knowledge retrieval
   │                                      ├─ entity lookup
   │                                      └─ context/memory assembly
   │                                                        │
   └────────────────────────────────────────────────────────┼───────────────┐
                                                            ▼               │
                                            ROUTER (deterministic, §13)      │
                                            State/Fact │ Deterministic │ Fast │ Strong │ Human
                                                            │               │
                                 CLARIFICATION ENGINE (intent ≠ action, §12.1)
                                                            │               │
                                             tool/capability loop (≤ N rounds, each through Decision→Execution)
                                                            │               │
                                             guarded response generation (grounded + cited)
                                                            │               │
                                             sentence-chunked streaming TTS ──▶ audio
                                                            │               │
                                             barge-in / human takeover (cancel TTS+LLM)
```

Improvements over V3:

1. **Speculative reads are formally read-only** and re-validated at commit (§42).
2. **Intent/entity run on partials**, giving the router signal before end-of-speech.
3. **Deterministic router** (§13) — no LLM choosing an LLM.
4. **Context assembly is the Context Engine** (§2.5) — a separate, budgeted component.
5. **Guarded response** = grounded + canonical-value + confirmation gate.

## §12.1 Clarification Engine (intent must NOT equal action)

**Hard invariant:** an inferred intent never auto-produces a mutating capability call.

```text
Intent ─▶ candidate actions ─▶ missing/uncertain information ─▶ clarification ─▶ policy/confirmation ─▶ action
```

Customer *"I don't think I can make tomorrow"* → `intent = possible_cancel_or_reschedule`, **not**
`booking.cancel()`. The Clarification Engine:

- **Detects missing information** — required capability arguments not yet resolved (which booking,
  which date, confirm or just asking).
- **Ranks uncertainty** — which missing slot *most* changes the outcome (e.g., "cancel vs reschedule"
  matters more than "which day").
- **Asks the minimal question** — one clarifier that maximally disambiguates.
- **Combines questions** when they're independent and cheap to answer together ("cancel or reschedule?"
  + "tomorrow or a later date?").
- **Escalates** when clarification is failing (3+ rounds), or ambiguity is on a HIGH-risk action — never
  loops the customer indefinitely.

**Rule:** a mutating capability requires *both* (a) resolved, validated arguments and (b) explicit
customer confirmation (per the capability's `confirmation`/`approval` contract, §7). An unconfirmed
intent can only produce a **read** (look up availability, check status) or a **question**, never a write.

## §13. Routing model (5 paths, deterministic router)

| Path | When | Mechanism | Latency |
|---|---|---|---|
| **A. State/Fact** | authoritative facts already answer (hours, status, balance) | scoped read capability → DB, no LLM | <80 ms |
| **B. Deterministic** | known slot-fill over a known capability, high-confidence entities | run capability + rule-built reply | <150 ms |
| **C. Fast model** | standard turn, low risk, some ambiguity, entities mostly resolved | 7–8B fine-tuned | 150–400 ms |
| **D. Strong model** | multi-step, negotiation, low confidence, multi-intent, MEDIUM/HIGH risk | frontier model | 500–2000 ms |
| **E. Human** | escalation policy, `HUMAN_ONLY`/`HIGH_RISK`, explicit request, repeated failures, CRITICAL risk | human | — |

**Reads are gated too.** "State/Fact" is *not* a raw SQL path: it resolves a scoped **read** capability
(permission + RLS + freshness) and returns only what the actor may see. The "no LLM" describes the
mechanism, not a relaxation of authorization — invariant #13 holds on every path, read or write.

### Router inputs (all cheap & local)

```text
intent distribution        entity round-trip confidence
trust level                risk (of the candidate action)
action candidate           active workflow state
channel                    latency budget
cost budget                capability health (kill-switch / degraded state)
provider health            (STT/LLM/TTS/telephony — §22)
```

### Routing policy (precise, deterministic)

A rules table, evaluated in order; first match wins:

1. `HUMAN_ONLY` trust, explicit "talk to a human", repeated clarification failure, CRITICAL risk →
   **Human**.
2. `HIGH_RISK` trust or DISABLED capability (for the required action) → **Human** (or refuse).
3. A high-confidence fact/state query → **State/Fact**.
4. High-confidence slot-fill over one LOW/MEDIUM capability, no clarification needed → **Deterministic**.
5. Otherwise if latency budget is tight and ambiguity is low and risk ≤ MEDIUM → **Fast**.
6. Otherwise → **Strong**.
7. Any model path whose provider is unhealthy (circuit open) → fall back one tier (Fast→Strong→Human).

The router is a **rules table + a calibrated small classifier**, never an LLM. Predictable, debuggable,
<30 ms.

## §14. Latency-first engineering

### Targets (explicitly NOT guarantees)

| Metric | Target |
|---|---|
| p50 time-to-first-audio | ~700 ms |
| p95 SLO | ~1.2 s |
| p99 degradation threshold | ~2.0 s (past this, alert + investigate) |
| Tool-assisted turn (complete) | p95 ≤ 3 s |

### Budget (end-of-speech → first audio)

| Stage | Budget | Technique |
|---|---|---|
| Endpointing | 200–300 ms | VAD endpointing (content-based) |
| Intent/entity (partials) | overlaps STT | streaming, already running |
| Speculative reads | already done | fired on partial intent |
| Router | <30 ms | deterministic |
| LLM first token (fast) | 150–400 ms | small model, persistent KV cache |
| LLM first token (strong) | 300–800 ms | `stream=true` |
| Tool execution (prefetched) | ~0 ms | speculative result in hand |
| Tool execution (cold) | 20–200 ms | local DB, indexed, pooled |
| TTS first byte | 150–250 ms | sentence-chunked streaming |
| Network | 30–80 ms | regional compute, keepalive |

### Overlap & safe vs unsafe optimizations

| Optimization | Safe? | Why |
|---|---|---|
| Persistent connections (HTTP/2, WS) | ✅ | no semantic effect |
| Streaming STT/LLM/TTS | ✅ | output identical |
| **Read-only** speculative availability/retrieval/lookup | ✅ *with commit re-validation* (§42) | reads don't mutate |
| Sentence-chunked TTS | ✅ | same final audio |
| Caching hours/prices/availability (short TTL) | ✅ | read-only; TTL bounds staleness |
| Model warmup / persistent KV cache | ✅ | no semantic effect |
| Cancellation on barge-in | ✅ | correct by design |
| **Speculative writes** (book/refund/send) | ❌ **forbidden** | irreversible side effects |
| Auto-retry of mutations | ❌ | double-execution; use idempotency, not blind retry |
| Caching a "held" slot without a real hold row | ❌ | race → double-booking |
| Parallel mutating tool calls | ❌ | ordering + partial-failure |

**The rule:** anything that reads may be speculative; anything that writes may not. Writes go through
Decision → Execution, once, idempotently, with the DB constraint as the final authority. The re-validation
at commit is *not* optional — it's the price of speculative latency, and it is cheap (one indexed check).

## §15. Self-hosting strategy (staged, economic)

| Component | Start | When to self-host | Trigger | Reliability implication |
|---|---|---|---|---|
| Voice control loop | **own day one** | — | — | you control barge-in/latency; the moat |
| LLM (fast path) | managed | vLLM 7–8B Q4 (A10/L4) | monthly spend > GPU+ops; concurrency justifies batching | local overload → fall back to managed |
| LLM (strong path) | managed frontier | 32–70B local, or stay managed | only if frontier cost/latency dominates | keep managed fallback |
| STT | managed | streaming Whisper/Paraformer | volume + accent needs | streaming STT is hard; self-host last of the voice trio |
| TTS | managed | XTTS/StyleTTS | volume | quality regression risk |
| DB/Redis/storage | managed | only air-gapped/on-prem | — | running Postgres yourself is a cost, not a win |
| Telephony, payments, email/SMS/WA | **never** | — | regulated/carrier-grade | — |

**Principle:** self-host what you *own* and what's in the *hot path*; rent commodity regulated
infrastructure. Do not self-host because open-source exists — only when latency, margin, or sovereignty
justify it.

## §16. Voice runtime decision (provider-independent control abstraction)

The requirement is **provider independence**: the Business Runtime and domain must never depend on the
voice provider. The way to guarantee that is to **own the control abstraction** from day one — not to
prematurely commit to building a custom realtime runtime.

```text
own from day one (non-negotiable):
  • VoiceTransport port (send_audio / recv_audio / emit_event)  ← the seam
  • the turn boundary: audio-in → Situation → Context → proposal → Decision/Execution → guarded response
  • the Decision/Execution interface the voice layer calls into
  (i.e., the *control abstraction* is yours; the transport is not)

implementation strategy (INITIAL → TRANSITION → MATURE):
  INITIAL    rent the transport: Vapi/Retell or LiveKit/Exotel/Twilio Media Streams
             — fastest path to a working call; the port keeps it swappable
  TRANSITION migrate the turn loop to a self-built WS loop (content-VAD endpointing, barge-in,
             speculative reads) once latency/barge-in/margin justify it
  MATURE     own multi-channel/multi-party/multi-region media only when a real market demands it
```

- **Vapi/Retell:** acceptable to *rent initially* for speed, but **not** to build the product on — the
  per-minute markup and the loss of barge-in/endpointing control are the reasons to migrate, not
  ideology.
- **LiveKit/Pipecat:** a *media substrate* you may adopt permanently underneath your own loop; it is not
  the loop.
- **The invariant:** Exotel AgentStream, Twilio Media Streams, LiveKit, Vapi, and plain WebRTC are all
  adapters behind `VoiceTransport`. Replacing the provider changes an adapter, never the domain, the
  Situation, or the Business Runtime.

**Honest position:** owning the control abstraction is the moat (you own *when and how the AI
decides/acts*); owning the media transport is a cost you take on only when it buys latency, barge-in
quality, or margin. Do not rebuild WebRTC infrastructure to prove a point.

## §22. Provider health routing

Every external provider (STT, LLM, TTS, telephony, calendar, messaging, payment, custom integration)
carries a live health signal, tracked proactively (not just on failure):

```text
ProviderHealth:
  latency (p50/p95/p99)
  error_rate, timeout_rate
  availability (circuit-breaker state: CLOSED/OPEN/HALF_OPEN)
  capacity (concurrency headroom)
  cost (current per-unit)
  region (round-trip to this deployment)
  quality (per-provider eval score, if measured)
```

- **The router consumes health as an input** (§13): a provider whose circuit is `OPEN` is skipped; a
  model with high p95 or low quality is deprioritized for `Strong`, promoted off `Fast`, etc. This is
  *proactive* failover — degraded providers are avoided before they fail mid-turn.
- **Health is scoped** (global / region / tenant-usage), decayed over time, and written by the
  adapters' circuit breakers + the synthetic monitor's probes.
- **No silent failures:** a provider marked unhealthy forces a fallback path (or human) *and* an alert;
  it is never silently retried into the ground.
