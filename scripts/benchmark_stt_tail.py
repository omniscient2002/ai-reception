"""STT provider tail-latency benchmark (real keys).

Synthesizes a multilingual corpus once, then measures, per provider, the
end-of-turn → final-transcript latency and transcript correctness:

  - Deepgram streaming (current primary, finalize-driven)
  - Deepgram batch (REST one-shot)
  - Sarvam batch (REST one-shot)

Reports P50/P90/P95/P99 of the finalization latency (the tail is what matters)
and a normalized similarity score vs the ground-truth text. Never prints secrets.

Run: PYTHONPATH=src python scripts/benchmark_stt_tail.py
"""

from __future__ import annotations

import asyncio
import json
import time
from difflib import SequenceMatcher

from receptionist.adapters.stt.deepgram import DeepgramAdapter
from receptionist.adapters.stt.deepgram_streaming import DeepgramStreamingAdapter
from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.livekit._audio import pcm_to_wav, resample_pcm16, wav_to_pcm
from receptionist.config import get_settings
from receptionist.evals.latency import percentile
from receptionist.ports.canonical import AudioChunk, TranscribeConfig, VoiceSpec

CHUNK = 3200  # 100 ms @ 16 kHz

# (language, text)
CORPUS = [
    ("en-IN", "What are your opening hours?"),
    ("hi-IN", "मुझे कल के लिए अपॉइंटमेंट बुक करना है।"),
    ("te-IN", "నేను రేపు అపాయింట్మెంట్ బుక్ చేయాలనుకుంటున్నాను."),
    ("en-IN", "Hi, mujhe kal ke liye appointment book karni hai."),
]
RUNS = 4


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _similarity(a: str, b: str) -> float:
    a, b = _norm(a), _norm(b)
    if not a and not b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


async def _synthesize(settings, text: str, lang: str) -> bytes:
    tts = SarvamTTSAdapter(
        api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_tts_model,
        voice=settings.sarvam_voice,
    )
    audio = await tts.synthesize(text, VoiceSpec(language=lang))
    pcm, rate, _ch = wav_to_pcm(audio.audio)
    if rate != 16000:
        pcm = resample_pcm16(pcm, rate, 16000)
    return pcm


async def _streaming_finalize(adapter: DeepgramStreamingAdapter, pcm: bytes) -> tuple[float, str]:
    """Feed in ~real-time, wait ~500ms trailing silence (EoT), send CloseStream,
    and measure the finalize latency (CloseStream → final transcript)."""

    close_ms: float | None = None
    t0 = time.perf_counter()

    async def feed():
        nonlocal close_ms
        for i in range(0, len(pcm), CHUNK):
            yield AudioChunk(data=pcm[i : i + CHUNK], sequence=i // CHUNK)
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)  # trailing silence ≈ the 500 ms EoT floor
        close_ms = (time.perf_counter() - t0) * 1000.0

    finals: list[str] = []
    async for tr in adapter.transcribe_stream(feed(), TranscribeConfig(languages=["en-IN"])):
        if tr.is_final and tr.text.strip():
            finals.append(tr.text)
    total = (time.perf_counter() - t0) * 1000.0
    return (total - (close_ms or total)), " ".join(finals)


async def _batch_transcribe(adapter, pcm: bytes) -> tuple[float, str]:
    wav = pcm_to_wav(pcm, 16000, 1)
    t0 = time.perf_counter()
    result = await adapter.transcribe(wav, TranscribeConfig(languages=["en-IN"]))
    return (time.perf_counter() - t0) * 1000.0, result.text


async def main() -> None:
    settings = get_settings()
    key = settings.deepgram_api_key.get_secret_value()

    # Synthesize + cache the corpus.
    corpus: list[tuple[str, str, bytes]] = []
    for lang, text in CORPUS:
        pcm = await _synthesize(settings, text, lang)
        corpus.append((lang, text, pcm))
        print(f"synthesized {lang}: {len(pcm)} bytes", flush=True)

    providers: list[tuple[str, str, object]] = [
        ("deepgram_streaming", "stream", DeepgramStreamingAdapter(api_key=key, model=settings.deepgram_model)),
        ("deepgram_batch", "batch", DeepgramAdapter(api_key=key, model=settings.deepgram_model)),
        ("sarvam_batch", "batch", SarvamSTTAdapter(api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_stt_model)),
    ]

    results: dict[str, dict] = {}
    for name, mode, adapter in providers:
        latencies: list[float] = []
        sims: list[float] = []
        for lang, text, pcm in corpus:
            for _ in range(RUNS):
                try:
                    if mode == "stream":
                        latency, transcript = await _streaming_finalize(adapter, pcm)  # type: ignore[arg-type]
                    else:
                        latency, transcript = await _batch_transcribe(adapter, pcm)  # type: ignore[arg-type]
                    latencies.append(latency)
                    sims.append(_similarity(text, transcript))
                except Exception as exc:  # noqa: BLE001
                    latencies.append(3000.0)  # treat as a timeout-equivalent tail
                    sims.append(0.0)
                    print(f"{name} {lang}: ERROR {type(exc).__name__}", flush=True)
        results[name] = {
            "n": len(latencies),
            "p50_ms": round(percentile(latencies, 50), 0),
            "p90_ms": round(percentile(latencies, 90), 0),
            "p95_ms": round(percentile(latencies, 95), 0),
            "p99_ms": round(percentile(latencies, 99), 0),
            "max_ms": round(max(latencies), 0),
            "mean_similarity": round(sum(sims) / len(sims), 3),
            "tail_over_1000ms": sum(1 for x in latencies if x > 1000),
        }

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
