# INTEGRATIONS.md — External Services & APIs

**Rule:** provider SDKs import only inside `adapters/`; canonical types cross the port boundary.
**Never document secret values.** Only environment-variable *names* and endpoints are listed.
Secrets live in `.env` (gitignored) locally and are planned for AWS Secrets Manager in production.

Legend: **ACTIVE** (wired + exercised) · **WIRED** (adapter exists, config present) · **STUB**
(adapter exists, not exercised) · **DESIGN** (architecture only, not built).

## Voice / telephony

| Provider | Status | Config keys (`.env`) | Code |
|---|---|---|---|
| Exotel (AgentStream realtime WS) | **ACTIVE** | `EXOTEL_ACCOUNT_SID`, `EXOTEL_API_KEY`, `EXOTEL_API_TOKEN`, `EXOTEL_SUBDOMAIN`, `EXOTEL_REGION` | `adapters/voice/exotel/agentstream.py`, `api/routes/agentstream.py` |
| Vapi (hosted voice) | WIRED | `VAPI_API_KEY`, `VAPI_BASE_URL`, `VAPI_WEBHOOK_SECRET` | `adapters/voice/vapi.py`, `api/routes/webhooks_vapi.py` |
| LiveKit (self-host voice) | STUB | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | `adapters/voice/livekit/*` |
| Plivo (telephony) | STUB | `PLIVO_AUTH_ID`, `PLIVO_AUTH_TOKEN` | `adapters/telephony/plivo.py` |

- Exotel AgentStream protocol: bidirectional WebSocket, base64 PCM16 JSON frames
  (`start`/`media`/`stop`). Number-to-tenant mapping via `phone_numbers` table.
- Exotel numbers seeded: `+914048956896` and `+914048217451` (provider `exotel`), plus Vapi number `+14423639240`.

## STT / LLM / TTS

| Provider | Status | Config keys | Code |
|---|---|---|---|
| Sarvam STT | **ACTIVE** | `SARVAM_API_KEY`, `SARVAM_STT_MODEL` | `adapters/stt/sarvam.py` |
| Sarvam TTS | **ACTIVE** | `SARVAM_API_KEY`, `SARVAM_TTS_MODEL`, `SARVAM_VOICE` | `adapters/tts/sarvam.py` |
| Deepgram STT | WIRED | `DEEPGRAM_API_KEY`, `DEEPGRAM_MODEL` | `adapters/stt/deepgram.py` |
| ElevenLabs TTS | WIRED | `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL` | `adapters/tts/elevenlabs.py` |
| Gemini LLM | WIRED (fallback) | `GEMINI_API_KEY`, `GEMINI_MODEL` | `adapters/llm/gemini.py` |
| OpenAI-compatible LLM (aihubmix) | **ACTIVE** (primary) | `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL` | `adapters/llm/openai.py` |
| LLM failover router | **ACTIVE** | `LLM_PROVIDER`, `LLM_FALLBACK_PROVIDER`, `LLM_TIMEOUT_SECONDS` | `adapters/llm/router.py` |

- aihubmix base URL: `https://aihubmix.com/v1`, model `deep-deepseek-v4-pro` (OpenAI
  `chat/completions` protocol; returns `reasoning_content` + optional `tool_calls`).
- Sarvam STT endpoint `https://api.sarvam.ai/speech-to-text`; TTS `https://api.sarvam.ai/text-to-speech`.
  Sarvam STT caps input at **30 s** (see INC-5).
- Gemini endpoint `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`.

## Messaging / calendar / billing / storage / identity

| Provider | Status | Config keys | Code |
|---|---|---|---|
| WhatsApp Cloud API | WIRED | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_TEMPLATE_NAME`, `WHATSAPP_TEMPLATE_LANG` | `adapters/messaging/whatsapp_cloud.py` |
| Mock WhatsApp | **ACTIVE** (default) | `MESSAGING_PROVIDER=mock` | `adapters/messaging/mock_whatsapp.py` |
| SES email | STUB | `SES_FROM_EMAIL`, `AWS_REGION` | `adapters/messaging/ses.py` |
| Google Calendar | STUB | `CALENDAR_TOKEN_<REF>` | `adapters/calendar/google_calendar.py` |
| Microsoft Graph | STUB | `CALENDAR_TOKEN_<REF>` | `adapters/calendar/microsoft_graph.py` |
| Internal calendar | **ACTIVE** (default) | — | `adapters/calendar/internal.py` |
| Razorpay | STUB | `RAZORPAY_WEBHOOK_SECRET` | `adapters/billing/razorpay.py`, `api/routes/webhooks_razorpay.py` |
| S3 (+KMS) | STUB | `AWS_REGION`, `RECORDINGS_BUCKET` | `adapters/storage/s3.py` |
| OIDC IdP (Cognito/JWKS) | WIRED | `JWT_ISSUER`, `JWT_AUDIENCE`, `JWT_JWKS_URI` | `adapters/identity/jwt_jwks.py` |
| OpenTelemetry | WIRED | `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` | `telemetry.py` |

## Local dev tunnel

- `ngrok http 8000` exposes the API (public URL `https://salute-smudgy-ensnare.ngrok-free.dev`
  observed at session time) so Exotel can reach `/agentstream` (VERIFIED).
