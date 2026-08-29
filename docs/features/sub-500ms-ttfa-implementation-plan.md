# Sub-500ms TTFA — Detailed Implementation Plan (Phases 9–14)

**Audience:** engineers executing the next wave of work. Read `docs/MASTER.md` first (Phases
1–8 are complete and red-team passed), then `docs/features/sub-500ms-ttfa-integration.md`
(the analysis this plan executes), then this doc.

**Status:** PLAN (not implemented). Labels: **VERIFIED** (observed in code), **INFERRED** (from
design + code), **UNVERIFIED** (claimed but not demonstrated), **TODO** (planned).

**Context (VERIFIED):** Phases 1–8 built and froze `spine` (the write path) and `frontoffice`
(the conversation engine). What remains is (a) wiring them to the live voice harness, and (b)
retrofitting the latency layer. The live path `receptionist` has **no** imports of `spine` or
`frontoffice` (VERIFIED — `grep` returns nothing); `frontoffice` names the spine only in
docstrings ("handler is the spine… wired by composition") with no actual wiring (VERIFIED).

---

## Sequencing overview

Two tracks, interleaved so every phase ships independently:

| Track | Phases | Outcome |
|---|---|---|
| **T1 — Correctness strangler-fig** | 9 | voice path books through `frontoffice → spine` (single authority) |
| **T2 — Latency layer** | 10–13 | streaming, adaptive endpointing, deterministic controller, speculation/barge-in |
| **Validation** | 14 | prove/refute the sub-500ms target + cost, then rollout |

Rule for all phases: **do not modify `src/spine/`.** It is frozen and mutation-tested. Everything
lands in `receptionist` (voice edge) or in a new composition layer.

---

## Phase 9 — Composition: voice path → frontoffice → spine (correctness half)

**Goal:** a real phone call books an appointment through the frozen spine, not through
`receptionist`'s parallel tool loop.

**Why first:** every later phase measures latency on a pipeline that must be *correct*. There is
no point streaming a wrong booking path. This also collapses the "two write schemas" risk
(`docs/features/sub-500ms-ttfa-integration.md` §5.1).

**Current state (VERIFIED):**
- `AgentStreamSession.process_turn` calls `run_turn` (`receptionist/conversation/agent.py:230`),
  which drives `receptionist/conversation/tools/router.py` → `receptionist/application/booking_service.py`
  → its own `Appointment`/`OutboxEvent` tables.
- `frontoffice` `ConversationService` (`application/conversation.py:105`) is the tested engine, but
  its `booking.request`/`business.lookup` tools have no handler wired to the spine.

**Tasks (ordered):**

1. **Spine production composition.** Build a `spine/composition.py` (mirroring what
   `tests/spine/conftest.py` already assembles) that wires: `DecisionEngine`
   (`capabilities/registry.py` + preconditions), `AuthorizationService`, `ExecutionEngine`
   (`runtime/execution/engine.py`) with a Postgres `BookingRepository` and Postgres `ClaimStore`,
   `SnapshotProvider` (`infra/snapshot.py`), and `BookingService` (`application/booking.py:44`).
2. **Frontoffice → spine handler adapters.** Write the two handlers the frontoffice tool catalog
   requires (`frontoffice/tools/__init__.py`: `business.lookup`, `booking.request`):
   - `business.lookup` → `KnowledgeRepository` (already exists; no spine needed).
   - `booking.request` → translate the string-typed `ToolRequest` (`resource_id`, `window_start`,
     `window_end`) into spine types: `Proposal(capability="booking.create", arguments={"resource_id": UUID, "window": TimeWindow})`
     + `AuthenticatedIdentity(tenant_id, actor_id)`, call `BookingService.book`, and map the
     `GuardedReply` → `ToolResult` (confirmation code only when committed — the zero-fabrication gate).
3. **Frontoffice composition.** Build `frontoffice/composition.py`: `ConversationService` wired
   with the deterministic `intent_classifier`, `KnowledgeRepository`, `CallerRepository`,
   `ConversationRepository`, and `StrictToolExecutor` with the spine-backed handlers.
4. **Rewire the live path.** In `api/routes/agentstream.py`, replace the `execute_tool` closure
   (which calls the receptionist tool router) with a call into `ConversationService.handle_turn`.
   Map `TurnOutcome.reply_text` → TTS. Retire `run_turn` from the realtime path (keep it only for
   non-voice channels until they migrate).
5. **Single authority.** After this, `book_appointment` flows to `spine_bookings`. Delete the
   now-unused receptionist booking write path once no other caller uses it.

**Dependencies:** Phases 1–8 (done). **Priority:** P0.

