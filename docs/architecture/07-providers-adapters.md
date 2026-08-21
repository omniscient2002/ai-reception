# 16. Provider Abstractions · 17. Adapters · 18–23. Per-Layer Design
(Telephony · STT · LLM · TTS · Calendar · Messaging)

**Rule zero:** canonical types only. No provider SDK type ever crosses a port boundary.
Adapters translate provider payloads → canonical models at the edge and validate with
Pydantic. `mypy --strict` + `import-linter` enforce it.

---

## 16. Canonical contracts (ports)

```python
# ports/voice.py
from typing import Protocol, AsyncIterator
from .canonical import *

class VoiceProvider(Protocol):
    """Owns the realtime call: media, STT/LLM/TTS orchestration or passthrough."""
    async def provision_assistant(self, spec: AssistantSpec) -> AssistantRef: ...
    async def update_assistant(self, ref: AssistantRef, spec: AssistantSpec) -> None: ...
    async def get_call(self, ref: ProviderCallRef) -> CanonicalCall: ...
    async def end_call(self, ref: ProviderCallRef) -> None: ...
    async def transfer_call(self, ref: ProviderCallRef, dest_e164: str,
                            context: HandoffContext) -> TransferResult: ...
    def verify_webhook(self, headers: dict, raw_body: bytes) -> VerifiedWebhook: ...
    def normalize_event(self, raw: bytes) -> CanonicalCallEvent: ...   # raises on unknown

class TelephonyProvider(Protocol):
    """PSTN numbers, call legs, transfers, fallback audio routes."""
    async def purchase_number(self, area: str, kind: NumberKind) -> NumberRef: ...
    async def set_route(self, number: NumberRef, route: CallRoute) -> None: ...
    async def transfer(self, leg: CallLegRef, dest_e164: str) -> None: ...
    async def play_audio(self, leg: CallLegRef, audio: AudioRef) -> None: ...
    def verify_webhook(self, headers: dict, raw_body: bytes) -> VerifiedWebhook: ...

class STTProvider(Protocol):
    async def transcribe_stream(self, audio: AsyncIterator[AudioChunk],
                                cfg: TranscribeConfig) -> AsyncIterator[Transcript]: ...
    # cfg: languages=["en-IN","hi"], model hints, endpointing_ms, profanity_filter=False

class LLMProvider(Protocol):
    async def complete_turn(self, req: LLMTurnRequest) -> LLMTurnResult: ...
    # req: system_policy, state_directive, tools[JSONSchema], history, caller_turn
    # result: reply_text | tool_call(name, args_json) + usage(tokens, latency_ms)
    # Must support: tool calling, streaming, JSON-strict mode, max latency SLA config

class TTSProvider(Protocol):
    def synthesize_stream(self, text: TextStream, voice: VoiceSpec
                          ) -> AsyncIterator[AudioChunk]: ...
    # VoiceSpec: provider-agnostic {language, gender, style, speed}

class CalendarProvider(Protocol):
    async def list_busy(self, conn: CalendarConn, window: TimeWindow
                        ) -> list[BusyBlock]: ...
    async def create_event(self, conn: CalendarConn, ev: CanonicalEvent) -> ExternalId: ...
    async def update_event(self, conn: CalendarConn, ext_id: ExternalId,
                           ev: CanonicalEvent) -> None: ...
    async def delete_event(self, conn: CalendarConn, ext_id: ExternalId) -> None: ...
    async def watch(self, conn: CalendarConn) -> WatchRef: ...          # push channel
    async def refresh_oauth(self, conn: CalendarConn) -> TokenRef: ...

class MessagingProvider(Protocol):
    async def send(self, msg: CanonicalMessage) -> ProviderMessageRef: ...
    # CanonicalMessage: channel, tenant-resolved recipient, template+params | text,
    #   idempotency_key (passed to provider where supported, else enforced by us)
    def verify_webhook(...) -> VerifiedWebhook: ...
    def normalize_status(self, raw: bytes) -> CanonicalMessageStatus: ...

class PaymentProvider(Protocol):
    async def create_subscription(self, plan: PlanRef, cust: CustomerRef) -> SubRef: ...
    async def cancel_subscription(self, sub: SubRef) -> None: ...
    def verify_webhook(...) -> VerifiedWebhook: ...
    def normalize_event(self, raw: bytes) -> CanonicalPaymentEvent: ...

class StorageProvider(Protocol):
    async def put(self, key: ObjectKey, data: bytes|Stream, *, kms: bool) -> None: ...
    async def signed_url(self, key: ObjectKey, ttl_seconds: int) -> str: ...
    async def delete_prefix(self, prefix: ObjectKey) -> None: ...      # GDPR/DPDP erasure
```

Every port method has: **timeout budget**, typed `ProviderError` taxonomy
(`Timeout/RateLimited/Unauthorized/InvalidResponse/Unavailable`), and is wrapped by a
generic resilience decorator (timeout → retry-if-idempotent → circuit breaker → metric).

---

## 17. Adapter roster

| Port | Adapters (day 1 → later) |
|---|---|
| Voice | `VapiVoiceAdapter` → `LiveKitVoiceAdapter` (self-host), `PipecatAdapter` |
| Telephony | `ExotelAdapter`, `PlivoAdapter` (backup) → `TwilioAdapter` (intl only), direct SIP |
| STT | `DeepgramAdapter` → `SarvamSTTAdapter` (hi/regional), `GoogleChirpAdapter` |
| LLM | `GeminiAdapter`, `OpenAIAdapter` (fallback) → `AnthropicAdapter`, `VLLMAdapter` (OpenAI-compatible self-host) |
| TTS | `SarvamTTSAdapter` (Bulbul) and/or `ElevenLabsAdapter` → `CartesiaAdapter` |
| Calendar | `GoogleCalendarAdapter`, `MicrosoftCalendarAdapter`, `InternalCalendarAdapter` (no-op sync, scheduler only) |
| Messaging | `WhatsAppCloudAPIAdapter`, `SESAdapter`, `MSG91Adapter`/`TwilioSMSAdapter` |
| Payment | `RazorpayAdapter` → `StripeAdapter` (intl, much later) |
| Storage | `S3StorageAdapter` (GCS adapter only if we ever multi-cloud) |

