# 3. Latency-first design & self-hosting

## §6. Latency-first design

### The budget (target, per turn, end-of-speech → first audio)

| Stage | Budget | Technique |
|---|---|---|
| Endpointing | ~200–300 ms | VAD endpointing (not fixed silence) |
| Intent + entity (partials) | overlaps STT | streaming, already running |
| Router decision | <30 ms | classifier + policy, no LLM |
| Speculative availability | already done | fired on partial intent |
| LLM first token (fast path) | 150–400 ms | small self-hosted model, persistent KV cache |
| LLM first token (strong path) | 300–800 ms | streaming, `stream=true` |
| Tool execution (cached/prefetched) | 0–50 ms | speculative result already in hand |
| Tool execution (cold) | 20–200 ms | DB local, indexed, pooled connections |
| TTS first byte | 150–250 ms | streaming/sentence TTS, overlap with LLM tail |
| Network (regional) | 30–80 ms | edge/regional compute, keepalive |
| **Time-to-first-audio** | **~600–900 ms** | — |
| **Tool-assisted turn complete** | **1.5–3 s** | — |

### Where latency actually comes from (and how to kill it)

1. **Reasoning-model latency** (biggest today). Route to a non-reasoning function-calling model for
   the 90% case; keep reasoning only for genuinely hard turns.
2. **Serial STT→LLM→TTS dead air.** Overlap — TTS starts on sentence 1 while the LLM streams; STT
   partials start the LLM early.
3. **Cold tool calls (availability check).** Speculative prefetch on intent; cache working-day
   availability per resource with a short TTL; persistent DB connections.
4. **Connection setup (TLS/HTTP per call).** Process-wide `httpx.AsyncClient` reuse + keepalive,
   HTTP/2 multiplexing to providers, persistent WebSocket for call media.
5. **Round trips.** Batch what can be batched; one speculative availability call instead of N; the
   tool loop only re-enters the LLM when a tool *result* changed the world.
6. **Model routing overhead.** Keep the router deterministic — don't ask an LLM "which LLM should I use".
7. **TTS synthesizing the whole reply before emitting.** Sentence-chunked streaming TTS.

**Local inference** (§7) removes *network* latency for the small-model path; **regional
infrastructure** (single `ap-south-1`, or the customer's region) removes the rest.

## §7. Self-hosting strategy

**Principle: self-host what you *own* and what sits in the *hot path*; rent what is *commodity
regulated infrastructure*.**

| Layer | Start | Self-host later | Rationale |
|---|---|---|---|
| Voice runtime (WS, VAD, barge-in, orchestration) | **own from day one** | — | the moat; don't rent it from Vapi/Retell |
| LLM (small/fast path) | managed | vLLM + 7–8B quantized (AWQ/GPTQ, 4-bit) | removes per-token markup + network latency for the 90% case |
| LLM (strong path) | managed frontier | larger local (32–70B) or keep managed | don't self-host until economics justify |
| STT | managed (Deepgram/Sarvam) | self-host Whisper/Paraformer streaming | latency + accent sensitive; self-host only when volume justifies GPU |
| TTS | managed (ElevenLabs Flash/Sarvam) | self-host (XTTS/StyleTTS) | quality + streaming matter; self-host last |
| Telephony/PSTN | **never** | — | regulated, carrier-grade; rent Exotel/Plivo/Telnyx |
| Payment gateway | **never** | — | PCI, settlement risk |
| DB/Redis/object storage | managed (RDS/ElastiCache/S3) | self-host only for air-gapped/on-prem customers | operational cost of running Postgres yourself > managed |
| Email/SMS/WhatsApp | managed | — | deliverability + carrier relations |

### vLLM specifics

vLLM gives continuous batching + PagedAttention KV cache reuse — a *single* GPU serves *many
concurrent calls* (a 7B Q4 model on one A10/L4 serves ~30–60 concurrent small-model turns; this is
why self-hosting flips from cost to savings at ~concurrency, not at scale-of-tenants).

**Model routing with self-host:** the router prefers the local small model, falls back to managed
frontier on low confidence / high complexity / local overload.

### Economic trigger

Self-host a layer when `monthly managed spend on that layer > GPU + ops amortized cost`, or when
latency/sovereignty becomes a deal-breaker for a customer segment. **The voice runtime is the
exception — own it always**, because it's both the differentiator and the thing a provider would
otherwise bill you per-minute for.

Do not self-host everything for ideological reasons. PSTN, payments, and object-storage redundancy
are rented, full stop.
