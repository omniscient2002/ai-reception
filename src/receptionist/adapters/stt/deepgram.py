"""Deepgram STT adapter (doc §20). One-shot listen over the REST API."""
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

_BASE = "https://api.deepgram.com/v1"


def _map_error(status: int, body: str) -> Exception:
    if status in (401, 403):
        return UnauthorizedError(f"deepgram unauthorized: {status}")
    if status == 429:
        return RateLimitedError("deepgram rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"deepgram unavailable: {status}")
    return InvalidResponseError(f"deepgram error {status}: {body[:200]}")


class DeepgramAdapter:
    def __init__(self, *, api_key: str, model: str = "nova-3",
                 timeout_seconds: float = 20.0) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        params = {"model": cfg.model or self._model}
        if cfg.languages:
            params["language"] = cfg.languages[0]
        url = f"{_BASE}/listen"
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(
                    url, content=audio, params=params,
                    headers={"Authorization": f"Token {self._api_key}", "Content-Type": "audio/*"},
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError("deepgram timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderUnavailableError(f"deepgram network error: {exc}") from exc

        if response.status_code != 200:
            raise _map_error(response.status_code, response.text)

        data = response.json()
        channels = (data.get("results") or {}).get("channels") or []
        alternatives = (channels[0].get("alternatives") or []) if channels else []
        text = alternatives[0].get("transcript", "") if alternatives else ""
        return Transcript(text=text, is_final=True, language=cfg.languages[0] if cfg.languages else None)
