"""Text-to-speech port (doc §21).

One-shot ``synthesize`` is the batch contract. ``synthesize_stream`` consumes a stream of text
chunks (sentence-sized) and yields ``SynthesizedAudio`` as each is spoken, so playback can start
on the first chunk. Adapters without native streaming delegate to
:func:`materialize_tts_stream`, which concatenates the text and replays the batch path once.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Protocol

from receptionist.ports.canonical import SynthesizedAudio, TextStream, VoiceSpec


async def materialize_tts_stream(
    synthesize: Callable[[str, VoiceSpec], Awaitable[SynthesizedAudio]],
    text: TextStream,
    voice: VoiceSpec,
) -> AsyncIterator[SynthesizedAudio]:
    """Batch fallback: collect all text chunks, synthesize once, emit a single audio result."""
    parts: list[str] = []
    async for chunk in text:
        parts.append(chunk)
    full = "".join(parts)
    if full.strip():
        yield await synthesize(full, voice)


class TTSProvider(Protocol):
    """Text-to-speech (doc §21). Batch + streaming behind one port."""

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        ...

    def synthesize_stream(self, text: TextStream, voice: VoiceSpec) -> AsyncIterator[SynthesizedAudio]:
        """Synthesize a stream of text chunks; non-streaming adapters delegate to
        :func:`materialize_tts_stream`."""
        ...