**Latency impact:** neutral (may add one hop until streaming lands — measure, don't assume).
**Cost impact:** removes duplicate schema/worker overhead eventually; neutral short-term.

**Risks:**
- Identity mapping: Exotel `to`-number → tenant → `AuthenticatedIdentity` with correct
  permissions/trust must be server-derived (never from caller input). Reuse the existing
  `_resolve_tenant_and_setup` server-side resolution in `agentstream.py:92`.
- `SnapshotProvider` availability capture must be real (not stubbed) or `booking.create`'s
  `slot_free` precondition is meaningless.
- Type-translation bugs at the string→`TimeWindow` boundary (TZ handling).

**Definition of done:**
- A scripted end-to-end call (simulated Exotel WS) produces a `spine_bookings` row and a guarded
  confirmation, with exactly one winner under the existing 100-concurrent-booking test.
- Existing spine + frontoffice tests stay green; `make test` + `make lint typecheck` clean.
- Zero-fabrication eval harness green (confirmation spoken only from a committed `spine` booking).

---

## Phase 10 — Streaming ports + adapters (latency foundation)

**Goal:** STT/TTS/LLM all stream behind their ports, with batch fallback. This is the unlock for
every subsequent latency win.

**Current state (VERIFIED):** `ports/stt.py` is one-shot ("streaming is a later refinement");
`ports/tts.py` is one-shot; `ports/llm.py` already has `stream_turn` + `materialize_stream`
fallback (unused in the voice path).

**Tasks:**
1. Extend `ports/stt.py` with a streaming protocol (partial transcripts + `is_final` + confidence).
   Keep `transcribe()` as the batch fallback.
2. Extend `ports/tts.py` with chunked synthesis (`TextStream` → `AsyncIterator[AudioChunk]`).
   Add a sentence chunker that splits on `.`/`?`/`!`/Hindi `।` and `|`.
3. Wire `LLMProvider.stream_turn` into the voice path (already in the port).
4. Streaming adapters: Sarvam/Deepgram STT (verify streaming — UNVERIFIED), Sarvam/ElevenLabs/
   Cartesia TTS, aihubmix/Gemini LLM. Each adapter keeps a batch fallback behind the same port.
5. Add a `TransportCapability` probe (distinct from `spine/capabilities/registry.py`) that tests,
   at startup, whether each provider streams; unproven → treat as absent.

Mechanics of the adapter/streaming work are already specified in
`docs/features/latency-streaming-pipeline.md` §4–§5 (port signatures, endpoint notes).

**Dependencies:** Phase 9 (so we stream a correct path). **Priority:** P0.

**Latency impact:** removes the serial full-buffer STT→LLM→TTS; enables overlap.
**Cost impact:** enables VAD-gated STT billing later; neutral now.

**Risks:** Sarvam streaming availability (UNVERIFIED) — fall back to chunked/batch + Silero VAD;
streaming tool-call handling complexity (stream until a tool call, then execute + continue).

**Definition of done:** unit tests for parsers/chunker + adapters; `mypy --strict` clean;
integration test with stubbed chunk-emitting LLM/TTS proves overlap (TTS first byte precedes LLM
completion); `make test` green.

---

## Phase 11 — Audio Engine + adaptive endpointing + deadline

**Goal:** replace the fixed 500 ms trailing-silence with adaptive end-of-turn, on a dedicated
audio engine, with a hard per-turn deadline.

**Current state (VERIFIED):** VAD/endpointing is inline in `AgentStreamSession`
(`on_media`, `_has_voice`, `_trailing_silence >= _silence_samples`, `MAX_TURN_SECONDS = 25`).

**Tasks:**
1. Extract a dedicated audio engine (`adapters/voice/exotel/audio_engine.py`): PCM clock, frame
   fan-out, jitter buffer, VAD, adaptive end-of-turn (confidence-based), playback buffer.
2. Adaptive endpointing: emit `{eot, confidence}` from a lightweight classifier over partials +
   energy; a **conservative fallback** = the existing silence timer. No rigid 50 ms floor.
3. Add the per-turn deadline owned by the latency controller (Phase 12); downstream components
   operate within the remaining budget and may not extend it.
4. Add the fallback ladder: `valid response → cached/template → truthful filler → human handoff`
   (never claim an unoccurred action/result).

**Dependencies:** Phase 10 (partials needed for endpointing). **Priority:** P0.

**Latency impact:** removes the fixed 500 ms floor; the biggest single-stage win.
**Cost impact:** VAD gating reduces STT billed seconds (measure — do not assume).

**Risks:** early-cutoff on noise (mitigate with conservative fallback + confidence threshold);
echo-induced barge-in false triggers (need AEC hint — UNVERIFIED availability from Exotel).

**Definition of done:** endpointing unit tests over a synthetic silence/speech corpus; per-stage
spans (`endpointing_ms`) emitted; deadline enforced (test proves no component extends it).

---

## Phase 12 — Deterministic latency controller (reuse `route()`)

**Goal:** a deterministic decision per turn — template/classifier/fast/strong/human — feeding the
cheapest capable path, with a template/audio cache.

**Current state (VERIFIED):** `spine/intelligence/router.py::route()` is a pure 5-path router
(STATE_FACT/DETERMINISTIC/FAST_MODEL/STRONG_MODEL/HUMAN). `frontoffice/infra/intent_classifier.py::classify()`
is a second, English-only keyword classifier. Neither is wired into the realtime loop.

**Tasks:**
1. Make `route()` canonical for the voice path (import/reuse — do **not** build a third router).
2. Add a template/audio cache (pre-generated, per-tenant, versioned) checked before TTS/LLM.
3. Add model tiers behind `LLMProvider`: a fast non-reasoning flash tier (UNVERIFIED model id —
   replace `deep-deepseek-v4-pro`) + the existing strong/fallback tier.
4. Wire the controller decision into the turn loop with cost+reason telemetry.

**Dependencies:** Phases 10–11. **Priority:** P1.

**Latency impact:** removes LLM from template/classifier turns; deterministic path targets the
~265 ms serial floor.
**Cost impact:** largest token savings (deterministic turns pay nothing).

**Risks:** the deterministic path is **English-only today** (VERIFIED — `_KEYWORDS`). Telugu/
Hindi/code-switch needs transliterated/Indic keyword sets or a tiny classifier first, else the
fast path silently misses Indic callers. Do that **before** claiming Telugu-fast-path.

**Definition of done:** route decision + reason + cost logged per turn; eval regression green
(zero fabrication, tool accuracy); a Telugu/Hinglish corpus is classified by the fast path.

---

## Phase 13 — Speculation + barge-in + versioning (optional accelerators)

**Goal:** push P50 toward ~250 ms via safe speculative drafts and sub-100 ms barge-in. These are
**accelerators, not the P95 requirement** — the deterministic path must already satisfy the target.

**Tasks:**
1. Add the identity tuple `(call_id, turn_id, hypothesis_id, transcript_version, generation_id)`
   to turn objects; mismatch ⇒ silent discard (never reaches playback/effects).
2. Speculative fast-LLM drafts on high-confidence partials, cancel-tokened and budget-capped
   (`max_requests/turn`, `max_wall_clock_lifetime`, `max_resource_budget`). Spec never requests
   mutating tools; view-type pre-compute only.
3. Barge-in: independent cancel of VAD/TTS/LLM/playback channels; playback buffer flush < 100 ms.

**Dependencies:** Phases 10–12. **Priority:** P2.

**Latency impact:** removes LLM TTFB from the serial path on spec-hit.
**Cost impact:** metered speculation; auto-throttle τ on hit-rate; off by default.

**Risks:** speculation spend on misses (meter + throttle); concurrency of cancel tokens (race-test
like the 100-booking test).

**Definition of done:** speculation never produces a mutating effect (invariant test); barge-in
time-to-silence measured < 100 ms; hit-rate + cost delta logged.

---

## Phase 14 — Benchmark, cost, hardening, rollout

**Goal:** prove or refute the sub-500ms target and the cost model; roll out behind flags.

**Tasks:**
1. Replay harness driving the AgentStream WS deterministically; corpus = Telugu / Hinglish /
   English / code-switch / noise / pause patterns / barge-in markers.
2. Metrics: `fmr_ms` P50/P90/P95 (the gate), `far_ms` (diagnostic only), `trc_ms`, per-stage spans,
   WER per language bucket, barge-in time-to-silence, cost per successful call.
3. Fault injection per stage (STT/LLM/TTS/telephony outage → degraded path + truthful filler).
4. Gates before scale claims: P95 FMR < 450 ms aim / < 500 ms ceiling; zero fabricated
   confirmations; cross-tenant RLS tests green; 100-concurrent single-winner green.
5. Canary rollout behind `STREAMING=on|off` + provider capability flags.

**Dependencies:** all. **Priority:** P0 before scaling.

**Latency impact:** validation only. **Cost impact:** selects tiers with evidence.

**Risks:** P95 < 500 ms is **not guaranteed** under provider degradation — report measured values,
not targets.

**Definition of done:** benchmark report with VERIFIED numbers; go/no-go criteria documented.

---

## Cross-cutting: what not to do (repeated from the analysis)

- Do **not** modify `src/spine/` (frozen invariants).
- Do **not** build a third router — reuse `route()`.
- Do **not** make speculation a P95 dependency.
- Do **not** assume streaming/billing/region-pinning — probe each provider; unproven → absent.

## Effort & ordering summary

| Phase | Track | Priority | Depends on | Independent to ship? |
|---|---|---|---|---|
| 9 | T1 correctness | P0 | Phases 1–8 | yes |
| 10 | T2 latency | P0 | 9 | no (needs 9) |
| 11 | T2 latency | P0 | 10 | no |
| 12 | T2 latency | P1 | 10–11 | no |
| 13 | T2 latency | P2 | 10–12 | no |
| 14 | validation | P0 | all | — |

Recommended execution: **9 → 10 → 11 → 12 → 14 (first measurement gate) → 13 → 14 (full)**.
Phase 9 is the correctness keystone; 10–12 are the latency core; 13 is optional polish; 14's first
pass after 12 gives the honest number that decides whether 13 is worth its complexity.
