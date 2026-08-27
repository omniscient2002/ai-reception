# Feature Plan — Streaming Low-Latency Voice Pipeline

**Goal:** reduce perceived turn latency from ~5–30 s to **≤ 1 s time-to-first-audio** (and
~2–4 s to complete a turn), without changing the domain/tool/booking correctness core.

**Status:** PLAN (not implemented). Evidence labels: **VERIFIED** (observed in code/logs),
**INFERRED** (from design + industry practice), **TODO** (planned).

---

## 1. Problem statement

**VERIFIED** current pipeline (`src/receptionist/adapters/voice/exotel/agentstream.py`
`AgentStreamSession.process_turn`) is three *blocking, one-shot* HTTP calls run in series:

```
PCM buffer → pcm_to_wav → STT(batch) → transcript → LLM(batch) → reply → TTS(batch WAV) → resample → outbound
```

Measured per stage (live call logs):

| Stage | Latency | Why |
|---|---|---|
| STT (Sarvam batch) | 0.5–1.2 s | full WAV upload + wait; fixed 500 ms trailing-silence |
| LLM (aihubmix `deep-deepseek-v4-pro`) | 2–27 s | reasoning model, non-streaming, full response awaited |
| TTS (Sarvam batch) | 2–5 s | full-audio synthesis before any byte returns |
| **Total (serial)** | **~5–30 s** | sum of the above |

The user *perceives* dead air because no audio byte is produced until **all three stages finish**.

## 2. Design principle (the core idea)

Do not try to make each model faster. **Overlap the stages and stream partial output**, so the
metric becomes *time-to-first-audio* instead of *time-to-complete*. This is what the industry
voice platforms (Vapi, Retell, LiveKit, Cartesia, ElevenLabs) do; it is also already specified in
our own design docs (`docs/architecture/07-providers-adapters.md` §16 and
`docs/architecture/02-call-lifecycle-realtime.md` §5).

## 3. Target architecture

```
caller audio ──▶ VAD/endpointing ──▶ streaming STT (interim transcripts)
                                           │ (end-of-speech ~300–500 ms)
                                           ▼
                                      streaming LLM (tokens)
                                           │ first token ~300–500 ms
                                           ▼
                              sentence-chunker ──▶ streaming TTS (per sentence)
                                           │ first audio ~150–250 ms
                                           ▼
                                   WebSocket "media" frames → Exotel → caller hears
                        ▲ LLM tail overlaps TTS head (async pipeline)
```

Target latency budget (overlapped):

| Milestone | Budget |
|---|---|
| End-of-speech detection | ~300 ms (VAD endpointing) |
| First LLM token | ~300–500 ms (flash model, `stream=true`) |
| First TTS audio byte | ~150–250 ms (streaming/sentence TTS) |
| **Time-to-first-audio** | **~500–800 ms** |
| Turn completion | ~2–4 s (tail streams in while caller listens) |

## 4. Port/contract changes (do first — unlock everything)

Extend the ports with **streaming** methods while keeping the batch methods as fallback. This is
purely additive and stays inside `ports/`.

### 4.1 STT — `src/receptionist/ports/stt.py`

```python
class STTProvider(Protocol):
    # existing (batch fallback)
    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript: ...

    # new (streaming)
    def transcribe_stream(self, audio: AsyncIterator[AudioChunk],
                          cfg: TranscribeConfig) -> AsyncIterator[Transcript]: ...
```

`Transcript` gains an `is_final` flag (already present in `ports/canonical.py`) and an optional
`confidence`. Interim transcripts (`is_final=False`) feed the LLM early (see §6.2).

### 4.2 LLM — `src/receptionist/ports/llm.py`

```python
class LLMProvider(Protocol):
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult: ...  # existing
    async def stream_turn(self, req: LLMTurnRequest) -> AsyncIterator[LLMStreamEvent]: ...  # new
```

Where `LLMStreamEvent` is a token/delta or a terminal `LLMTurnResult` (with `tool_calls`). A
**streaming tool call** complicates the loop (the model may decide to call a tool mid-stream);
plan: stream only until a tool call is detected, then fall back to executing tools + a follow-up
`complete_turn`/`stream_turn` (see §6.3).

### 4.3 TTS — `src/receptionist/ports/tts.py`

```python
class TTSProvider(Protocol):
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio: ...  # existing
    def synthesize_stream(self, text: TextStream, voice: VoiceSpec) -> AsyncIterator[AudioChunk]: ...  # new
```

`TextStream` = `AsyncIterator[str]` (sentence chunks). Each `AudioChunk` carries PCM/WAV bytes +
`sample_rate`. Output rate is matched to the call (Exotel 16 kHz PCM16 mono) as early as possible
to avoid a full `resample_pcm16` pass.

## 5. Adapter implementation plan

### 5.1 Streaming STT

| Provider | Endpoint / approach | Notes |
|---|---|---|
| Deepgram | `wss://…/v1/listen` streaming socket | native interim results + endpointing; en-IN model |
| Sarvam | streaming WS endpoint (if available) or **batch + Silero VAD** | current Sarvam adapter is batch-only; LiveKit worker already wraps batch STT with `silero.VAD` (`adapters/voice/livekit/agent.py`) — reuse that pattern |

**TODO/verify:** confirm Sarvam streaming endpoint availability and exact `language_code` values;
otherwise use the Silero-VAD + batch-STT wrapper (correctness-neutral, only adds endpointing).

### 5.2 Streaming LLM

- OpenAI-compatible (aihubmix): `stream=true` on `chat/completions`; parse `delta.content` and
  `delta.tool_calls` (incremental). Keep `tools` in the request for function-calling.
