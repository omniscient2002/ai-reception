from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: Literal["dev", "test", "prod"] = "dev"
    app_secret: SecretStr
    log_level: str = "INFO"
    ist_tz: str = "Asia/Kolkata"

    database_url: str
    database_rls_url: str | None = None
    app_user_password: SecretStr = SecretStr("app_user_dev_only")
    admin_api_seed_key: str | None = None
    redis_url: str

    vapi_webhook_secret: SecretStr

    admin_rate_limit_per_minute: int = 60
    webhook_rate_limit_per_minute: int = 300

    booking_min_notice_minutes: int = 120
    booking_max_advance_days: int = 30
    cancellation_window_minutes: int = 240
    slot_granularity_minutes: int = 15
    # Voice calls commonly take several minutes between offer and confirmation.
    slot_hold_ttl_seconds: int = 600

    messaging_provider: Literal["mock", "whatsapp_cloud"] = "mock"
    whatsapp_access_token: SecretStr | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_template_name: str = "appointment_confirmation"
    whatsapp_template_lang: str = "en"

    vapi_api_key: SecretStr | None = None
    vapi_base_url: str = "https://api.vapi.ai"
    public_base_url: str | None = None

    # Observability (doc 11): OTLP endpoint unset -> telemetry no-ops safely.
    otel_exporter_otlp_endpoint: str | None = None
    otel_service_name: str = "receptionist"

    # Dashboard identity plane (doc 09 §25): any OIDC issuer (Cognito/Auth0/
    # Clerk). All three unset -> JWT plane disabled, API keys only.
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    jwt_jwks_uri: str | None = None

    # Payments (doc §24): Razorpay webhook verification secret.
    razorpay_webhook_secret: SecretStr | None = None

    # --- LLM (doc §19) ---
    llm_provider: Literal["gemini", "openai", "groq"] | None = None
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.6-flash"
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-20b"
    llm_fallback_provider: Literal["gemini", "openai", "groq"] | None = None
    llm_timeout_seconds: float = 15.0

    # --- STT (doc §20) ---
    stt_provider: Literal["deepgram", "deepgram-streaming", "sarvam", "sarvam-realtime"] | None = None
    deepgram_api_key: SecretStr | None = None
    deepgram_model: str = "nova-3"
    sarvam_api_key: SecretStr | None = None
    sarvam_stt_model: str = "saarika:v2.5"

    # --- TTS (doc §21) ---
    tts_provider: Literal["sarvam", "elevenlabs", "cartesia"] | None = None
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_voice: str = "ishita"
    elevenlabs_api_key: SecretStr | None = None
    elevenlabs_voice_id: str | None = None
    elevenlabs_model: str = "eleven_flash_v2_5"
    cartesia_api_key: SecretStr | None = None
    cartesia_model: str = "sonic-3"
    cartesia_voice_id: str = "c2ad7092-0447-47ea-948b-61fbb6faf153"
    cartesia_language: str = "en"

    # --- Telephony (doc §18) ---
    telephony_provider: Literal["exotel", "plivo"] | None = None
    exotel_account_sid: str | None = None
    exotel_api_key: SecretStr | None = None
    exotel_api_token: SecretStr | None = None
    exotel_subdomain: str = "api.exotel.com"
    exotel_region: str = "singapore"
    plivo_auth_id: str | None = None
    plivo_auth_token: SecretStr | None = None
    # Shared secret for the Exotel AgentStream WebSocket: Exotel opens
    # wss://<host>/agentstream?token=<value>. Unset -> the endpoint fails closed.
    agentstream_token: SecretStr | None = None

    # --- Storage / email (doc §22/§23) ---
    storage_provider: Literal["s3"] | None = None
    aws_region: str = "ap-south-1"
    recordings_bucket: str | None = None
    email_provider: Literal["ses"] | None = None
    ses_from_email: str | None = None

    # --- AgentStream voice language (livekit cluster removed; doc §5-6) ---
    livekit_language: str = "en-IN"

    # --- AgentStream turn-taking (tuned for conversational booking) ---
    voice_silence_ms: int = 700          # conservative trailing-silence floor before end-of-turn
    voice_adaptive_floor_ms: float = 400.0  # early end-of-turn (sentence-complete interim) floor

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
