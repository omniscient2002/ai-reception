"""Sarvam TTS adapter (doc §21): Bulbul voices, India residency."""
import base64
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
        self._breaker = CircuitBreaker()

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        body = {
            "inputs": [text],
            "target_language_code": voice.language,
            "speaker": self._voice,
            "model": self._model,
        }
        client = get_shared_client()
        if self._breaker.open:
            raise ProviderUnavailableError("sarvam tts circuit is open")
        try:
            response = await client.post(
                _BASE, json=body,
                headers={"api-subscription-key": self._api_key},
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise ProviderTimeoutError("sarvam tts timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise ProviderUnavailableError(f"sarvam tts network error: {exc}") from exc

        if response.status_code != 200:
            self._breaker.on_failure()
            raise _map_error(response.status_code, response.text)
        self._breaker.on_success()

        data = response.json()
        audios = data.get("audios") or []
        if not audios:
            raise InvalidResponseError("sarvam tts returned no audio")
        return SynthesizedAudio(audio=base64.b64decode(audios[0]), format="wav")

    def synthesize_stream(
        self, text: TextStream, voice: VoiceSpec
    ) -> AsyncIterator[SynthesizedAudio]:
        # Streaming endpoint UNVERIFIED — batch fallback until a native stream is proven.
        return materialize_tts_stream(self.synthesize, text, voice)

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_tts=False)
