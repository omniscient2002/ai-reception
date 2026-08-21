"""LiveKit TTS plugin backed by Sarvam Bulbul (batch synthesize)."""
from livekit.agents import APIConnectOptions, tts

from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.livekit._audio import wav_to_pcm
from receptionist.ports.canonical import VoiceSpec

# Sarvam Bulbul emits 22050 Hz mono 16-bit PCM.
_SAMPLE_RATE = 22050
_NUM_CHANNELS = 1


class SarvamTTS(tts.TTS):
    def __init__(self, *, api_key: str, language: str = "en-IN",
                 model: str = "bulbul:v3", voice: str = "ishita") -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=_SAMPLE_RATE,
            num_channels=_NUM_CHANNELS,
        )
        self._adapter = SarvamTTSAdapter(api_key=api_key, model=model, voice=voice)
        self._language = language

    def synthesize(self, text: str, *, conn_options: APIConnectOptions = APIConnectOptions()) -> tts.ChunkedStream:
        return _BatchStream(self, text=text, conn_options=conn_options)


class _BatchStream(tts.ChunkedStream):
    def __init__(self, tts: "SarvamTTS", *, text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=text, conn_options=conn_options)

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        parent: SarvamTTS = self._tts  # type: ignore[attr-defined,assignment]
        audio = await parent._adapter.synthesize(self._input_text, VoiceSpec(language=parent._language))
        pcm, _, _ = wav_to_pcm(audio.audio)
        output_emitter.push(pcm)
