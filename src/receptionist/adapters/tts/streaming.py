"""Incremental (sentence-chunked) streaming TTS (Phase 14 P3).

Wraps a batch ``TTSProvider`` and synthesizes each sentence independently, yielding audio
incrementally (playback can start on the first sentence) and honouring an ``Interruption``
(barge-in) between sentences. ``TransportCapabilities(streaming_tts=True)``.

This is provider-agnostic: it works with any batch TTS (Sarvam/ElevenLabs) and gives the
streaming pipeline real incremental output + cancellation without assuming a vendor's native
streaming socket.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from receptionist.conversation.interruption import Interruption
from receptionist.ports.canonical import (
    SynthesizedAudio,
    TextStream,
    TransportCapabilities,
    VoiceSpec,
)
from receptionist.ports.tts import TTSProvider


class StreamingTTSAdapter:
    def __init__(self, tts: TTSProvider, *, interruption: Interruption | None = None) -> None:
        self._tts = tts
        self._interruption = interruption

    @property
    def capabilities(self) -> TransportCapabilities:
        return TransportCapabilities(streaming_tts=True)

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        return await self._tts.synthesize(text, voice)

    async def synthesize_stream(
        self, text: TextStream, voice: VoiceSpec
    ) -> AsyncIterator[SynthesizedAudio]:
        async for sentence in text:
            if self._interruption is not None and self._interruption.cancelled:
                break
            if sentence.strip():
                yield await self._tts.synthesize(sentence, voice)
