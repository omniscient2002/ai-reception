"""Sentence chunking for streaming TTS (doc §21 / latency feature).

The LLM emits token deltas; streaming TTS wants sentence-sized text chunks so the first
sentence can start synthesizing while the rest is still streaming. This module splits text on
sentence boundaries (English + Hindi ``।``/``|`` punctuation) and exposes a pure
``split_sentences`` and a streaming ``sentence_chunk_stream``.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator

from receptionist.ports.canonical import TextStream

# A split-on delimiter that keeps the trailing punctuation.
_SPLIT_BOUNDARY = re.compile(r"(?<=[.!?।|;\n])")

# A search delimiter used to find the first sentence boundary in a streaming buffer.
_BOUNDARY = re.compile(r"[.!?।|;\n]")

# A sentence that is only punctuation/whitespace is not a real sentence.
_PUNCT_ONLY = re.compile(r"^[\s.!?।|;\n]*$")


def split_sentences(text: str) -> list[str]:
    """Split ``text`` into sentences, keeping the trailing punctuation."""
    return [p.strip() for p in _SPLIT_BOUNDARY.split(text) if p.strip() and not _PUNCT_ONLY.match(p.strip())]


async def sentence_chunk_stream(text: TextStream) -> AsyncIterator[str]:
    """Yield complete sentences as they become available in a stream of text deltas."""
    buffer = ""
    async for delta in text:
        buffer += delta
        while True:
            match = _BOUNDARY.search(buffer)
            if match is None:
                break
            sentence = buffer[: match.end()]
            buffer = buffer[match.end():]
            stripped = sentence.strip()
            if stripped and not _PUNCT_ONLY.match(stripped):
                yield stripped
    tail = buffer.strip()
    if tail and not _PUNCT_ONLY.match(tail):
        yield tail
