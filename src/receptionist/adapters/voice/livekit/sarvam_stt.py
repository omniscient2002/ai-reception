"""LiveKit STT plugin backed by Sarvam Saarika (batch).

Implements the batch contract `_recognize_impl`; LiveKit wraps it into a
streaming STT via StreamAdapter + VAD. Sarvam's batch endpoint takes a WAV
multipart `file` + model/language.
"""
from livekit.agents import APIConnectOptions, stt, utils
from livekit.agents.language import LanguageCode

from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
from receptionist.adapters.voice.livekit._audio import pcm_to_wav
from receptionist.ports.canonical import TranscribeConfig


class SarvamSTT(stt.STT):
    def __init__(self, *, api_key: str, language: str = "en-IN",
                 model: str = "saarika:v2.5") -> None:
        super().__init__(
            capabilities=stt.STTCapabilities(streaming=False, interim_results=False)
        )
        self._adapter = SarvamSTTAdapter(api_key=api_key, model=model)
        self._language = language

    async def _recognize_impl(
        self,
        buffer: utils.AudioBuffer,
        *,
        language: str | None = None,
        conn_options: APIConnectOptions = APIConnectOptions(),
    ) -> stt.SpeechEvent:
        from livekit import rtc

        frames = buffer if isinstance(buffer, list) else [buffer]
        if not frames:
            return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT, alternatives=[])

        sample_rate = frames[0].sample_rate
        num_channels = frames[0].num_channels
        pcm = b"".join(f.data for f in frames if isinstance(f, rtc.AudioFrame))
        wav = pcm_to_wav(pcm, sample_rate, num_channels)

        transcript = await self._adapter.transcribe(
            wav, TranscribeConfig(languages=[self._language]),
        )
        if not transcript.text.strip():
            return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT, alternatives=[])

        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[
                stt.SpeechData(
                    language=LanguageCode(self._language),
                    text=transcript.text,
                    start_time=0.0,
                    end_time=0.0,
                )
            ],
        )