Adapters are **contract-tested** (see `13`): the same test suite runs against every
adapter of a port using recorded fixtures (VCR.py) + provider sandboxes nightly. A new
provider is "done" when it passes the port contract suite — that is the anti-lockin
machine.

---

## 18. Telephony (India-first)

**Choice: Exotel primary, Plivo backup, Twilio international-only.**
Why not Twilio for India: per-minute and number costs are higher, Indian number
availability/porting is better with domestic carriers, and TRAI/DLT compliance workflows
are native to Indian providers. Tradeoff: Exotel's API is less elegant — contained by the
adapter.

Design points:
- **Numbers:** one `phone_numbers` row per rented number; number→tenant is *our* table
  (porting away = update provider config + re-point SIP, zero data migration).
- **Routing:** number → voice provider SIP URI primary; fallback route = provider-hosted
  audio (apology + voicemail) configured *at the telephony layer* so a Vapi outage still
  answers calls.
- **Transfers:** warm-transfer via Exotel `Connect`/`Dial` verbs; our `transfer_call`
  passes `HandoffContext` (summary, customer, appointment) — context also pushed to the
  clinic dashboard simultaneously so the human sees it before picking up.
- **Regulatory:** transactional-call use only (receptionist answering inbound = clean);
  no telemarketing. DLT applies to SMS (templates registered) not voice inbound. Call
  recording announcement per `10-privacy-dpdp.md`.

## 19. STT

**Choice: Deepgram Nova-3 (en-IN) primary; Sarvam Saarika for Hindi/regional-heavy
tenants; Google Chirp as fallback.**
- Streaming with VAD endpointing (`endpointing_ms` tuned: ~300 ms English, ~500 ms
  Hindi — Hindi speakers pause longer mid-sentence; measured, not guessed).
- Code-mixed en/hi: Deepgram multi-language mode; per-tenant `languages[]` from agent
  config. Low-confidence + language-mismatch counters feed the clarification policy.
- Keyterm prompting (clinic name, doctor names, service names) injected per tenant —
  big accuracy win for proper nouns in Indian names.
- **Measured, not assumed:** `stt_latency_ms`, `stt_confidence`, WER sampled against
  human-labeled clips in the eval harness (`13`) per provider per language.

## 20. LLM

**Choice: Gemini 2.5 Flash primary (latency + cost + Hinglish strength, 1M context makes
FAQ/policy injection trivial); OpenAI GPT-4.1-mini hot fallback; Anthropic Haiku
evaluated quarterly; vLLM self-host only when the ledger proves self-host TCO wins.**
- Router: primary→fallback on `Timeout/RateLimited/Unavailable` with 2 s hedge timer;
  per-tenant model override (enterprise later); **tool-schema compatibility is part of
  the port contract** so models are interchangeable in the tool loop.
- Guardrails at this layer: max output tokens, stop sequences, JSON-strict for tool
  args, per-call turn cap, per-tenant daily token budget (billing protection).
- All calls metered into `usage_records` with per-model unit-cost snapshot.

## 21. TTS

**Choice: Sarvam Bulbul v2 (natural Hindi + Indic, India residency, priced for India) as
default Indian-language voice; ElevenLabs Flash v2.5 as premium/English voice; Cartesia
Sonic as low-latency/self-hostable fallback.**
- Streaming sentence-chunked synthesis; per-tenant `VoiceSpec` (language/gender/speed);
  phoneme/pronunciation dictionary for clinic + doctor names (Indian names are
  routinely mangled — this is a product-quality detail competitors miss).
- Fallback chain configured on the voice provider (Vapi supports fallback voices) and in
  our Mode-B engine.

## 22. Calendar

**Choice: Google Calendar + Microsoft Graph adapters; `InternalCalendarAdapter` for
clinics with no external calendar. Internal scheduler stays source of truth.**
- OAuth2 with offline refresh tokens in Secrets Manager (`integrations.secret_ref`);
  scopes minimal (`calendar.events` only).
- Push channels/watch → webhook → refresh busy-block cache (5-min TTL fallback poll).
- Busy blocks only *block* bookings when `conflict_mode=ENFORCED` (see `04`).
- All writes guarded by `external_resource_mappings` (idempotent create/update).

## 23. WhatsApp / Messaging

**Choice: WhatsApp Business Cloud API direct (Meta) primary — cheapest, least lock-in;
Gupshup as BSP alternative if ops tooling is needed; MSG91/Twilio for SMS fallback;
SES for email.**
- Templates (appointment confirmation etc.) are registered per locale (en, hi) and
  versioned in our repo; rendered server-side — the LLM never writes message bodies
  freehand for transactional messages.
- Utility-template category for pricing discipline; delivery status webhooks feed
  `messages.status` with monotonic rank updates.
- Quiet-hours policy (transactional service messages exempt from marketing rules, but we
  still avoid 21:00–09:00 non-urgent sends — queued for morning).
- SMS fallback when WA number not on WhatsApp (detection via failed-template error code)
  → DLT-registered transactional SMS templates.
