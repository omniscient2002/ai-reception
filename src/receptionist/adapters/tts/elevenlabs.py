"""ElevenLabs TTS adapter (doc §21): high quality, low-latency Flash tier."""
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

_BASE = "https://api.elevenlabs.io/v1"


def _map_error(status: int, body: str) -> Exception:
    if status in (401, 403):
        return UnauthorizedError(f"elevenlabs unauthorized: {status}")
    if status == 429:
        return RateLimitedError("elevenlabs rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"elevenlabs unavailable: {status}")
    return InvalidResponseError(f"elevenlabs error {status}: {body[:200]}")


class ElevenLabsAdapter:
    def __init__(self, *, api_key: str, voice_id: str, model: str = "eleven_flash_v2_5",
                 timeout_seconds: float = 20.0) -> None:
        self._api_key = api_key
        self._voice_id = voice_id
        self._model = model
        self._timeout = timeout_seconds

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        url = f"{_BASE}/text-to-speech/{self._voice_id}"
        body = {"text": text, "model_id": self._model}
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    url, json=body,
                    headers={"xi-api-key": self._api_key, "Accept": "audio/mpeg"},
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("elevenlabs timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(f"elevenlabs network error: {exc}") from exc

        if response.status_code != 200:
            raise _map_error(response.status_code, response.text)

        return SynthesizedAudio(audio=response.content, format="mp3")
