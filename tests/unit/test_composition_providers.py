from types import SimpleNamespace

from pydantic import SecretStr

from receptionist.adapters.llm.gemini import GeminiAdapter
from receptionist.adapters.llm.openai import OpenAIAdapter
from receptionist.adapters.llm.router import LlmRouter
from receptionist.adapters.stt.deepgram import DeepgramAdapter
from receptionist.adapters.telephony.exotel import ExotelAdapter
from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.composition import (
    build_agent,
    build_llm_provider,
    build_stt_provider,
    build_telephony_provider,
    build_tts_provider,
)


def _settings(**overrides: object) -> SimpleNamespace:
    base = dict(
        llm_provider=None, gemini_api_key=None, gemini_model="gemini-3.6-flash",
        openai_api_key=None, openai_model="gpt-4.1-mini",
        openai_base_url="https://api.openai.com/v1",
        llm_fallback_provider=None, llm_timeout_seconds=15.0,
        stt_provider=None, deepgram_api_key=None, deepgram_model="nova-3",
        sarvam_api_key=None, sarvam_stt_model="saarika:v2",
        tts_provider=None, sarvam_tts_model="bulbul:v1", sarvam_voice="meera",
        elevenlabs_api_key=None, elevenlabs_voice_id=None, elevenlabs_model="e",
        telephony_provider=None, exotel_account_sid=None, exotel_api_key=None,
        exotel_api_token=None, exotel_subdomain="api.exotel.com", exotel_region="singapore",
        plivo_auth_id=None, plivo_auth_token=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_llm_unconfigured_returns_none():
    assert build_llm_provider(_settings()) is None


def test_llm_gemini_configured_returns_adapter():
    provider = build_llm_provider(_settings(llm_provider="gemini", gemini_api_key=SecretStr("k")))
    assert isinstance(provider, GeminiAdapter)


def test_llm_router_built_with_fallback():
    provider = build_llm_provider(_settings(
        llm_provider="gemini", gemini_api_key=SecretStr("k"),
        llm_fallback_provider="openai", openai_api_key=SecretStr("k2"),
    ))
    assert isinstance(provider, LlmRouter)
    assert isinstance(provider._primary, GeminiAdapter)
    assert isinstance(provider._fallback, OpenAIAdapter)


def test_stt_and_tts_and_telephony_wiring():
    assert isinstance(build_stt_provider(_settings(stt_provider="deepgram", deepgram_api_key=SecretStr("k"))), DeepgramAdapter)
    assert isinstance(build_tts_provider(_settings(tts_provider="sarvam", sarvam_api_key=SecretStr("k"))), SarvamTTSAdapter)
    assert isinstance(build_telephony_provider(_settings(
        telephony_provider="exotel", exotel_account_sid="sid", exotel_api_token=SecretStr("tok"),
    )), ExotelAdapter)


def test_providers_absent_when_credentials_missing():
    # Provider selected but key absent -> must NOT construct (fail closed).
    assert build_stt_provider(_settings(stt_provider="deepgram", deepgram_api_key=None)) is None
    assert build_tts_provider(_settings(tts_provider="sarvam", sarvam_api_key=None)) is None
    assert build_telephony_provider(_settings(telephony_provider="exotel", exotel_account_sid=None)) is None


def test_agent_built_when_llm_configured():
    from receptionist.conversation.agent import ConversationAgent

    agent = build_agent(_settings(llm_provider="gemini", gemini_api_key=SecretStr("k")))
    assert isinstance(agent, ConversationAgent)


def test_agent_none_when_no_llm():
    assert build_agent(_settings()) is None
