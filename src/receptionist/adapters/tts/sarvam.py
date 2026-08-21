"""Sarvam TTS adapter (doc §21): Bulbul voices, India residency."""
import base64

import httpx

from receptionist.ports.canonical import (
    InvalidResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    SynthesizedAudio,
    UnauthorizedError,
    VoiceSpec,
)

_BASE = "https://api.sarvam.ai/text-to-speech"


def _map_error(status: int, body: str) -> Exception:
    if status in (401, 403):
        return UnauthorizedError(f"sarvam tts unauthorized: {status}")
    if status == 429:
        return RateLimitedError("sarvam tts rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"sarvam tts unavailable: {status}")
    return InvalidResponseError(f"sarvam tts error {status}: {body[:200]}")


class SarvamTTSAdapter:
    def __init__(self, *, api_key: str, model: str = "bulbul:v3", voice: str = "ishita",
                 timeout_seconds: float = 20.0) -> None:
        self._api_key = api_key
        self._model = model
        self._voice = voice
        self._timeout = timeout_seconds

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        body = {
            "inputs": [text],
            "target_language_code": voice.language,
            "speaker": self._voice,
            "model": self._model,
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    _BASE, json=body,
                    headers={"api-subscription-key": self._api_key},
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("sarvam tts timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(f"sarvam tts network error: {exc}") from exc

        if response.status_code != 200:
            raise _map_error(response.status_code, response.text)

        data = response.json()
        audios = data.get("audios") or []
        if not audios:
            raise InvalidResponseError("sarvam tts returned no audio")
        return SynthesizedAudio(audio=base64.b64decode(audios[0]), format="wav")
