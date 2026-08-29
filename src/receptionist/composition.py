import os
from typing import Any, Protocol

import structlog

from receptionist.adapters.calendar.google_calendar import GoogleCalendarAdapter
from receptionist.adapters.calendar.internal import InternalCalendarAdapter
from receptionist.adapters.calendar.microsoft_graph import MicrosoftGraphAdapter
from receptionist.adapters.identity.jwt_jwks import JwksIdentityProvider
from receptionist.adapters.llm.gemini import GeminiAdapter
from receptionist.adapters.llm.openai import OpenAIAdapter
from receptionist.adapters.llm.router import LlmRouter
from receptionist.adapters.messaging.mock_whatsapp import MockWhatsAppAdapter
from receptionist.adapters.messaging.ses import SESEmailAdapter
from receptionist.adapters.messaging.whatsapp_cloud import WhatsAppCloudAdapter
from receptionist.adapters.storage.s3 import S3StorageAdapter
from receptionist.adapters.stt.deepgram import DeepgramAdapter
from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
from receptionist.adapters.telephony.exotel import ExotelAdapter
from receptionist.adapters.telephony.plivo import PlivoAdapter
from receptionist.adapters.tts.elevenlabs import ElevenLabsAdapter
from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.conversation.agent import ConversationAgent
from receptionist.ports.calendar import CalendarProvider
from receptionist.ports.canonical import PermanentError
from receptionist.ports.email import EmailProvider
from receptionist.ports.identity import IdentityProvider
from receptionist.ports.llm import LLMProvider
from receptionist.ports.messaging import MessagingProvider
from receptionist.ports.storage import StorageProvider
from receptionist.ports.stt import STTProvider
from receptionist.ports.telephony import TelephonyProvider
from receptionist.ports.tts import TTSProvider

logger = structlog.get_logger(__name__)

def build_messaging_provider(settings: Any) -> MessagingProvider:
    if settings.messaging_provider == "whatsapp_cloud" and settings.whatsapp_access_token and settings.whatsapp_phone_number_id:
        return WhatsAppCloudAdapter(token=settings.whatsapp_access_token.get_secret_value(), phone_number_id=settings.whatsapp_phone_number_id)
    else:
        if settings.messaging_provider == "whatsapp_cloud":
            logger.warning("WhatsApp config missing, falling back to mock provider")
        return MockWhatsAppAdapter()


def build_identity_provider(settings: Any) -> IdentityProvider | None:
    if settings.jwt_issuer and settings.jwt_audience and settings.jwt_jwks_uri:
        return JwksIdentityProvider(
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            jwks_uri=settings.jwt_jwks_uri,
        )
    return None


def _build_single_llm(settings: Any, provider: str | None) -> LLMProvider | None:
    if provider == "gemini" and settings.gemini_api_key:
        return GeminiAdapter(
            api_key=settings.gemini_api_key.get_secret_value(), model=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
        )
    if provider == "openai" and settings.openai_api_key:
        return OpenAIAdapter(
            api_key=settings.openai_api_key.get_secret_value(), model=settings.openai_model,
            base_url=settings.openai_base_url, timeout_seconds=settings.llm_timeout_seconds,
        )
    if provider == "groq" and settings.groq_api_key:
        return OpenAIAdapter(
            api_key=settings.groq_api_key.get_secret_value(), model=settings.groq_model,
            base_url="https://api.groq.com/openai/v1", timeout_seconds=settings.llm_timeout_seconds,
        )
    return None


def build_llm_provider(settings: Any) -> LLMProvider | None:
    primary = _build_single_llm(settings, settings.llm_provider)
    if primary is None:
        return None
    fallback_provider = settings.llm_fallback_provider
    if fallback_provider and fallback_provider != settings.llm_provider:
        fallback = _build_single_llm(settings, fallback_provider)
        return LlmRouter(primary, fallback)
    return primary


def build_agent(settings: Any) -> ConversationAgent | None:
    llm = build_llm_provider(settings)
    if llm is None:
        return None
    return ConversationAgent(llm)


