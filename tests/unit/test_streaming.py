"""Unit tests for the streaming layer (Phase 10): sentence chunker + batch-fallback
streaming helpers + adapter stream methods behind the ports."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import respx

from receptionist.adapters.llm.openai import OpenAIAdapter
from receptionist.adapters.stt.deepgram import DeepgramAdapter
from receptionist.adapters.tts.elevenlabs import ElevenLabsAdapter
from receptionist.conversation.chunker import sentence_chunk_stream, split_sentences
from receptionist.ports.canonical import (
    AudioChunk,
    SynthesizedAudio,
    TranscribeConfig,
    Transcript,
    TransportCapabilities,
    VoiceSpec,
)
from receptionist.ports.stt import materialize_stt_stream
from receptionist.ports.tts import materialize_tts_stream


async def _chunks(*parts: bytes) -> AsyncIterator[AudioChunk]:
    for i, p in enumerate(parts):
        yield AudioChunk(data=p, sequence=i)


async def _text(*parts: str) -> AsyncIterator[str]:
    for p in parts:
        yield p


async def _collect(agen: AsyncIterator[Any]) -> list[Any]:
    return [item async for item in agen]


# --- sentence chunker ---


def test_split_sentences_english_and_hindi():
    assert split_sentences("Namaste. How are you? I am fine!") == [
        "Namaste.", "How are you?", "I am fine!",
    ]
    # Hindi danda (।) and pipe are sentence boundaries too.
    assert split_sentences("कल आइए। धन्यवाद| bye") == ["कल आइए।", "धन्यवाद|", "bye"]


@pytest.mark.asyncio
async def test_sentence_chunk_stream_emits_complete_sentences():
    chunks = await _collect(sentence_chunk_stream(_text("Namaste. ", "How are you?", " I am fine!")))
    assert chunks == ["Namaste.", "How are you?", "I am fine!"]


@pytest.mark.asyncio
async def test_sentence_chunk_stream_flushes_tail_without_punctuation():
    chunks = await _collect(sentence_chunk_stream(_text("One moment, I am checking")))
    assert chunks == ["One moment, I am checking"]


@pytest.mark.asyncio
async def test_sentence_chunk_stream_ignores_punct_only():
    chunks = await _collect(sentence_chunk_stream(_text("Okay. ... ", "bye")))
    assert chunks == ["Okay.", "bye"]


# --- batch-fallback streaming helpers ---


@pytest.mark.asyncio
async def test_materialize_stt_stream_buffers_and_emits_final():
    async def transcribe(audio: bytes, cfg: TranscribeConfig) -> Transcript:
        assert audio == b"abcdef"
        return Transcript(text="hello", is_final=True)

    results = await _collect(materialize_stt_stream(transcribe, _chunks(b"abc", b"def"), TranscribeConfig()))
    assert len(results) == 1
    assert results[0].text == "hello" and results[0].is_final is True


@pytest.mark.asyncio
async def test_materialize_tts_stream_collects_and_synthesizes_once():
    calls: list[str] = []

    async def synthesize(text: str, voice: VoiceSpec) -> SynthesizedAudio:
        calls.append(text)
        return SynthesizedAudio(audio=b"audio", format="wav")

    results = await _collect(materialize_tts_stream(synthesize, _text("Namaste. ", "Goodbye."), VoiceSpec()))
    assert calls == ["Namaste. Goodbye."]
    assert len(results) == 1 and results[0].audio == b"audio"


# --- adapter stream methods delegate to batch fallback ---


@pytest.mark.asyncio
async def test_deepgram_transcribe_stream_uses_batch_fallback():
    with respx.mock as mock:
        mock.post("https://api.deepgram.com/v1/listen").mock(
            return_value=httpx.Response(200, json={
                "results": {"channels": [{"alternatives": [{"transcript": "namaste doctor"}]}]}
            })
        )
        results = await _collect(
            DeepgramAdapter(api_key="k").transcribe_stream(_chunks(b"a", b"b"), TranscribeConfig())
        )
    assert [r.text for r in results] == ["namaste doctor"]
    assert all(r.is_final for r in results)


@pytest.mark.asyncio
async def test_elevenlabs_synthesize_stream_uses_batch_fallback():
    with respx.mock as mock:
        mock.post("https://api.elevenlabs.io/v1/text-to-speech/voice-1").mock(
            return_value=httpx.Response(200, content=b"mp3-bytes", headers={"content-type": "audio/mpeg"})
        )
        results = await _collect(
            ElevenLabsAdapter(api_key="k", voice_id="voice-1").synthesize_stream(
                _text("Namaste. ", "Goodbye."), VoiceSpec()
            )
        )
    assert len(results) == 1
    assert results[0].audio == b"mp3-bytes"


@pytest.mark.asyncio
async def test_openai_stream_turn_streams_sse_deltas():
    from receptionist.ports.canonical import LLMTurnRequest

    sse = (
        'data: {"choices":[{"delta":{"content":"hel"},"finish_reason":null}]}\n\n'
        'data: {"choices":[{"delta":{"content":"lo"},"finish_reason":null}]}\n\n'
        "data: [DONE]\n\n"
    )
    with respx.mock as mock:
        mock.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})
        )
        events = await _collect(OpenAIAdapter(api_key="k").stream_turn(
            LLMTurnRequest(system_policy="s", caller_turn="hi")
        ))
    assert events[-1].finished is True
    assert "".join(e.delta for e in events) == "hello"


@pytest.mark.asyncio
async def test_openai_stream_turn_accumulates_tool_calls():
    from receptionist.ports.canonical import LLMTurnRequest

    sse = (
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"book","arguments":""}}]},"finish_reason":null}]}\n\n'
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"{\\"when\\":"}}]},"finish_reason":null}]}\n\n'
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"\\"tomorrow\\"}"}}]},"finish_reason":"tool_calls"}]}\n\n'
        "data: [DONE]\n\n"
    )
    with respx.mock as mock:
        mock.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})
        )
        events = await _collect(OpenAIAdapter(api_key="k").stream_turn(
            LLMTurnRequest(system_policy="s", caller_turn="hi")
        ))
    assert events[-1].finished is True
    assert events[-1].tool_calls[0].name == "book"
    assert events[-1].tool_calls[0].arguments == '{"when":"tomorrow"}'


def test_openai_capabilities_streaming_llm_true():
    assert OpenAIAdapter(api_key="k").capabilities == TransportCapabilities(streaming_llm=True)


# --- declared capabilities ---


def test_capabilities_declared_batch_only():
    from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
    from receptionist.adapters.tts.sarvam import SarvamTTSAdapter

    assert SarvamSTTAdapter(api_key="k").capabilities == TransportCapabilities(streaming_stt=False)
    assert SarvamTTSAdapter(api_key="k").capabilities == TransportCapabilities(streaming_tts=False)
