# 50. Provider Migration Plans · 51. Vendor Lock-in Analysis

---

## 50. Provider Migration (playbooks)

All migrations share the same machinery: adapter exists → passes port contract suite →
per-tenant `integrations.config.provider` flag → shadow/canary → cutover → rollback by
flag. **No domain/application code changes, ever.** That's the payoff of ports.

### 50.1 Vapi → LiveKit (voice runtime) — the big one
- **Code:** new `LiveKitVoiceAdapter` + Mode-B conversation loop wiring (already
  architected, `02` §6.1); policy compiler gains a LiveKit target.
- **Data:** none (calls/conversations/appointments are ours). `phone_numbers.voice_assistant_ref`
  repointed per tenant. Vapi-side assistant config was compiled-from-our-DB, so nothing
  valuable dies with Vapi.
- **Gradual:** shadow mode — LiveKit stack processes 5% of *test-number* calls;
  eval gates (turn latency, completion rate) → 1 tenant canary → 10% tenants → 100%.
  Rollback = flag flip (numbers route by provider config).
- **Risk:** media-path ownership adds ops burden (SFU scaling, recording pipeline) —
  that cost is the reason this migration waits for economic justification.

### 50.2 Gemini → OpenAI
- **Code:** `OpenAIAdapter` exists day 1 as fallback; tool schemas are canonical JSON
  Schema (verify OpenAI strict-mode parity in contract tests).
- **Data:** none. Per-call `model_used` already recorded → before/after eval compare.
- **Gradual:** LLM router weights (10/50/100%) + auto-rollback on eval/metric
  regression (hallucination rate, tool-arg correctness, p95 first-token).

### 50.3 Gemini → self-hosted (vLLM, OpenAI-compatible)
- **Code:** `VLLMAdapter` reuses the OpenAI-compatible client; deploy vLLM service
  (reserved GPU nodes); eval suite gates quality per language — Indic quality is the
  risk, mitigate with fine-tune on our (consented, anonymized) transcript corpus.
- **Gradual:** fallback-first (shadow scoring), then canary tenants, then default.

### 50.4 Deepgram → alternate STT (Sarvam/Google)
- Per-tenant `stt_provider` flag; keyterm lists exported per provider format by adapter;
  WER measured on labeled clips before switch (eval harness §38).

### 50.5 ElevenLabs/Sarvam → alternate TTS
- `VoiceSpec` mapping table per provider; pronunciation dictionary portable (SSML/IPA);
  A/B on naturalness scorer + time-to-first-byte; per-tenant flag.

### 50.6 Exotel → alternate telephony
- **The sensitive one: numbers.** Keep numbers portable: prefer provider where we own
  the number relationship (or port-in documented); run parallel providers — new numbers
  on new provider, port old numbers in maintenance windows; `phone_numbers` row update
  = cutover. Call-recording CDRs are already mirrored into our storage.

### 50.7 Google Calendar → Microsoft Calendar
- Both adapters exist; `calendar_connections.provider` per doctor; OAuth flow per
  tenant; busy-block semantics normalized by adapter (all-day events, transparency);
  `external_resource_mappings` re-created on reconnect; reconciliation job verifies
  parity post-migration.

---

## 51. Vendor Lock-in Analysis

Score = remaining switching cost **after** our abstractions (1 = trivial, 10 = rewrite).

| Provider | What we depend on | Abstracted behind | Proprietary state they hold | Our state instead | Migration risk | Score |
|---|---|---|---|---|---|---|
| **Vapi** | realtime orchestration, webhook shape, assistant config | `VoiceProvider` + policy compiler | assistant configs (re-renderable), call logs (we mirror) | conversations, calls, policy, tools | media-path rebuild for Mode B | **6** — biggest remaining cost; mitigated by Mode-B design existing from day 1 |
| **Gemini** | tool-calling semantics, latency profile | `LLMProvider` + canonical tool schema | none material | prompts/policy, eval datasets | model behavior drift → eval gates catch | **2** |
| **Deepgram** | streaming STT protocol | `STTProvider` | none | keyterm lists, WER datasets | quality variance per language | **2** |
| **ElevenLabs/Sarvam** | voice quality persona | `TTSProvider` + VoiceSpec | voice clones if we ever clone (don't, for brand voices use stock) | VoiceSpec, pronunciation dict | brand-voice consistency | **2–3** |
| **Exotel** | PSTN numbers, SIP routing, DLT-adjacent processes | `TelephonyProvider` | number ownership relationship, call legs | number→tenant mapping, CDRs | **number porting lead time (weeks)** — plan parallel-running | **5** — regulatory/timing, not code |
| **Google Calendar** | OAuth grants, watch channels | `CalendarProvider` + mappings | event copies (we can delete/recreate) | appointments (canonical), sync state | token revocation waves during cutover | **2** |
| **WhatsApp (Meta)** | WABA, templates, quality rating | `MessagingProvider` | template approvals, phone-number quality rating, display name | message records, template source (in repo) | template re-approval delay; quality-rating reset | **4** — BSP migration is bureaucratic, not technical |
| **Razorpay** | subscriptions, tokens (card/UPI mandates) | `PaymentProvider` + ledger | **payment method tokens are NOT portable** | subscriptions mirror, invoices, usage ledger | re-collection of mandates on switch (customer friction) | **5** — avoid switching unless forced; abstraction caps code cost, not mandate cost |
| **AWS** | ECS/RDS/S3/KMS/SM shape | Terraform + adapters (S3 behind `StorageProvider`) | nothing proprietary in data model | all data portable (Postgres, S3 objects) | re-platforming effort weeks, not redesign | **3** — acceptable; no AWS-only logic in code |

**Lock-in philosophy:** we accept *operational* lock-in where switching is bureaucratic
(telephony numbers, payment mandates) because code can't fix that; we refuse
*architectural* lock-in where switching is a rewrite (voice runtime, LLM) because code
can. The numbers above are re-scored quarterly as part of architecture review.
