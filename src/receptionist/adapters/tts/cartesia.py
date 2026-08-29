"""Cartesia TTS adapter (doc §21): low-latency streaming (Sonic) with Telugu/Hindi/English voices.

``synthesize`` is a REST batch call (``/tts/bytes`` → WAV). ``synthesize_stream`` uses the
streaming WebSocket and yields raw PCM per sentence (``format="raw"`` + ``sample_rate``), so
playback can start ~100 ms after the first sentence. ``TransportCapabilities(streaming_tts=True)``.
"""

from __future__ import annotations

import base64
import json
import uuid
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

_BASE = "https://api.cartesia.ai"
_WS = "wss://api.cartesia.ai/tts/websocket"
_VERSION = "2024-06-10"

# Default English voice (Grace - Helpful Hand). Override via config.
_DEFAULT_VOICE_ID = "c2ad7092-0447-47ea-948b-61fbb6faf153"


def _map_error(status: int, body: str) -> Exception:
    if status in (401, 403):
        return UnauthorizedError(f"cartesia unauthorized: {status}")
    if status == 429:
        return RateLimitedError("cartesia rate limited")
    if status >= 500:
        return ProviderUnavailableError(f"cartesia unavailable: {status}")
    return InvalidResponseError(f"cartesia error {status}: {body[:200]}")


def _lang_code(language: str) -> str:
    return language.split("-")[0] or "en"


class CartesiaTTSAdapter:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "sonic-3",
        voice_id: str = _DEFAULT_VOICE_ID,
        sample_rate: int = 16000,
        language: str = "en",
        timeout_seconds: float = 20.0,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._voice_id = voice_id
        self._sample_rate = sample_rate
        self._language = language
        self._timeout = timeout_seconds
        self._breaker = CircuitBreaker()

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_tts=True)

    def _request_body(self, text: str, voice: VoiceSpec) -> dict[str, object]:
        return {
            "model_id": self._model,
            "transcript": text,
            "voice": {"mode": "id", "id": self._voice_id},
            "output_format": {"container": "wav", "encoding": "pcm_s16le", "sample_rate": self._sample_rate},
            "language": _lang_code(voice.language or self._language),
        }

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        body = self._request_body(text, voice)
        client = get_shared_client()
        if self._breaker.open:
            raise ProviderUnavailableError("cartesia tts circuit is open")
        try:
            response = await client.post(
                f"{_BASE}/tts/bytes", json=body,
                headers={"X-API-Key": self._api_key, "Cartesia-Version": _VERSION},
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            self._breaker.on_failure()
            raise ProviderTimeoutError("cartesia tts timed out") from exc
        except httpx.RequestError as exc:
            self._breaker.on_failure()
            raise ProviderUnavailableError(f"cartesia tts network error: {exc}") from exc
        if response.status_code != 200:
            self._breaker.on_failure()
            raise _map_error(response.status_code, response.text)
        self._breaker.on_success()
        return SynthesizedAudio(audio=response.content, format="wav")

    async def synthesize_stream(
        self, text: TextStream, voice: VoiceSpec
    ) -> AsyncIterator[SynthesizedAudio]:
        """Stream each text chunk (sentence) over the WebSocket, yielding raw PCM audio."""
        import websockets

        url = f"{_WS}?api_key={self._api_key}&cartesia_version={_VERSION}"
        headers = self._ws_headers(voice)
        async with websockets.connect(url, open_timeout=self._timeout) as ws:
            async for chunk in text:
                if not chunk.strip():
                    continue
                msg = {**headers, "context_id": uuid.uuid4().hex, "transcript": chunk}
                await ws.send(json.dumps(msg))
                async for raw in ws:
                    try:
                        data = json.loads(raw)
                    except ValueError:
                        continue
                    if data.get("type") == "chunk":
                        yield SynthesizedAudio(
                            audio=base64.b64decode(data["data"]),
                            format="raw", sample_rate=self._sample_rate,
                        )
                    elif data.get("type") == "done":
                        break
                    elif data.get("type") == "error":
                        raise InvalidResponseError(f"cartesia stream error: {data.get('error')}")

    def _ws_headers(self, voice: VoiceSpec) -> dict[str, object]:
        return {
            "model_id": self._model,
            "voice": {"mode": "id", "id": self._voice_id},
            "output_format": {"container": "raw", "encoding": "pcm_s16le", "sample_rate": self._sample_rate},
            "language": _lang_code(voice.language or self._language),
        }
