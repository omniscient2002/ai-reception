"""Verify the Deepgram streaming STT adapter against the live API (real key).

Synthesizes a short utterance via the configured TTS, streams it to Deepgram in
real-time-sized chunks, and records the interim/final transcript semantics and
timings — the evidence Phase A needs before any FMR claim. Never prints secrets.

Run: PYTHONPATH=src python scripts/verify_deepgram_streaming.py
"""

from __future__ import annotations

import asyncio
import json
import time

from receptionist.adapters.stt.deepgram_streaming import DeepgramStreamingAdapter
from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.livekit._audio import resample_pcm16, wav_to_pcm
from receptionist.config import get_settings
from receptionist.ports.canonical import AudioChunk, TranscribeConfig, VoiceSpec

UTTERANCE = "Namaste, I would like to book an appointment tomorrow at ten in the morning."
CHUNK = 3200  # 16kHz mono 16-bit: 3200 bytes = 100 ms


async def _synthesize(settings) -> bytes:
    if not settings.sarvam_api_key:
        raise RuntimeError("no SARVAM_API_KEY to synthesize test audio")
    tts = SarvamTTSAdapter(
        api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_tts_model,
        voice=settings.sarvam_voice,
    )
    audio = await tts.synthesize(UTTERANCE, VoiceSpec(language="en-IN"))
    pcm, rate, _ch = wav_to_pcm(audio.audio)
    if rate != 16000:
        pcm = resample_pcm16(pcm, rate, 16000)
    return pcm


async def _chunks(pcm: bytes, delay_s: float):
    for i in range(0, len(pcm), CHUNK):
        yield AudioChunk(data=pcm[i : i + CHUNK], sequence=i // CHUNK)
        await asyncio.sleep(delay_s)


async def main() -> None:
    settings = get_settings()
    if not settings.deepgram_api_key:
        print(json.dumps({"error": "no DEEPGRAM_API_KEY"}))
        return

    adapter = DeepgramStreamingAdapter(
        api_key=settings.deepgram_api_key.get_secret_value(), model=settings.deepgram_model,
    )

    pcm = await _synthesize(settings)
    print(f"utterance pcm: {len(pcm)} bytes (~{len(pcm)/32000:.2f}s)")

    interims: list[dict] = []
    finals: list[dict] = []
    t0 = time.perf_counter()
    first_partial_ms: float | None = None
    try:
        async for tr in adapter.transcribe_stream(_chunks(pcm, 0.05), TranscribeConfig(languages=["en-IN"])):
            elapsed = (time.perf_counter() - t0) * 1000.0
            entry = {"text": tr.text, "is_final": tr.is_final, "elapsed_ms": round(elapsed, 1)}
            if tr.is_final:
                finals.append(entry)
            elif tr.text.strip():
                if first_partial_ms is None:
                    first_partial_ms = elapsed
                interims.append(entry)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, indent=2))
        return

    print(json.dumps({
        "first_partial_ms": round(first_partial_ms, 1) if first_partial_ms is not None else None,
        "n_interims": len(interims),
        "interims": interims[-5:],
        "n_finals": len(finals),
        "finals": finals,
        "total_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
