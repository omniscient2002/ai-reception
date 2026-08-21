import pytest
from livekit import rtc
from livekit.agents import stt

from receptionist.adapters.voice.livekit._audio import pcm_to_wav, wav_to_pcm
from receptionist.adapters.voice.livekit.sarvam_stt import SarvamSTT
from receptionist.adapters.voice.livekit.sarvam_tts import SarvamTTS
from receptionist.ports.canonical import SynthesizedAudio, TranscribeConfig, Transcript, VoiceSpec


def test_wav_roundtrip():
    pcm = b"\x00\x00" * 800
    wav = pcm_to_wav(pcm, 16000, 1)
    out, sr, nc = wav_to_pcm(wav)
    assert sr == 16000 and nc == 1
    assert out == pcm


class FakeSTTAdapter:
    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        return Transcript(text="నమస్తే", is_final=True, language=cfg.languages[0])


class FakeTTSAdapter:
    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        wav = pcm_to_wav(b"\x00\x00" * 800, 24000, 1)
        return SynthesizedAudio(audio=wav, format="wav")


@pytest.mark.asyncio
async def test_sarvam_stt_recognize_impl():
    plugin = SarvamSTT(api_key="k", language="te-IN")
    plugin._adapter = FakeSTTAdapter()  # type: ignore[attr-defined]
    frame = rtc.AudioFrame(data=b"\x00\x00" * 800, sample_rate=16000, num_channels=1, samples_per_channel=800)
    event = await plugin._recognize_impl([frame])  # type: ignore[arg-type]
    assert event.type == stt.SpeechEventType.FINAL_TRANSCRIPT
    assert event.alternatives[0].text == "నమస్తే"
    assert str(event.alternatives[0].language) == "te-IN"


class FakeEmitter:
    def __init__(self) -> None:
        self.data = bytearray()

    def push(self, data: bytes) -> None:
        self.data.extend(data)


@pytest.mark.asyncio
async def test_sarvam_tts_synthesize():
    plugin = SarvamTTS(api_key="k", language="te-IN")
    plugin._adapter = FakeTTSAdapter()  # type: ignore[attr-defined]
    stream = plugin.synthesize("hi")
    emitter = FakeEmitter()
    await stream._run(emitter)  # type: ignore[attr-defined]
    assert len(emitter.data) == 1600  # 800 samples * 2 bytes
    assert plugin.sample_rate == 22050
    assert plugin.num_channels == 1
