"""Investigate Deepgram streaming finalization latency (real key, raw messages).

Streams the same synthesized audio under multiple configurations and captures the
raw WebSocket message timeline (type / is_final / speech_final / transcript /
elapsed ms), plus the exact moment CloseStream / Finalize is sent. This is the
evidence for Step 1/2: which provider settings actually reduce the
``caller-stops → final-ready`` gap.

Run: PYTHONPATH=src python scripts/investigate_deepgram.py
"""

from __future__ import annotations

import asyncio
import json
import time

import websockets

from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.livekit._audio import resample_pcm16, wav_to_pcm
from receptionist.config import get_settings
from receptionist.ports.canonical import VoiceSpec

UTTERANCE = "I would like to book an appointment for a cleaning tomorrow at ten in the morning."
CHUNK = 3200  # 100 ms at 16 kHz
FEED_DELAY = 0.03  # simulate near-real-time caller speech
_BASE = "wss://api.deepgram.com/v1/listen"

CONFIGS = {
    "A_current": "",
    "B_endpointing_300": "&endpointing=300",
    "C_endpointing_100": "&endpointing=100",
    "D_finalize": "",
}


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


async def _run(key: str, pcm: bytes, extra_params: str, send_finalize: bool) -> dict:
    params = (
        f"model=nova-3&encoding=linear16&sample_rate=16000"
        f"&interim_results=true&punctuate=true&language=en-IN{extra_params}"
    )
    url = f"{_BASE}?{params}"
    timeline: list[dict] = []
    t0 = time.perf_counter()
    first_interim_ms = None
    first_is_final_ms = None
    first_speech_final_ms = None
    close_sent_ms = None

    async with websockets.connect(
        url, additional_headers=[("Authorization", f"Token {key}")],
    ) as ws:
        async def sender():
            nonlocal close_sent_ms
            for i in range(0, len(pcm), CHUNK):
                await ws.send(pcm[i : i + CHUNK])
                await asyncio.sleep(FEED_DELAY)
            close_sent_ms = (time.perf_counter() - t0) * 1000.0
            if send_finalize:
                await ws.send(json.dumps({"type": "Finalize"}))
            await ws.send(json.dumps({"type": "CloseStream"}))

        send_task = asyncio.create_task(sender())
        try:
            async for raw in ws:
                elapsed = (time.perf_counter() - t0) * 1000.0
                try:
                    data = json.loads(raw)
                except ValueError:
                    continue
                typ = data.get("type")
                if typ != "Results":
                    timeline.append({"type": typ, "elapsed_ms": round(elapsed, 0)})
                    continue
                is_final = bool(data.get("is_final"))
                speech_final = bool(data.get("speech_final"))
                ch = data.get("channel") or {}
                alt = (ch.get("alternatives") or [{}])[0]
                text = str(alt.get("transcript") or "")
                if text.strip():
                    if first_interim_ms is None and not is_final:
                        first_interim_ms = elapsed
                    if first_is_final_ms is None and is_final:
                        first_is_final_ms = elapsed
                    if first_speech_final_ms is None and speech_final:
                        first_speech_final_ms = elapsed
                    timeline.append({
                        "elapsed_ms": round(elapsed, 0),
                        "is_final": is_final,
                        "speech_final": speech_final,
                        "text": text[:70],
                    })
        finally:
            send_task.cancel()
            try:
                await send_task
            except asyncio.CancelledError:
                pass

    return {
        "first_interim_ms": round(first_interim_ms) if first_interim_ms is not None else None,
        "first_is_final_ms": round(first_is_final_ms) if first_is_final_ms is not None else None,
        "first_speech_final_ms": round(first_speech_final_ms) if first_speech_final_ms is not None else None,
        "close_sent_ms": round(close_sent_ms) if close_sent_ms is not None else None,
        "timeline": timeline,
    }


async def main() -> None:
    settings = get_settings()
    key = settings.deepgram_api_key.get_secret_value()
    pcm = await _synthesize(settings)
    print(f"audio: {len(pcm)} bytes (~{len(pcm)/32000:.2f}s)\n")

    results = {}
    for name, extra in CONFIGS.items():
        r = await _run(key, pcm, extra, send_finalize=(name == "D_finalize"))
        results[name] = r
        print(f"=== {name} ===")
        print(f"  first_interim={r['first_interim_ms']}ms first_is_final={r['first_is_final_ms']}ms "
              f"first_speech_final={r['first_speech_final_ms']}ms close_sent={r['close_sent_ms']}ms")
        for ev in r["timeline"]:
            print(f"    t={ev['elapsed_ms']:>6.0f}ms is_final={ev.get('is_final', '')} "
                  f"speech_final={ev.get('speech_final', '')} text={ev.get('text', ev.get('type', ''))!r}")
        print()

    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "timeline"} for k, v in results.items()}, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
