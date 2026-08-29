"""Deepgram streaming STT adapter (doc §20, Phase 14 P2): native WebSocket with interim results.

Unlike ``DeepgramAdapter`` (one-shot REST), this adapter opens a streaming socket
(``wss://api.deepgram.com/v1/listen``), sends PCM chunks as they arrive, and yields partial
``Transcript`` events (``is_final``) — the partials that feed speculation and adaptive
endpointing. ``TransportCapabilities(streaming_stt=True)``.

The batch ``transcribe`` is kept as the capability-detected fallback. The streaming protocol is
implemented against Deepgram's documented socket contract; it must be verified against a live
key before claiming production readiness (see ``docs/features/latency-streaming-pipeline.md``).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import suppress
from typing import Any

from receptionist.adapters.stt.deepgram import DeepgramAdapter
from receptionist.ports.canonical import (
    AudioChunk,
    ProviderUnavailableError,
    TranscribeConfig,
    Transcript,
    TransportCapabilities,
)

_BASE = "wss://api.deepgram.com/v1/listen"


class DeepgramStreamingAdapter:
    def __init__(
        self,
        *,
        api_key: str,
        model: str = "nova-3",
        sample_rate: int = 16000,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._sample_rate = sample_rate

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_stt=True)

    def _build_url(self, cfg: TranscribeConfig) -> str:
        params = [
            f"model={cfg.model or self._model}",
            "encoding=linear16",
            f"sample_rate={self._sample_rate}",
            "interim_results=true",
            "punctuate=true",
        ]
        if cfg.languages:
            params.append(f"language={cfg.languages[0]}")
        return _BASE + "?" + "&".join(params)

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        """Batch fallback (one-shot REST) — kept for capability-detected degradation."""
        return await DeepgramAdapter(api_key=self._api_key, model=self._model).transcribe(audio, cfg)

    async def transcribe_stream(
        self, audio: AsyncIterator[AudioChunk], cfg: TranscribeConfig
    ) -> AsyncIterator[Transcript]:
        import websockets

        url = self._build_url(cfg)
        try:
            async with websockets.connect(
                url, additional_headers=[("Authorization", f"Token {self._api_key}")],
            ) as ws:
                sender = asyncio.create_task(self._send_audio(ws, audio))
                try:
                    async for raw in ws:
                        transcript = self._parse(raw, cfg)
                        if transcript is not None:
                            yield transcript
                            if self._speech_final(raw):
                                break
                finally:
                    sender.cancel()
                    with suppress(asyncio.CancelledError):
                        await sender
        except OSError as exc:
            raise ProviderUnavailableError(f"deepgram streaming error: {exc}") from exc

    async def _send_audio(self, ws: Any, audio: AsyncIterator[AudioChunk]) -> None:
        async for chunk in audio:
            await ws.send(chunk.data)
        await ws.send(json.dumps({"type": "CloseStream"}))

    @staticmethod
    def _speech_final(raw: Any) -> bool:
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return False
        return data.get("type") == "Results" and bool(data.get("speech_final"))

    @staticmethod
    def _parse(raw: Any, cfg: TranscribeConfig) -> Transcript | None:
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        if data.get("type") != "Results":
            return None
        channel = data.get("channel") or {}
        alternatives = channel.get("alternatives") or []
        if not alternatives:
            return None
        text = str(alternatives[0].get("transcript") or "")
        return Transcript(
            text=text,
            is_final=bool(data.get("is_final")),
            language=cfg.languages[0] if cfg.languages else None,
        )
