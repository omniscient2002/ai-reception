"""Unit tests for the incremental streaming TTS adapter (Phase 14 P3)."""

from __future__ import annotations

import pytest

from receptionist.adapters.tts.streaming import StreamingTTSAdapter
from receptionist.conversation.interruption import Interruption
from receptionist.ports.canonical import SynthesizedAudio, VoiceSpec


async def _text(*parts: str):
    for p in parts:
        yield p


class _BatchTTS:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        self.calls.append(text)
        return SynthesizedAudio(audio=text.encode(), format="wav")


@pytest.mark.asyncio
async def test_synthesizes_each_sentence_incrementally():
    tts = _BatchTTS()
    adapter = StreamingTTSAdapter(tts)
    results = [a async for a in adapter.synthesize_stream(_text("Namaste.", "Goodbye."), VoiceSpec())]
    assert [r.audio.decode() for r in results] == ["Namaste.", "Goodbye."]
    assert tts.calls == ["Namaste.", "Goodbye."]


@pytest.mark.asyncio
async def test_stops_on_interruption_between_sentences():
    tts = _BatchTTS()
    interruption = Interruption()

    async def stream():
        yield "First."
        interruption.request()
        yield "Second."

    adapter = StreamingTTSAdapter(tts, interruption=interruption)
    results = [a async for a in adapter.synthesize_stream(stream(), VoiceSpec())]
    assert [r.audio.decode() for r in results] == ["First."]
    assert tts.calls == ["First."]  # second sentence never synthesized


@pytest.mark.asyncio
async def test_skips_blank_sentences():
    tts = _BatchTTS()
    adapter = StreamingTTSAdapter(tts)
    results = [a async for a in adapter.synthesize_stream(_text(" ", "Hello"), VoiceSpec())]
    assert [r.audio.decode() for r in results] == ["Hello"]


def test_capabilities_streaming_tts_true():
    assert StreamingTTSAdapter(_BatchTTS()).capabilities.streaming_tts is True