def build_stt_provider(settings: Any) -> STTProvider | None:
    if settings.stt_provider == "deepgram" and settings.deepgram_api_key:
        return DeepgramAdapter(api_key=settings.deepgram_api_key.get_secret_value(), model=settings.deepgram_model)
    if settings.stt_provider == "deepgram-streaming" and settings.deepgram_api_key:
        from receptionist.adapters.stt.deepgram_streaming import DeepgramStreamingAdapter

        return DeepgramStreamingAdapter(api_key=settings.deepgram_api_key.get_secret_value(), model=settings.deepgram_model)
    if settings.stt_provider == "sarvam" and settings.sarvam_api_key:
        return SarvamSTTAdapter(api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_stt_model)
    if settings.stt_provider == "sarvam-realtime" and settings.sarvam_api_key:
        from receptionist.adapters.stt.sarvam_realtime import SarvamRealtimeAdapter

        return SarvamRealtimeAdapter(api_key=settings.sarvam_api_key.get_secret_value())
    return None


def build_stt_fallback_provider(settings: Any) -> STTProvider | None:
    """Batch fallback for the streaming-STT tail: Sarvam batch is the fastest and
    most accurate one-shot transcriber (see `scripts/benchmark_stt_tail.py`)."""
    if settings.stt_provider == "sarvam":
        return None  # already batch-primary
    if settings.sarvam_api_key:
        return SarvamSTTAdapter(
            api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_stt_model,
        )
    return None


def build_tts_provider(settings: Any) -> TTSProvider | None:
    if settings.tts_provider == "sarvam" and settings.sarvam_api_key:
        return SarvamTTSAdapter(
            api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_tts_model,
            voice=settings.sarvam_voice,
        )
    if settings.tts_provider == "elevenlabs" and settings.elevenlabs_api_key and settings.elevenlabs_voice_id:
        return ElevenLabsAdapter(
            api_key=settings.elevenlabs_api_key.get_secret_value(),
            voice_id=settings.elevenlabs_voice_id, model=settings.elevenlabs_model,
        )
    if settings.tts_provider == "cartesia" and settings.cartesia_api_key:
        from receptionist.adapters.tts.cartesia import CartesiaTTSAdapter

        return CartesiaTTSAdapter(
            api_key=settings.cartesia_api_key.get_secret_value(),
            model=settings.cartesia_model, voice_id=settings.cartesia_voice_id,
            language=settings.cartesia_language,
        )
    return None


def build_telephony_provider(settings: Any) -> TelephonyProvider | None:
    if settings.telephony_provider == "exotel" and settings.exotel_account_sid and settings.exotel_api_token:
        return ExotelAdapter(
            account_sid=settings.exotel_account_sid,
            api_key=(settings.exotel_api_key.get_secret_value() if settings.exotel_api_key else settings.exotel_account_sid),
            api_token=settings.exotel_api_token.get_secret_value(),
            subdomain=settings.exotel_subdomain,
        )
    if settings.telephony_provider == "plivo" and settings.plivo_auth_id and settings.plivo_auth_token:
        return PlivoAdapter(
            auth_id=settings.plivo_auth_id,
            auth_token=settings.plivo_auth_token.get_secret_value(),
        )
    return None


def build_storage_provider(settings: Any) -> StorageProvider | None:
    if settings.storage_provider == "s3" and settings.recordings_bucket:
        return S3StorageAdapter(region=settings.aws_region, bucket=settings.recordings_bucket)
    return None


def build_email_provider(settings: Any) -> EmailProvider | None:
    if settings.email_provider == "ses" and settings.ses_from_email:
        return SESEmailAdapter(region=settings.aws_region, from_email=settings.ses_from_email)
    return None


def build_calendar_provider(connection: Any, *, access_token: str | None = None) -> CalendarProvider:
    if connection.provider == "google":
        return GoogleCalendarAdapter(access_token=access_token or "")
    if connection.provider == "microsoft":
        return MicrosoftGraphAdapter(access_token=access_token or "")
    return InternalCalendarAdapter()


class CalendarCredentialResolver(Protocol):
    async def resolve(self, connection: Any) -> str:
        ...


class EnvCalendarCredentialResolver:
    """Prototype resolver: connection.credential carries {"token_ref": NAME},
    and the OAuth token is read from CALENDAR_TOKEN_<NAME>. In production this
    becomes a Secrets Manager lookup keyed by the same ref."""

    async def resolve(self, connection: Any) -> str:
        token_ref = (connection.credential or {}).get("token_ref")
        if not token_ref:
            raise PermanentError("calendar connection missing token_ref")
        token = os.environ.get(f"CALENDAR_TOKEN_{token_ref}")
        if not token:
            raise PermanentError(f"calendar token not configured for {token_ref}")
        return token


credential_resolver: CalendarCredentialResolver = EnvCalendarCredentialResolver()
