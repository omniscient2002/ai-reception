"""LiveKit voice agent: Sarvam STT -> Gemini LLM -> Sarvam TTS (doc §5-6).

The fully-owned, multilingual conversation pipeline. Sarvam STT is batch-only,
so it's wrapped in a StreamAdapter with a Silero VAD to provide turn detection.
"""
from livekit.agents import stt, voice
from livekit.plugins import silero

from receptionist.adapters.voice.livekit.gemini_llm import GeminiLLM
from receptionist.adapters.voice.livekit.sarvam_stt import SarvamSTT
from receptionist.adapters.voice.livekit.sarvam_tts import SarvamTTS
from receptionist.config import Settings
from receptionist.ports.llm import LLMProvider


def build_voice_agent(*, settings: Settings, llm_provider: LLMProvider,
                      system_prompt: str, language: str = "en-IN") -> voice.Agent:
    sar_key = settings.sarvam_api_key.get_secret_value() if settings.sarvam_api_key else ""

    batch_stt = SarvamSTT(api_key=sar_key, language=language, model=settings.sarvam_stt_model)
    streaming_stt = stt.StreamAdapter(stt=batch_stt, vad=silero.VAD.load())

    return voice.Agent(
        instructions=system_prompt,
        stt=streaming_stt,
        llm=GeminiLLM(provider=llm_provider),
        tts=SarvamTTS(api_key=sar_key, language=language, model=settings.sarvam_tts_model,
                      voice=settings.sarvam_voice),
    )
