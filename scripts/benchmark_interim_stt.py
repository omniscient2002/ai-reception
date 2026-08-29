"""Benchmark interim STT cadence: Sarvam Realtime vs Deepgram Nova-3.

Measures, over a multilingual corpus, the first-partial latency, partial cadence,
and final latency — the metrics that determine early-TTS eligibility. Never
prints secrets.

Run: PYTHONPATH=src python scripts/benchmark_interim_stt.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from difflib import SequenceMatcher

import websockets

from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.livekit._audio import resample_pcm16, wav_to_pcm
from receptionist.config import get_settings
from receptionist.evals.latency import percentile
from receptionist.ports.canonical import VoiceSpec

CHUNK = 3200  # 100 ms @ 16 kHz
CORPUS = [
    ("en-IN", "What are your opening hours?"),
    ("en-IN", "I want to book an appointment for tomorrow."),
    ("hi-IN", "मुझे कल के लिए अपॉइंटमेंट बुक करना है।"),
    ("te-IN", "నేను రేపు అపాయింట్మెంట్ బుక్ చేయాలనుకుంటున్నాను."),
]
RUNS = 3


def _sim(a: str, b: str) -> float:
    a, b = " ".join(a.lower().split()), " ".join(b.lower().split())
    return SequenceMatcher(None, a, b).ratio() if a and b else (1.0 if a == b else 0.0)


async def _synth(settings, text: str, lang: str) -> bytes:
    tts = SarvamTTSAdapter(
        api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_tts_model,
        voice=settings.sarvam_voice,
    )
    a = await tts.synthesize(text, VoiceSpec(language=lang))
    pcm, rate, _ch = wav_to_pcm(a.audio)
    if rate != 16000:
        pcm = resample_pcm16(pcm, rate, 16000)
    return pcm


async def _sarvam(settings, pcm: bytes, lang: str) -> dict:
    url = (
        "wss://api.sarvam.ai/speech-to-text-realtime/ws"
        f"?language_code={lang}&stream_type=fast&model=saaras:v3-realtime&endpointing=vad"
    )
    t0 = None
    first_partial = None
    final = None
    final_text = ""
    partial_times: list[float] = []
    async with websockets.connect(
        url, additional_headers=[("api-subscription-key", settings.sarvam_api_key.get_secret_value())],
    ) as ws:
        async def sender():
            nonlocal t0
            for i in range(0, len(pcm), CHUNK):
                if t0 is None:
                    t0 = time.perf_counter()
                await ws.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(pcm[i:i + CHUNK]).decode()}))
                await asyncio.sleep(0.05)
            await ws.send(json.dumps({"event": "end"}))

        st = asyncio.create_task(sender())
        try:
            async for raw in ws:
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                ev = d.get("event")
                if ev == "transcript.partial":
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    if first_partial is None:
                        first_partial = elapsed
                    partial_times.append(elapsed)
                elif ev == "transcript.final":
                    final = (time.perf_counter() - t0) * 1000.0
                    final_text = d.get("text") or ""
                    break
        finally:
            st.cancel()
            try:
                await st
            except asyncio.CancelledError:
                pass
    return {
        "first_partial_ms": round(first_partial) if first_partial else None,
        "n_partials": len(partial_times),
        "final_ms": round(final) if final else None,
        "final_text": final_text,
    }


async def _nova3(settings, pcm: bytes, lang: str) -> dict:
    url = (
        "wss://api.deepgram.com/v1/listen?model=nova-3&encoding=linear16"
        f"&sample_rate=16000&interim_results=true&punctuate=true&language={lang}"
    )
    t0 = None
    first_partial = None
    final = None
    final_text = ""
    partial_times: list[float] = []
    async with websockets.connect(
        url, additional_headers=[("Authorization", f"Token {settings.deepgram_api_key.get_secret_value()}")],
    ) as ws:
        async def sender():
            nonlocal t0
            for i in range(0, len(pcm), CHUNK):
                if t0 is None:
                    t0 = time.perf_counter()
                await ws.send(pcm[i:i + CHUNK])
                await asyncio.sleep(0.05)
            await ws.send(json.dumps({"type": "CloseStream"}))

        st = asyncio.create_task(sender())
        try:
            async for raw in ws:
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if d.get("type") != "Results":
                    continue
                ch = d.get("channel") or {}
                alt = (ch.get("alternatives") or [{}])[0]
                text = str(alt.get("transcript") or "")
                if d.get("is_final"):
                    final = (time.perf_counter() - t0) * 1000.0
                    final_text = text
                    if text.strip():
                        break
                elif text.strip():
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    if first_partial is None:
                        first_partial = elapsed
                    partial_times.append(elapsed)
        finally:
            st.cancel()
            try:
                await st
            except asyncio.CancelledError:
                pass
    return {
        "first_partial_ms": round(first_partial) if first_partial else None,
        "n_partials": len(partial_times),
        "final_ms": round(final) if final else None,
        "final_text": final_text,
    }


async def main() -> None:
    settings = get_settings()
    corpus = [(lang, text, await _synth(settings, text, lang)) for lang, text in CORPUS]
    for lang, text, _ in corpus:
        print(f"synthesized {lang}: {len(text)} chars", flush=True)

    results: dict[str, dict] = {}
    for name, fn in [("sarvam_realtime", _sarvam), ("deepgram_nova3", _nova3)]:
        firsts: list[float] = []
        n_partials: list[int] = []
        finals: list[float] = []
        sims: list[float] = []
        for lang, text, pcm in corpus:
            for _ in range(RUNS):
                try:
                    r = await asyncio.wait_for(fn(settings, pcm, lang), timeout=15)
                except (TimeoutError, Exception) as exc:  # noqa: BLE001
                    print(f"{name} {lang}: ERR {type(exc).__name__}", flush=True)
                    continue
                if r["first_partial_ms"] is not None:
                    firsts.append(r["first_partial_ms"])
                n_partials.append(r["n_partials"])
                if r["final_ms"] is not None:
                    finals.append(r["final_ms"])
                sims.append(_sim(text, r["final_text"]))
        results[name] = {
            "n": len(firsts),
            "first_partial_p50_ms": round(percentile(firsts, 50), 0) if firsts else None,
            "first_partial_p90_ms": round(percentile(firsts, 90), 0) if firsts else None,
            "mean_n_partials": round(sum(n_partials) / len(n_partials), 1) if n_partials else 0,
            "final_p50_ms": round(percentile(finals, 50), 0) if finals else None,
            "mean_similarity": round(sum(sims) / len(sims), 3) if sims else 0.0,
        }

    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
