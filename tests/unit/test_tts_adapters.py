import base64

import httpx
import pytest
import respx

from receptionist.adapters.tts.elevenlabs import ElevenLabsAdapter
from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.ports.canonical import VoiceSpec


@pytest.mark.asyncio
async def test_sarvam_tts_synthesizes():
    payload = base64.b64encode(b"wav-bytes").decode()
    with respx.mock as mock:
        mock.post("https://api.sarvam.ai/text-to-speech").mock(
            return_value=httpx.Response(200, json={"audios": [payload]})
        )
        result = await SarvamTTSAdapter(api_key="k").synthesize("namaste", VoiceSpec(language="hi-IN"))
    assert result.audio == b"wav-bytes"
    assert result.format == "wav"


@pytest.mark.asyncio
async def test_elevenlabs_tts_synthesizes():
    with respx.mock as mock:
        mock.post("https://api.elevenlabs.io/v1/text-to-speech/voice-1").mock(
            return_value=httpx.Response(200, content=b"mp3-bytes", headers={"content-type": "audio/mpeg"})
        )
        result = await ElevenLabsAdapter(api_key="k", voice_id="voice-1").synthesize("hello", VoiceSpec())
    assert result.audio == b"mp3-bytes"
    assert result.format == "mp3"
