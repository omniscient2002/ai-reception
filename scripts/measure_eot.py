"""Adaptive EoT tuning harness (real Sarvam TTS audio).

Generates a multilingual corpus (English / Hindi / Telugu / code-mix, short /
long), analyzes the amplitude envelope, and sweeps the AudioEngine's end-of-turn
thresholds to measure the false-early-end rate vs EoT latency tradeoff.

Run: PYTHONPATH=src python scripts/measure_eot.py
"""

from __future__ import annotations

import asyncio
import json
from array import array

from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.exotel.audio_engine import AudioEngine
from receptionist.adapters.voice.livekit._audio import resample_pcm16, wav_to_pcm
from receptionist.config import get_settings
from receptionist.ports.canonical import VoiceSpec

VOICE_THRESHOLD = 500
CHUNK_SAMPLES = 320  # 20 ms at 16 kHz

# (language, text, has_hesitation)
CORPUS: list[tuple[str, str, bool]] = [
    ("en-IN", "Yes, tomorrow works.", False),
    ("en-IN", "I would like to book an appointment for a dental cleaning, next Tuesday morning.", False),
    ("en-IN", "I need, um, an appointment for next week please.", True),
    ("hi-IN", "हाँ, कल ठीक है।", False),
    ("hi-IN", "मुझे कल के लिए दांत की सफाई का अपॉइंटमेंट बुक करना है।", False),
    ("te-IN", "నమస్తే, నేను రేపు అపాయింట్మెంట్ బుక్ చేయాలనుకుంటున్నాను.", False),
    ("en-IN", "Hi, mujhe kal ke liye appointment book karni hai.", False),
    ("en-IN", "Hello, I want to check the doctor's availability, kal subah ke liye.", True),
]

# Effective trailing-silence thresholds (ms) to sweep.
THRESHOLDS_MS = [200, 250, 300, 400, 500]

# Mid-utterance pause durations (ms) to inject, simulating hesitation.
HESITATION_GAPS_MS = [250, 350, 450, 600]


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


def _samples(pcm: bytes) -> list[int]:
    arr = array("h")
    arr.frombytes(pcm)
    return list(arr)


def _last_voice_index(samples: list[int]) -> int:
    for i in range(len(samples) - 1, -1, -1):
        if abs(samples[i]) > VOICE_THRESHOLD:
            return i
    return -1


def _inject_silence(pcm: bytes, gap_ms: int, at_ratio: float = 0.5) -> bytes:
    """Insert `gap_ms` of silence at `at_ratio` of the utterance (simulate a
    hesitation/pause mid-sentence)."""
    samples = _samples(pcm)
    gap_samples = gap_ms * 16
    pos = int(len(samples) * at_ratio)
    out = samples[:pos] + [0] * gap_samples + samples[pos:]
    arr = array("h", out)
    return arr.tobytes()


def _measure(pcm: bytes, threshold_ms: int) -> dict:
    """Feed PCM (+ trailing silence, as in a real call) through an AudioEngine and
    report when EoT fired vs the true end of speech."""
    trailing_silence = b"\x00\x00" * (16000 * 2)  # 2 s of silence (caller stays on line)
    full = pcm + trailing_silence
    engine = AudioEngine(sample_rate=16000, silence_ms=threshold_ms, early_end_ratio=1.0)
    samples = _samples(pcm)
    true_end_sample = _last_voice_index(samples)
    eot_sample = None
    pos = 0
    for i in range(0, len(full), CHUNK_SAMPLES * 2):
        chunk = full[i : i + CHUNK_SAMPLES * 2]
        verdict = engine.feed(chunk)
        pos += CHUNK_SAMPLES
        if verdict.ended:
            eot_sample = pos
            break
    false_end = eot_sample is not None and true_end_sample >= 0 and eot_sample < true_end_sample
    return {
        "true_end_ms": true_end_sample * 1000 // 16000 if true_end_sample >= 0 else None,
        "eot_ms": eot_sample * 1000 // 16000 if eot_sample is not None else None,
        "false_early_end": false_end,
        "missed_eot": eot_sample is None,
    }


async def main() -> None:
    settings = get_settings()
    print("synthesizing corpus…")
    audio_items: list[tuple[str, bytes]] = []
    for lang, text, hesitate in CORPUS:
        pcm = await _synthesize(settings, text, lang)
        audio_items.append((lang, pcm))
        # hesitation variants: inject a mid-utterance pause into the long EN items
        if hesitate:
            for gap in HESITATION_GAPS_MS:
                audio_items.append((f"{lang}+pause{int(gap)}ms", _inject_silence(pcm, gap)))

    results: dict[int, dict] = {}
    for thresh in THRESHOLDS_MS:
        false_ends = 0
        missed = 0
        total = 0
        eot_latencies: list[int] = []
        for lang, pcm in audio_items:
            r = _measure(pcm, thresh)
            total += 1
            if r["false_early_end"]:
                false_ends += 1
            if r["missed_eot"]:
                missed += 1
            if r["eot_ms"] is not None and r["true_end_ms"] is not None and not r["false_early_end"]:
                eot_latencies.append(r["eot_ms"] - r["true_end_ms"])
        results[thresh] = {
            "false_early_end_rate": round(false_ends / total, 3),
            "missed_eot_rate": round(missed / total, 3),
            "avg_eot_after_true_end_ms": round(sum(eot_latencies) / len(eot_latencies), 0) if eot_latencies else None,
            "n": total,
        }

    print(json.dumps({"thresholds_ms": results}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
