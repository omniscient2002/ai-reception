import httpx
import pytest
import respx

from receptionist.adapters.stt.deepgram import DeepgramAdapter
from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
from receptionist.ports.canonical import TranscribeConfig


@pytest.mark.asyncio
async def test_deepgram_transcribes():
    with respx.mock as mock:
        mock.post("https://api.deepgram.com/v1/listen").mock(
            return_value=httpx.Response(200, json={
                "results": {"channels": [{"alternatives": [{"transcript": "namaste doctor"}]}]}
            })
        )
        result = await DeepgramAdapter(api_key="k").transcribe(b"audio", TranscribeConfig())
    assert result.text == "namaste doctor"
    assert result.is_final is True


@pytest.mark.asyncio
async def test_sarvam_stt_transcribes():
    with respx.mock as mock:
        mock.post("https://api.sarvam.ai/speech-to-text").mock(
            return_value=httpx.Response(200, json={"transcript": "mujhe kal chahiye"})
        )
        result = await SarvamSTTAdapter(api_key="k").transcribe(b"audio", TranscribeConfig(languages=["hi-IN"]))
    assert result.text == "mujhe kal chahiye"
    assert result.language == "hi-IN"
