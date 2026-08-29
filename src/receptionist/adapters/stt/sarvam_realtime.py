"""Sarvam Realtime STT adapter (doc §20): `saaras:v3-realtime` WebSocket.

India-first streaming STT with true partial (interim) transcripts, millisecond VAD
tuning, and a measured ~240ms first-partial latency (vs ~730ms for Deepgram Nova-3)
with exact-match accuracy on Sarvam-synthesized audio — the properties that drive
early-TTS eligibility. ``TransportCapabilities(streaming_stt=True)``.

Protocol: ``wss://api.sarvam.ai/speech-to-text-realtime/ws`` with ``language_code``,
``stream_type``, ``model`` query params and the ``api-subscription-key`` header. Client
sends ``{"event":"audio_input","audio":"<base64>"}`` and ends with ``{"event":"end"}``;
server emits ``transcript.partial`` / ``transcript.final`` / ``session.end``.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any

from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
from receptionist.infrastructure.http import CircuitBreaker
from receptionist.ports.canonical import (
    AudioChunk,
    ProviderUnavailableError,
    TranscribeConfig,
    Transcript,
    TransportCapabilities,
)

_BASE = "wss://api.sarvam.ai/speech-to-text-realtime/ws"


class SarvamRealtimeAdapter:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "saaras:v3-realtime",
        stream_type: str = "fast",
        sample_rate: int = 16000,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._stream_type = stream_type
        self._sample_rate = sample_rate
        self._breaker = CircuitBreaker()

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_stt=True)

    @property
    def sample_rate(self) -> int:
        return self._sample_rate

    def _build_url(self, cfg: TranscribeConfig) -> str:
        language = cfg.languages[0] if cfg.languages else "en-IN"
        return (
            f"{_BASE}?language_code={language}&stream_type={self._stream_type}"
            f"&model={self._model}&endpointing=vad"
        )

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        """Batch fallback (one-shot REST) — kept for capability-detected degradation."""
        return await SarvamSTTAdapter(
            api_key=self._api_key, model="saaras:v3",
        ).transcribe(audio, cfg)

    async def transcribe_stream(
        self, audio: AsyncIterator[AudioChunk], cfg: TranscribeConfig
    ) -> AsyncIterator[Transcript]:
        import websockets

        if self._breaker.open:
            raise ProviderUnavailableError("sarvam realtime circuit is open")

        url = self._build_url(cfg)
        language = cfg.languages[0] if cfg.languages else "en-IN"
        try:
            async with websockets.connect(
                url, additional_headers=[("api-subscription-key", self._api_key)],
            ) as ws:
                sender = asyncio.create_task(self._send_audio(ws, audio))
                try:
                    async for raw in ws:
                        transcript = self._parse(raw, language)
                        if transcript is not None:
                            yield transcript
                            continue
                        try:
                            data = json.loads(raw)
                        except ValueError:
                            continue
                        if data.get("event") == "session.end":
                            break
                finally:
                    sender.cancel()
                    with suppress(asyncio.CancelledError):
                        await sender
        except OSError as exc:
            self._breaker.on_failure()
            raise ProviderUnavailableError(f"sarvam realtime error: {exc}") from exc
        self._breaker.on_success()

    async def _send_audio(self, ws: Any, audio: AsyncIterator[AudioChunk]) -> None:
        async for chunk in audio:
            await ws.send(json.dumps({
                "event": "audio_input",
                "audio": base64.b64encode(chunk.data).decode("ascii"),
            }))
        await ws.send(json.dumps({"event": "end"}))

    @staticmethod
    def _parse(raw: Any, language: str) -> Transcript | None:
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        event = data.get("event")
        if event == "transcript.partial":
            return Transcript(text=str(data.get("text") or ""), is_final=False, language=language)
        if event == "transcript.final":
            return Transcript(text=str(data.get("text") or ""), is_final=True, language=language)
        return None