- Gemini: `streamGenerateContent`/`stream=true`; parse `parts[].text` and `functionCall`.
- **Model**: move off the reasoning model to a non-reasoning function-calling model
  (deepseek-chat/v3 or a `-flash`) — decision pending (see `docs/KNOWN_ISSUES.md`).
- The router (`adapters/llm/router.py`) must forward streaming with the same retry/failover
  semantics (retry only before first token; mid-stream failure → fail over to batch path).

### 5.3 Streaming / sentence-chunked TTS

- Sarvam streaming TTS endpoint (if available) or ElevenLabs Flash v2.5 (`stream=true`) / Cartesia
  Sonic — all return first bytes in ~150–250 ms.
- Sentence-chunker: split LLM tokens on sentence boundaries (`.`, `?`, `!`, Hindi `|`/`।`) and
  synthesize each sentence; the first sentence starts synthesizing while the LLM streams the rest.

## 6. Orchestration (turn loop redesign)

Replace the serial `process_turn` with an **async pipeline** (`asyncio.Queue`-connected coroutines):

```
receive loop (VAD) ──▶ STT coroutine ──▶ LLM coroutine ──▶ chunker ──▶ TTS coroutine ──▶ send loop
```

### 6.1 Endpointing (replace 500 ms fixed trailing silence)

- Use the STT/VAD **endpointing** event (or Silero) to detect end-of-speech; remove the fixed
  `silence_ms` timer. Keep the amplitude-VAD as a fallback only.
- Keep the 25 s buffer cap (Sarvam 30 s limit) but apply it at the *streaming* input, not the
  batch buffer.

### 6.2 Interim transcripts → early LLM start

- Feed interim (`is_final=False`) transcripts to the LLM as soon as they appear; if the final
  transcript differs, discard and re-drive (or use only after the first token is cheap enough).
  This hides STT latency behind LLM startup. **Mark OPTIONAL first** — largest win is
  streaming+overlap, not interim.

### 6.3 Tool calls inside a stream

- The tool loop (`conversation/agent.py::run_turn`) currently awaits the full `LLMTurnResult`.
  For streaming: if the model emits a `tool_call`, stop streaming, execute the tool, append the
  tool result to history, and continue with a fresh streaming/`complete_turn` call (reuse the
  existing ≤5-round loop). The guard (`guard_reply`/`guard_tool_result`) still applies on the
  *final* text.

### 6.4 Barge-in

- If the caller starts speaking while the AI is producing audio, cancel/truncate the TTS and LLM
  stream and start the next turn. (Currently turns are queued; barge-in is a follow-on.)

## 7. Transport

- Exotel AgentStream already sends/receives streaming audio over the WebSocket; the send loop must
  emit `media` frames **as each TTS chunk arrives** (chunked `outgoing_media`), not one final blob.
- For the self-host path, LiveKit WebRTC already streams natively.

## 8. Degradation & feature flags

- Every streaming adapter has a **batch fallback** (the existing methods). A per-call/provider
  flag (`STREAMING=on|off`) and per-provider capability check select the path.
- On mid-stream failure: retry budget on the first token only; then fail over to batch; then to the
  fallback LLM provider (existing router semantics).

## 9. Measurement & SLO

- Emit spans/metrics: `ttfa_ms` (time-to-first-audio), `endpointing_ms`, `llm_ttft_ms`,
  `tts_ttfb_ms`, `turn_complete_ms`, plus per-provider. Reuse `telemetry.py` (OTel).
- SLO target: p95 `ttfa_ms ≤ 800`; alert at > 1.2 s.
- Keep the existing `agentstream_*` structured logs, add `agentstream_stream_*` events.

## 10. Implementation phases (each independently shippable)

| Phase | Deliverable | Verification |
|---|---|---|
| P0 | Port streaming methods (STT/LLM/TTS) + `LLMStreamEvent`/`TextStream` types | `mypy --strict`, unit tests |
| P1 | LLM streaming adapter (aihubmix) + swap to fast model | `llm_ttft_ms` < 800; eval regression green |
| P2 | Streaming/sentence TTS adapter | `tts_ttfb_ms` < 300 |
| P3 | Pipeline orchestration (overlap LLM↔TTS, endpointing) | live call `ttfa_ms` ≤ 1 s |
| P4 | Streaming STT + VAD endpointing (drop 500 ms timer) | `endpointing_ms` < 500 |
| P5 | Barge-in, interim-transcript early start (optional), batch fallback flags | manual + synthetic-call monitor |

## 11. Testing

- Unit: chunker sentence-splitting, streaming adapter parsers (respx/respx streaming), router
  stream retry semantics.
- Integration: a stubbed LLM/TTS that emit chunks on a timer → assert the pipeline overlaps
  (TTS first byte precedes LLM completion).
- Eval regression: tool-call accuracy and **zero fabricated confirmations** unchanged (the guard
  must still gate the streamed final text).
- Latency: synthetic-call harness that measures `ttfa_ms` end-to-end (mirrors `scripts/simulate_vapi_call.py`).

## 12. Risks & open questions

- **TODO:** Sarvam streaming STT/TTS endpoint availability and auth — verify before committing to
  Sarvam streaming; ElevenLabs/Cartesia are known-good streaming fallbacks.
- **TODO:** aihubmix model catalog — confirm a fast non-reasoning function-calling model name.
- Streaming tool-call handling adds complexity to `run_turn`; keep the batch path as the safe
  default until streaming is proven.
- Sentence chunking quality for Hindi/Hinglish (use `।` and punctuation) — needs voice QA.

## 13. Out of scope (do not do in this feature)

- Changing domain/scheduling/booking logic or the confirmation guard.
- Replacing the Exotel WebSocket transport with a different protocol (only *how* audio is
  chunked/streamed changes).
- Multi-provider media infra (LiveKit self-host) — separate effort.
