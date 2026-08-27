# 2. AI architecture — the runtime

This is the heart. Pipeline first, then the routing decision.

## §5.1 The full pipeline (streaming, not serial)

```text
audio ──▶ streaming STT ──▶ partial transcripts ──┐
        (VAD/endpointing)                          │
                                                   ▼
                    ┌─────────────────────────────────────────────┐
                    │  ROUTER: deterministic → small → large → human │
                    └─────────────────────────────────────────────┘
                        │ (speculative, in parallel)
                        ├─ intent classification (small model)
                        ├─ entity extraction (streaming)
                        ├─ speculative retrieval (Business Brain)
                        ├─ speculative availability (scheduler)   ← only if booking intent
                        ▼
                   tool loop (≤ N rounds, each tool through capability gate)
                        │
                        ▼
                   response generation (grounded, cited)
                        │
                        ▼
                   streaming TTS (sentence-chunked) ──▶ audio
                        │
                        ▼
              barge-in / interruption (cancel TTS+LLM, next turn)
```

### Stage design

| Stage | Design |
|---|---|
| Streaming STT | interim transcripts (`is_final=false`) feed the router early; final re-keys. |
| Endpointing | VAD endpointing (not a fixed silence timer — content-based VAD is the proven path). |
| Intent prediction | small model/classifier emits a *distribution* over intents from partials. |
| Entity extraction | streaming slot-filler produces `{service, datetime, person, resource}` incrementally. |
| Speculative retrieval | on intent ≈ `booking`, fire `resource.availability` *before* the final transcript lands. |
| Fast paths | `"what are your hours?"`, `"hi"`, `"is X in stock?"` → deterministic answer, no frontier model. |
| Model routing | a router picks the model (§5.4). |
| Tool calling | the same capability loop (`run_turn`), with risk/approval gating. |
| Memory | short-term (session) + long-term (customer/business) injected as curated context. |
| Policy enforcement | `guard_reply`-style output validation: confirmations gated on committed results. |
| Hallucination prevention | grounded generation (cite the source), canonical-value enforcement (never invent a date/time/price — always from a tool), confirmation gate. |
| Streaming TTS | sentence-chunker emits the first sentence to TTS while the LLM streams the rest. |
| Barge-in | caller speech truncates TTS/LLM and starts the next turn. |

## §5.2 The routing decision (A/B/C/D)

The router scores each turn on three axes: *intent complexity*, *estimated confidence*, and *max
risk tier of the actions involved*.

| Path | When | Model | Latency class |
|---|---|---|---|
| **A. Deterministic** | greeting, hours, directions, high-confidence FAQ, trivial slot-fill | no LLM (rule/retrieval/DB) | <100 ms |
| **B. Fast small model** | standard booking/reschedule/cancel/FAQ with clear slots | fine-tuned 7–8B (self-host target) | 150–400 ms |
| **C. Strong model** | multi-step, ambiguous, negotiation, multi-intent, low confidence, high-risk action | frontier (GPT-4o / Claude / Gemini Pro / DeepSeek-V3) | 500–2000 ms |
| **D. Human** | escalation policy, explicit request, repeated failures, CRITICAL risk, emotion | human | — |

The router is a **classifier + a policy table** (not another LLM in the hot path). Confidence is
estimated by the small model's calibration, agreement between partial/final intents, and whether
entities round-trip against the DB. This tiering is what makes latency *and* cost *and* correctness
simultaneous: you only pay frontier-model latency when the turn actually needs it.

## §5.3 Hallucination prevention (concretely)

- **Grounded generation**: every factual claim is produced from a tool result or a cited knowledge
  item, not from parametric memory.
- **Canonical-value enforcement**: dates, times, prices, order numbers, and statuses must originate
  from a tool; the model may rephrase but not invent.
- **Confirmation gate**: a positive "confirmed" is emitted only when the committed `book` result's
  `confirmation_code` is present; otherwise fall back to a safe non-confirmation.
- **Output validators**: schema/policy checks on the final reply (no PII, no unsupported claims).
- **Read-scoped tool surface**: the model can only ask for data it is allowed to see, so it cannot
  hallucinate *from* data it can't even access.

## §5.4 Model routing

- **Router** prefers the fast local model; escalates to frontier on low confidence / high complexity /
  low calibration.
- **Streaming** everywhere (`stream=true`); retry only before first token; mid-stream failure →
  fall back to batch path, then to the fallback provider.
- **One prompt contract** across models; adapters translate history/tool format (OpenAI vs Gemini).
- **Cost/latency guardrails**: per-turn token budget, tool-count cap, and a max-round limit in the
  tool loop.
