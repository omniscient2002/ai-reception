"""Speech-to-text port (doc §20).

One-shot ``transcribe`` of a finished audio buffer is the batch contract. ``transcribe_stream``
is the streaming contract: partial ``Transcript`` events (``is_final=False``) as audio arrives.
Adapters without native streaming delegate to :func:`materialize_stt_stream`, which buffers and
replays the batch path as a single final transcript — so every adapter satisfies the streaming
contract behind the same port.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Protocol

from receptionist.ports.canonical import AudioChunk, TranscribeConfig, Transcript


async def materialize_stt_stream(
    transcribe: Callable[[bytes, TranscribeConfig], Awaitable[Transcript]],
    audio: AsyncIterator[AudioChunk],
    cfg: TranscribeConfig,
) -> AsyncIterator[Transcript]:
    """Batch fallback: buffer all chunks, run a one-shot transcribe, emit one final transcript."""
    buffer = bytearray()
    async for chunk in audio:
        buffer.extend(chunk.data)
    if not buffer:
        return
    result = await transcribe(bytes(buffer), cfg)
    if result.text.strip():
        yield result


class STTProvider(Protocol):
    """Speech-to-text (doc §20). Batch + streaming behind one port."""

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        ...

    def transcribe_stream(
        self, audio: AsyncIterator[AudioChunk], cfg: TranscribeConfig
    ) -> AsyncIterator[Transcript]:
        """Stream partial transcripts (``is_final`` marks finality). Non-streaming adapters
        delegate to :func:`materialize_stt_stream`."""
        ...
