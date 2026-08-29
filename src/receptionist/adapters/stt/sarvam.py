"""Sarvam STT adapter (doc §20): India-first, strong Hindi/Hinglish."""
from collections.abc import AsyncIterator

import httpx

from receptionist.infrastructure.http import CircuitBreaker, get_shared_client
from receptionist.ports.canonical import (
    AudioChunk,
    InvalidResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    TranscribeConfig,
    Transcript,
    TransportCapabilities,
    UnauthorizedError,
)
from receptionist.ports.stt import materialize_stt_stream

_BASE = "https://api.sarvam.ai/speech-to-text"


def _map_error(status: int, body: str) -> Exception:
    if status in (401, 403):
        return UnauthorizedError(f"sarvam unauthorized: {status}")
    if status == 429:
        return RateLimitedError("sarvam rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"sarvam unavailable: {status}")
    return InvalidResponseError(f"sarvam error {status}: {body[:200]}")


class SarvamSTTAdapter:
    def __init__(self, *, api_key: str, model: str = "saarika:v2.5",
                 timeout_seconds: float = 20.0) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._breaker = CircuitBreaker()

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        language = cfg.languages[0] if cfg.languages else "unknown"
        client = get_shared_client()
        if self._breaker.open:
            raise ProviderUnavailableError("sarvam stt circuit is open")
        try:
            response = await client.post(
                _BASE,
                files={"file": ("audio.wav", audio, "audio/wav")},
                data={"model": cfg.model or self._model, "language_code": language},
                headers={"api-subscription-key": self._api_key},
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise ProviderTimeoutError("sarvam timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise ProviderUnavailableError(f"sarvam network error: {exc}") from exc

        if response.status_code != 200:
            self._breaker.on_failure()
            raise _map_error(response.status_code, response.text)
        self._breaker.on_success()

        data = response.json()
        return Transcript(text=str(data.get("transcript", "")), is_final=True, language=language)

    def transcribe_stream(
        self, audio: AsyncIterator[AudioChunk], cfg: TranscribeConfig
    ) -> AsyncIterator[Transcript]:
        # Streaming endpoint UNVERIFIED — batch fallback until a native stream is proven.
        return materialize_stt_stream(self.transcribe, audio, cfg)

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_stt=False)
