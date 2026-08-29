"""ElevenLabs TTS adapter (doc §21): high quality, low-latency Flash tier."""
from collections.abc import AsyncIterator

import httpx

from receptionist.infrastructure.http import CircuitBreaker, get_shared_client
from receptionist.ports.canonical import (
    InvalidResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    SynthesizedAudio,
    TextStream,
    TransportCapabilities,
    UnauthorizedError,
    VoiceSpec,
)
from receptionist.ports.tts import materialize_tts_stream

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
        self._breaker = CircuitBreaker()

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        url = f"{_BASE}/text-to-speech/{self._voice_id}"
        body = {"text": text, "model_id": self._model}
        client = get_shared_client()
        if self._breaker.open:
            raise ProviderUnavailableError("elevenlabs circuit is open")
        try:
            response = await client.post(
                url, json=body,
                headers={"xi-api-key": self._api_key, "Accept": "audio/mpeg"},
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise ProviderTimeoutError("elevenlabs timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise ProviderUnavailableError(f"elevenlabs network error: {exc}") from exc

        if response.status_code != 200:
            self._breaker.on_failure()
            raise _map_error(response.status_code, response.text)
        self._breaker.on_success()

        return SynthesizedAudio(audio=response.content, format="mp3")

    def synthesize_stream(
        self, text: TextStream, voice: VoiceSpec
    ) -> AsyncIterator[SynthesizedAudio]:
        # Flash v2.5 supports streaming (verify) — batch fallback until a native stream is proven.
        return materialize_tts_stream(self.synthesize, text, voice)

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_tts=False)
