"""Sarvam STT adapter (doc §20): India-first, strong Hindi/Hinglish."""
import httpx

from receptionist.ports.canonical import (
    InvalidResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    RateLimitedError,
    TranscribeConfig,
    Transcript,
    UnauthorizedError,
)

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

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        language = cfg.languages[0] if cfg.languages else "unknown"
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    _BASE,
                    files={"file": ("audio.wav", audio, "audio/wav")},
                    data={"model": cfg.model or self._model, "language_code": language},
                    headers={"api-subscription-key": self._api_key},
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("sarvam timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(f"sarvam network error: {exc}") from exc

        if response.status_code != 200:
            raise _map_error(response.status_code, response.text)

        data = response.json()
        return Transcript(text=str(data.get("transcript", "")), is_final=True, language=language)
