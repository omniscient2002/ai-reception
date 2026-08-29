# Sub-500ms TTFA Architecture & Spine Integration

**Goal:** evolve the live voice path to a **P95 time-to-first-meaningful-response (FMR) < 450 ms,
hard ceiling < 500 ms**, while keeping the frozen `spine` correctness core untouched and routing
the voice harness onto it.

**Status:** PLAN (not implemented). Evidence labels: **VERIFIED** (observed in code),
**INFERRED** (from design + code), **UNVERIFIED** (claimed but not demonstrated), **TODO** (planned).

**Relationship to existing docs:**
- `docs/features/latency-streaming-pipeline.md` — the sub-1 s streaming plan (ports, adapters,
  orchestration, P0–P5). This document **refines the same work to a stricter target** and adds the
  **correctness integration** that the streaming plan explicitly scoped out ("do not change
  domain/scheduling/booking logic").
- `docs/MASTER.md` — the Phases 1–8 system; its "Known limitations #1" (VERIFIED, line 371) names
  the deferred strangler-fig step this document completes.

---

## 1. Key finding: the target architecture is already half-built

The sub-500ms design has two halves, and the repository has already built one to completion.

| Design half | Repository reality | Status |
|---|---|---|
| **Reliability spine** — Plan → Policy → Effect → Outbox → Provider → Webhook → Reconcile → Confirmed | `src/spine/` implements this exactly (`Proposal` → pure `DecisionEngine` → `ExecutionEngine` → `Booking` aggregate → `OutboxEvent` → `EffectIntent` → provider adapters → `webhook_processor`/`reconcile`). 642 tests, mutation 60/60 (VERIFIED in `docs/MASTER.md`). | **Built and frozen** |
| **Latency layer** — streaming STT partials, adaptive endpointing, speculation, streaming TTS, template cache, deadline, barge-in cancels | The live voice path is still the naive batch pipeline (see §2). | **Not built** |

Therefore "integration" is **not** building a new system. It is two things: (a) finish the
already-documented strangler-fig, and (b) retrofit the latency layer onto the voice-harness edge
only.

---

## 2. Where the live voice path actually is today (VERIFIED)

`src/receptionist/adapters/voice/exotel/agentstream.py` is the batch pipeline the design replaces:

| Aspect | Current behavior | Evidence |
|---|---|---|
| Endpointing | fixed 500 ms trailing silence (content VAD) | `agentstream.py:100` — `_trailing_silence >= self._silence_samples` |
| Buffer cap | trailing 25 s kept (Sarvam 30 s limit) | `agentstream.py:30` — `MAX_TURN_SECONDS = 25` |
| Turn | serial `STT → LLM → TTS` | `agentstream.py:120` — `process_turn` |
| STT | one-shot `transcribe()` | `ports/stt.py:10` — *"streaming is a later refinement behind the same port"* |
| TTS | one-shot `synthesize()` | `ports/tts.py:9` |
| LLM | tool loop ≤5 rounds | `conversation/agent.py:230` — `run_turn` |
| Tools | write to `receptionist` schema (its own `Appointment`/`OutboxEvent`), **not** the spine | `conversation/tools/router.py:22` → `application/booking_service.py` |
| LLM router | failover only (no cost tier) | `adapters/llm/router.py` — `LlmRouter` |

---

## 3. Component-by-component mapping (design → repo)

| Sub-500ms design component | Existing symbol | Status |
|---|---|---|
| Telephony (Exotel AgentStream) | `receptionist/api/routes/agentstream.py` | exists, batch |
| Audio Engine (clock/jitter/VAD/EoT/playback) | inline in `AgentStreamSession` (`on_media`/`_has_voice`) | exists, naive, not extracted |
| Streaming STT (partials) | `ports/stt.py::transcribe` | **missing** (port designed to extend) |
| Streaming TTS (chunk) | `ports/tts.py::synthesize` | **missing** |
| Streaming LLM | `ports/llm.py::stream_turn` + `materialize_stream` fallback | **exists, unused** in voice path |
| Deterministic router | `spine/intelligence/router.py::route()` (5-path) **and** `frontoffice/infra/intent_classifier.py::classify()` | **exists ×2** — two overlapping routers |
| Latency Controller (deterministic, per-turn deadline) | `route()` is closest; no deadline in realtime | **missing** in voice path |
| Plan → Policy → Effect gate | `spine` `DecisionEngine` + `frontoffice` `ActionEngine` | exists, **not wired to voice path** |
| Effect/Outbox/Webhook/Reconcile | `spine/domain/effects.py`, `infra/dispatcher.py`, `reconcile.py`, `webhook_processor.py` | exists, complete |
| Capability registry | `spine/capabilities/registry.py` (atomic actions) + `domain/effects.py::PROVIDER_CAPABILITIES` | exists — but **not** the transport streaming probe |
| Version/identity tuple for cancellation | `ConversationSession.version` (CAS), `Decision.fingerprint`, `EffectId` | partial; no realtime hypothesis/generation versioning |
| Deadline + fallback ladder | — | **missing** (voice path returns `b""` on any failure) |
| Template/audio cache | — | **missing** |
| Barge-in cancel tokens | — | **missing** |
| Speculation (optional accelerator) | — | **missing** |

---

## 4. Integration plan (strangler-fig, correctness-first)

Rule: **do not touch `src/spine/`** — it is the frozen invariant. Everything lands at the
`receptionist` (voice harness) edge. Order matters: correctness before latency.

### A. Retire the parallel AI-driven tool loop (highest-value correctness step)

Route the voice path through the already-tested engine instead of `run_turn`:

```
AgentStreamSession
  → frontoffice.ConversationService.handle_turn          (frontoffice/application/conversation.py:105)
  → ActionEngine handlers
  → spine.BookingService.book                             (spine/application/booking.py:61)
     identity → snapshot → decide → execute → guarded reply
```

This is the deferred step named in `docs/MASTER.md:371` ("wiring frontoffice handlers to spine
adapters … the strangler-fig completion"). The confirmation gate already exists on both sides
(`guard_reply` in `receptionist`, `authoritative_confirmation` in `spine`); keep one and delete
the duplicate. **Result:** the live path books into `spine_bookings` (the single authority) instead
of `receptionist`'s own `Appointment` table.

### B. Extend the ports for streaming (unlocks all latency work, zero risk)

Add a streaming method to `ports/stt.py` (partial events) and chunked synthesis to `ports/tts.py`,
then wire the already-existing `LLMProvider.stream_turn` into the voice path. One-shot methods
remain as the capability-detected fallback — matching the design's "streaming if proven, else
chunked" rule. Detailed adapter/orchestration notes already live in
`docs/features/latency-streaming-pipeline.md` §4–§6.

### C. Extract the Audio Engine

Pull the VAD/`_has_voice`/`_trailing_silence`/`_silence_samples` + playback buffer out of
`AgentStreamSession` into a dedicated module. Replace the fixed 500 ms with **adaptive
endpointing** that falls back to the existing silence timer (the conservative fallback the design
mandates).

### D. Reuse `spine/intelligence/router.py::route()` as the deterministic Latency Controller

Do not build a new router. Make `route()` canonical for the voice path, then wrap it with:
- the per-turn deadline, and
- the fallback ladder `valid response → cached/template → truthful filler → handoff`
  (never claiming an action/result that has not occurred).

This also collapses the "two routers" problem (see §5.3).

### E. Speculation, template/audio cache, barge-in cancels, version tuple — last, and optional

Only after A–D are benchmarked. Add the
`(call_id, turn_id, hypothesis_id, transcript_version, generation_id)` tuple to turn objects and
cancel tokens to the TTS/LLM stream contracts. These are **accelerators**, not the P95 requirement:
the deterministic/classifier path must hit the target without any speculative LLM.

### F. Add a `TransportCapability` probe

A startup probe (distinct from `spine/capabilities/registry.py` — name it clearly) that tests
Sarvam STT/TTS streaming + persistent sessions, so prewarm is capability-derived, never assumed.

---

## 5. The three real risks the design glossed over

1. **Two write schemas (VERIFIED).** Today the live path books into `receptionist` tables; the
   spine books into `spine_bookings`. Until step A lands they are two authorities. Perfect
   integration = make the spine the single authority and migrate the voice path onto it. The
   design's "Policy → Effect → Outbox" is only *actually true* if the voice path stops calling
   `receptionist/application/booking_service.py`.

2. **The deterministic path is English-only today (VERIFIED).**
   `frontoffice/infra/intent_classifier.py` is keyword-based (`_KEYWORDS` — "book", "cancel",
   "hours", …). Telugu/Hindi/Telugu-English code-switching is **not** handled deterministically,
   so the design's "Telugu-first, LLM-free fast path" is aspirational. **TODO:** add
   transliterated/Indic keyword sets or a tiny classifier before the fast path applies to Telugu
   callers.

3. **Two agents, two routers (VERIFIED).** `receptionist/conversation/agent.py`,
   `spine/intelligence/agent.py`, and `frontoffice`'s `ConversationService` all exist, plus
   `route()` and `classify()`. Integration is mostly **deletion and wiring**, not addition —
   otherwise there are three brains racing.

---

## 6. What NOT to do

- **Do not modify `spine/`** — its invariants are frozen and mutation-tested.
- **Do not build a new router** — reuse `route()`.
- **Do not make speculation a P95 dependency** — it is an optional accelerator.
- **Do not assume streaming/billing/pinning** — probe each provider (step F); treat unproven
  capability as absent (UNVERIFIED until benchmarked).

---

## 7. Latency budget (design targets — not claims)

FMR (first *meaningful* response) is the gate; filler does not count. Pre-EoT work is overlapped
and excluded; only post-EoT serial work is budgeted.

| Post-EoT stage | Aim budget (P95) |
|---|---|
| STT finalize (capability-detected) | 70 ms |
| Router / policy sketch (deterministic) | 25 ms |
| Planner first sentence | 20 ms |
| TTS first chunk (catalog hit = 0) | 110 ms / 0 |
| Network/jitter | 40 ms |
| **Deterministic-lane serial floor** | **~265 ms** |
| Jitter margin → target | **≤ 450 ms aim, 500 ms ceiling** |

**Metrics:** `far_ms` (first audible, incl. filler — diagnostic only), `fmr_ms` (first meaningful,
the gate), `trc_ms` (total completion), plus per-stage spans (`endpointing_ms`, `stt_final_ms`,
`llm_ttft_ms`, `tts_ttfb_ms`) and barge-in time-to-silence (< 100 ms target).

---

## 8. Assumptions to verify before claiming success (UNVERIFIED)

- Sarvam streaming STT/TTS endpoint availability and auth — probe, else chunked fallback.
- A fast non-reasoning function-calling LLM tier (move off `deep-deepseek-v4-pro`) with TTFB
  < 250 ms.
- Telugu/Hindi/code-switch WER parity before the deterministic fast path is trusted for Telugu.
- Prewarm feasibility inside the call-`start` window (Exotel `start` → first `media` gap).

---

## 9. Definition of done

- Voice path books through `frontoffice → spine` (single write authority); `run_turn` tool loop
  retired from the realtime path.
- Streaming STT/TTS/LLM ports in use, with batch fallback verified per provider.
- Adaptive endpointing with the existing silence timer as conservative fallback.
- Deterministic latency controller (reused `route()`) + per-turn deadline + fallback ladder.
- `fmr_ms` P95 measured end-to-end (replay harness), not inferred.
- Zero fabricated confirmations (existing eval gate) and cross-tenant RLS tests stay green.
- Cost per successful call tracked; speculation metered and off by default.
