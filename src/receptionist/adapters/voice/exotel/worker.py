"""Exotel AgentStream WebSocket server (doc §18).

Run:  python -m receptionist.adapters.voice.exotel.worker
Then expose it (ngrok) and point the Exotel VoiceBot applet / calls-connect
`streamurl` at  wss://<host>/agentstream
"""
import asyncio
import base64
import json
from typing import Any

import websockets

from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.adapters.voice.exotel.agentstream import AgentStreamSession
from receptionist.composition import build_agent
from receptionist.config import get_settings

DEFAULT_POLICY = (
    "You are a warm, concise dental clinic receptionist. "
    "Speak short spoken sentences in the caller's language. "
    "Say an appointment is confirmed only after booking succeeds."
)

_SILENCE_MS = 800  # pause after which we treat the caller's turn as done


async def _handle(ws: Any) -> None:
    settings = get_settings()
    agent = build_agent(settings)
    if agent is None or not settings.sarvam_api_key:
        await ws.close(code=1011, reason="agent not configured")
        return

    sar_key = settings.sarvam_api_key.get_secret_value()
    session = AgentStreamSession(
        agent=agent,
        stt=SarvamSTTAdapter(api_key=sar_key, model=settings.sarvam_stt_model),
        tts=SarvamTTSAdapter(api_key=sar_key, model=settings.sarvam_tts_model, voice=settings.sarvam_voice),
        policy=DEFAULT_POLICY,
        language=settings.livekit_language,
        sample_rate=16000,
    )

    silence_task: asyncio.Task | None = None  # type: ignore[valid-type]

    async def _maybe_process() -> None:
        await asyncio.sleep(_SILENCE_MS / 1000)
        if session.has_audio():
            pcm = await session.process_turn()
            if pcm:
                await ws.send(session.outgoing_media(pcm))

    try:
        async for raw in ws:
            try:
                ev = json.loads(raw)
            except (ValueError, TypeError):
                continue
            etype = ev.get("event")
            if etype == "start":
                session.on_start(ev.get("start", {}))
            elif etype == "media":
                payload = base64.b64decode(ev["media"]["payload"])
                session.on_media(payload)
                if silence_task is not None:
                    silence_task.cancel()
                silence_task = asyncio.create_task(_maybe_process())
            elif etype == "stop":
                break
    finally:
        if silence_task is not None:
            silence_task.cancel()


async def main() -> None:
    port = 5001
    async with websockets.serve(_handle, "0.0.0.0", port):  # noqa: S104
        print(f"AgentStream server listening on 0.0.0.0:{port}")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
