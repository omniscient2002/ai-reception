"""Simulate an Exotel AgentStream call against the live API (no phone needed).

Speaks a caller utterance via Cartesia TTS, opens the real ``/agentstream`` WebSocket, sends the
``start``/``media`` events Exotel would send (base64 PCM16), and receives the AI's spoken reply.
This exercises the full live path — tenant resolution → streaming STT → LLM → streaming TTS →
playback — end to end.

Run: PYTHONPATH=src python scripts/simulate_agentstream_call.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
import uuid

import websockets

from receptionist.adapters.voice.livekit._audio import wav_to_pcm
from receptionist.composition import build_tts_provider
from receptionist.config import get_settings
from receptionist.ports.canonical import VoiceSpec

URL_TEMPLATE = "ws://localhost:8000/agentstream?token={token}"
DEST = "04048956896"
CALLER = "+919999999999"


async def _speak(tts, text: str) -> bytes:
    audio = await tts.synthesize(text, VoiceSpec(language="en-IN"))
    pcm, rate, _ = wav_to_pcm(audio.audio)
    if rate != 16000:
        raise ValueError(f"expected 16kHz, got {rate}")
    return pcm


async def main(utterance: str = "What are your opening hours?") -> None:
    settings = get_settings()
    token = settings.agentstream_token.get_secret_value() if settings.agentstream_token else None
    if not token:
        print("AGENTSTREAM_TOKEN not set")
        return
    tts = build_tts_provider(settings)
    if tts is None:
        print("no TTS configured")
        return

    # 1. synthesize the caller's utterance (real audio)
    t = time.perf_counter()
    caller_pcm = await _speak(tts, utterance)
    print(f"caller audio: {len(caller_pcm)} bytes (~{len(caller_pcm)/32000:.1f}s) in {(time.perf_counter()-t)*1000:.0f}ms")

    url = URL_TEMPLATE.format(token=token)
    reply_pcm = bytearray()

    t0 = time.perf_counter()
    async with websockets.connect(url, open_timeout=10) as ws:
        sid = uuid.uuid4().hex[:12]
        # 2. start event (tenant resolution happens here)
        await ws.send(json.dumps({
            "event": "start",
            "start": {
                "stream_sid": sid,
                "media_format": {"sample_rate": 16000},
                "to": DEST, "from": CALLER,
            },
        }))
        # 3. stream caller audio + trailing silence (content-based VAD triggers end-of-turn).
        # Feed at ~real-time (a 100 ms chunk per ~90 ms) so latency measurements are not
        # distorted by sending audio faster than the caller could have spoken it.
        for i in range(0, len(caller_pcm), 3200):
            await ws.send(json.dumps({"event": "media", "media": {"payload": base64.b64encode(caller_pcm[i:i+3200]).decode()}}))
            await asyncio.sleep(0.09)
        for _ in range(60):
            await ws.send(json.dumps({"event": "media", "media": {"payload": base64.b64encode(b"\x00\x00"*320).decode()}}))
            await asyncio.sleep(0.02)

        # 4. receive the AI's reply media frames
        first_reply = None
        while True:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=40)
            except TimeoutError:
                break
            ev = json.loads(raw)
            if ev.get("event") == "media":
                payload = base64.b64decode(ev["media"]["payload"])
                if first_reply is None:
                    first_reply = (time.perf_counter() - t0) * 1000
                reply_pcm.extend(payload)

    print(f"first reply audio at: {first_reply:.0f}ms" if first_reply else "NO REPLY RECEIVED")
    print(f"total reply audio: {len(reply_pcm)} bytes (~{len(reply_pcm)/32000:.1f}s)")
    print("CALL SIMULATION COMPLETE")


if __name__ == "__main__":
    import sys

    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "What are your opening hours?"))
