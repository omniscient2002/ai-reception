"""Probe Sarvam Realtime (`saaras:v3-realtime`) + Deepgram Flux interim cadence.

Streams a synthesized utterance to each provider and captures the raw event
timeline (first partial, cadence, final) — the evidence for choosing the interim
STT provider that maximizes early-TTS hit rate. Never prints secrets.

Run: PYTHONPATH=src python scripts/probe_interim_stt.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import time

import websockets

from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.livekit._audio import resample_pcm16, wav_to_pcm
from receptionist.config import get_settings
from receptionist.ports.canonical import VoiceSpec

UTTERANCE = "What are your opening hours?"
CHUNK = 3200


async def _synth(settings, text: str) -> bytes:
    tts = SarvamTTSAdapter(
        api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_tts_model,
        voice=settings.sarvam_voice,
    )
    a = await tts.synthesize(text, VoiceSpec(language="en-IN"))
    pcm, rate, _ch = wav_to_pcm(a.audio)
    if rate != 16000:
        pcm = resample_pcm16(pcm, rate, 16000)
    return pcm


async def _probe_sarvam(settings, pcm: bytes) -> dict:
    url = (
        "wss://api.sarvam.ai/speech-to-text-realtime/ws"
        "?language_code=en-IN&stream_type=fast&model=saaras:v3-realtime&endpointing=vad"
    )
    events: list[dict] = []
    t0 = time.perf_counter()
    first_partial_ms = None
    final_ms = None
    partials: list[str] = []
    async with websockets.connect(
        url, additional_headers=[("api-subscription-key", settings.sarvam_api_key.get_secret_value())],
    ) as ws:
        async def sender():
            for i in range(0, len(pcm), CHUNK):
                await ws.send(json.dumps({"event": "audio_input", "audio": base64.b64encode(pcm[i:i + CHUNK]).decode()}))
                await asyncio.sleep(0.05)
            await ws.send(json.dumps({"event": "end"}))

        st = asyncio.create_task(sender())
        try:
            async for raw in ws:
                elapsed = (time.perf_counter() - t0) * 1000.0
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                ev = d.get("event")
                if ev == "transcript.partial":
                    text = d.get("text") or ""
                    if first_partial_ms is None:
                        first_partial_ms = elapsed
                    partials.append(text)
                    events.append({"t": round(elapsed, 0), "ev": "partial", "text": text[:60]})
                elif ev == "transcript.final":
                    final_ms = elapsed
                    events.append({"t": round(elapsed, 0), "ev": "final", "text": (d.get("text") or "")[:60]})
                elif ev in ("vad.speech_start", "vad.speech_end", "session.begin", "session.end"):
                    events.append({"t": round(elapsed, 0), "ev": ev})
        finally:
            st.cancel()
            try:
                await st
            except asyncio.CancelledError:
                pass
    return {"first_partial_ms": round(first_partial_ms) if first_partial_ms else None,
            "final_ms": round(final_ms) if final_ms else None,
            "n_partials": len(partials),
            "final_text": partials[-1] if partials else None,
            "events": events}


async def _probe_flux(settings, pcm: bytes) -> dict:
    url = (
        "wss://api.deepgram.com/v2/listen?model=flux-general-en&encoding=linear16"
        "&sample_rate=16000"
    )
    events: list[dict] = []
    t0 = time.perf_counter()
    first_partial_ms = None
    final_ms = None
    partials: list[str] = []
    async with websockets.connect(
        url, additional_headers=[("Authorization", f"Token {settings.deepgram_api_key.get_secret_value()}")],
    ) as ws:
        async def sender():
            for i in range(0, len(pcm), CHUNK):
                await ws.send(pcm[i:i + CHUNK])
                await asyncio.sleep(0.05)
            await ws.send(json.dumps({"type": "CloseStream"}))

        st = asyncio.create_task(sender())
        try:
            async for raw in ws:
                elapsed = (time.perf_counter() - t0) * 1000.0
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                typ = d.get("type")
                if typ in ("StartOfTurn", "EndOfTurn", "EagerEndOfTurn", "TurnResumed"):
                    events.append({"t": round(elapsed, 0), "ev": typ})
                    if typ == "EndOfTurn" and final_ms is None:
                        final_ms = elapsed
                elif typ == "Results":
                    ch = d.get("channel") or {}
                    alt = (ch.get("alternatives") or [{}])[0]
                    text = str(alt.get("transcript") or "")
                    if d.get("is_final"):
                        if final_ms is None:
                            final_ms = elapsed
                        events.append({"t": round(elapsed, 0), "ev": "final", "text": text[:60]})
                    elif text.strip():
                        if first_partial_ms is None:
                            first_partial_ms = elapsed
                        partials.append(text)
                        events.append({"t": round(elapsed, 0), "ev": "partial", "text": text[:60]})
        finally:
            st.cancel()
            try:
                await st
            except asyncio.CancelledError:
                pass
    return {"first_partial_ms": round(first_partial_ms) if first_partial_ms else None,
            "final_ms": round(final_ms) if final_ms else None,
            "n_partials": len(partials),
            "final_text": partials[-1] if partials else None,
            "events": events}


async def main() -> None:
    settings = get_settings()
    pcm = await _synth(settings, UTTERANCE)
    print(f"audio: {len(pcm)} bytes (~{len(pcm)/32000:.2f}s)", flush=True)

    print("=== Sarvam Realtime (saaras:v3-realtime, fast) ===", flush=True)
    try:
        r = await asyncio.wait_for(_probe_sarvam(settings, pcm), timeout=30)
        print(json.dumps(r, indent=2), flush=True)
    except TimeoutError:
        print(json.dumps({"error": "timeout"}), flush=True)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), flush=True)

    print("\n=== Deepgram Flux (flux-general-en) ===", flush=True)
    try:
        f = await asyncio.wait_for(_probe_flux(settings, pcm), timeout=30)
        print(json.dumps(f, indent=2), flush=True)
    except TimeoutError:
        print(json.dumps({"error": "timeout"}), flush=True)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
