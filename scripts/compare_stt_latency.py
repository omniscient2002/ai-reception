"""Real-provider STT latency comparison: batch (REST) vs streaming finalize.

Uses the live Deepgram key + synthesized audio to measure, for the SAME audio:
  OLD — one-shot batch transcribe after end-of-speech (full-buffer upload + wait)
  NEW — streaming: audio streamed during speech, final flushed at EoT

Reports the measured STT finalization latency delta. Never prints secrets.

Run: PYTHONPATH=src python scripts/compare_stt_latency.py
"""

from __future__ import annotations

import asyncio
import json
import time

from receptionist.adapters.stt.deepgram import DeepgramAdapter
from receptionist.adapters.stt.deepgram_streaming import DeepgramStreamingAdapter
from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.livekit._audio import resample_pcm16, wav_to_pcm
from receptionist.config import get_settings
from receptionist.ports.canonical import AudioChunk, TranscribeConfig, VoiceSpec

UTTERANCE = "I would like to book an appointment for a cleaning tomorrow at ten in the morning."
CHUNK = 3200
RUNS = 3


async def _synthesize(settings) -> bytes:
    tts = SarvamTTSAdapter(
        api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_tts_model,
        voice=settings.sarvam_voice,
    )
    audio = await tts.synthesize(UTTERANCE, VoiceSpec(language="en-IN"))
    pcm, rate, _ch = wav_to_pcm(audio.audio)
    if rate != 16000:
        pcm = resample_pcm16(pcm, rate, 16000)
    return pcm


async def _batch_latency(adapter: DeepgramAdapter, pcm: bytes) -> float:
    from receptionist.adapters.voice.livekit._audio import pcm_to_wav

    wav = pcm_to_wav(pcm, 16000, 1)
    t0 = time.perf_counter()
    result = await adapter.transcribe(wav, TranscribeConfig(languages=["en-IN"]))
    return (time.perf_counter() - t0) * 1000.0, result.text


async def _streaming_final_latency(adapter: DeepgramStreamingAdapter, pcm: bytes) -> float:
    first_partial_ms = None
    t0 = time.perf_counter()

    async def feed():
        for i in range(0, len(pcm), CHUNK):
            yield AudioChunk(data=pcm[i : i + CHUNK], sequence=i // CHUNK)
            await asyncio.sleep(0.02)

    final_text = ""
    async for tr in adapter.transcribe_stream(feed(), TranscribeConfig(languages=["en-IN"])):
        if not tr.is_final and tr.text.strip() and first_partial_ms is None:
            first_partial_ms = (time.perf_counter() - t0) * 1000.0
        if tr.is_final:
            final_text = (final_text + " " + tr.text).strip()
    return (time.perf_counter() - t0) * 1000.0, first_partial_ms, final_text


async def main() -> None:
    settings = get_settings()
    key = settings.deepgram_api_key.get_secret_value()
    pcm = await _synthesize(settings)

    batch_adapter = DeepgramAdapter(api_key=key, model=settings.deepgram_model)
    stream_adapter = DeepgramStreamingAdapter(api_key=key, model=settings.deepgram_model)

    batch_ms: list[float] = []
    for _ in range(RUNS):
        ms, text = await _batch_latency(batch_adapter, pcm)
        batch_ms.append(ms)
    batch_avg = sum(batch_ms) / len(batch_ms)

    stream_ms: list[float] = []
    first_partials: list[float | None] = []
    final_text = ""
    for _ in range(RUNS):
        ms, fp, final_text = await _streaming_final_latency(stream_adapter, pcm)
        stream_ms.append(ms)
        first_partials.append(fp)
    stream_avg = sum(stream_ms) / len(stream_ms)

    print(json.dumps({
        "audio_seconds": round(len(pcm) / 32000, 2),
        "runs": RUNS,
        "batch_full_transcribe_ms": [round(m, 1) for m in batch_ms],
        "batch_avg_ms": round(batch_avg, 1),
        "streaming_total_ms": [round(m, 1) for m in stream_ms],
        "streaming_avg_ms": round(stream_avg, 1),
        "streaming_first_partial_ms": [round(f, 1) if f else None for f in first_partials],
        "streaming_final_text": final_text,
    }, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
