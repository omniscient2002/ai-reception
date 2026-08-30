"""Exotel AgentStream WebSocket endpoint (doc §18), served by the API on :8000.

Exotel opens  wss://<host>/agentstream  and streams bidirectional PCM audio.
This reuses the existing ngrok tunnel, so no extra port/endpoint is needed.
"""
import asyncio
import base64
import hmac
import json
import re
import uuid
from datetime import UTC, datetime
from collections.abc import Sequence
from typing import Any, cast
from zoneinfo import ZoneInfo

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from receptionist.adapters.voice.exotel.agentstream import AgentStreamSession
from receptionist.api.deps import redis_dependency, rls_uow_factory, session_factory
from receptionist.composition import build_agent, build_stt_fallback_provider, build_stt_provider, build_tts_provider
from receptionist.config import Settings, get_settings
from receptionist.conversation.templates import build_business_templates
from receptionist.conversation.tools.router import execute_tool as execute_tool_router
from receptionist.conversation.tools.schemas import ToolContext
from receptionist.infrastructure.db.models import (
    Agent,
    Business,
    BusinessHour,
    Call,
    Conversation,
    PhoneNumber,
)
from receptionist.logging import get_logger

logger = get_logger()

router = APIRouter()

def _build_policy(settings: Settings) -> str:
    now_ist = datetime.now(UTC).astimezone(ZoneInfo(settings.ist_tz))
    today = now_ist.date().isoformat()
    weekday = now_ist.strftime("%A")
    return (
        "You are Asha, a warm and concise dental clinic receptionist. "
        "Speak short spoken sentences in the caller's language. "
        "Keep every reply to one or two short sentences, never more than ~20 words, "
        "with no lists or long explanations. "
        f"Today's date is {today} ({weekday}). "
        "To book an appointment: ask which service, then which day, then you MUST "
        "call the check_availability tool to get real slots — never make up times. "
        "Read up to three offered slots aloud, one at a time. After the caller picks one, ask for "
        "their name and call book_appointment, copying service_id, doctor_id, "
        "start_at and slot_hold_token EXACTLY from the chosen offer. Never invent "
        "or convert dates, ids or tokens. If check_availability returns no offers, "
        "offer the next_available date. Say an appointment is confirmed ONLY after "
        "book_appointment returns status success; otherwise say you are checking. "
        "If the caller asks for a human, is frustrated, or you cannot help, call the "
        "transfer_to_human tool."
    )


def _to_e164(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return None
    if digits.startswith("0"):
        digits = digits.lstrip("0") or "0"
    if len(digits) == 10:
        return "+91" + digits
    if digits.startswith("91") and len(digits) == 12:
        return "+" + digits
    return "+" + digits


def _agentstream_authorized(supplied: str | None, expected: str | None) -> bool:
    """Fail closed: a missing configured token, or a missing/mismatched query
    token, is always unauthorized. Constant-time comparison."""
    if expected is None or supplied is None:
        return False
    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


def _start_event_token(start: dict[str, Any]) -> str | None:
    """Extract the auth token Exotel delivers in the ``start`` event.

    Exotel's Voicebot/Stream applet strips query params from the WebSocket URL and
    re-delivers them as ``start.custom_parameters`` (snake_case) — some surfaces use
    ``customParameters`` (camelCase). The legacy path (query string) is handled
    separately; this covers the applet-configured case.
    """
    cp = start.get("custom_parameters") or start.get("customParameters")
    if isinstance(cp, dict):
        value = cp.get("token")
        if value:
            return str(value)
    return None


async def _resolve_phone(owner: Any, dest_e164: str | None) -> PhoneNumber | None:
    """Resolve the destination phone number by its E.164 only — never fall back
    to an arbitrary active number (tenant isolation)."""
    if not dest_e164:
        return None
    row = (await owner.execute(select(PhoneNumber).where(
        PhoneNumber.number_e164 == dest_e164, PhoneNumber.status == "active",
    ))).scalars().first()
    return cast(PhoneNumber | None, row)


async def _resolve_tenant_and_setup(session: AgentStreamSession, settings: Settings,
                                    start: dict[str, Any]) -> tuple[Any, Any, str, Any] | None:
    """Resolve tenant from the Exotel destination number (server-derived, never
    from caller input), seed the response template cache from authoritative business data, and
    wire a tool executor backed by RLS. Returns (execute_tool, redis, tenant_id, templates) or
    None when resolution fails (speech-only fallback)."""
    dest = _to_e164(start.get("to"))
    caller = _to_e164(start.get("from"))

    resolved_business_id: uuid.UUID | None = None
    async with session_factory()() as owner:
        phone = await _resolve_phone(owner, dest)
        if phone is None:
            logger.warning("agentstream_no_number", dest=dest)
            return None
        tenant_id = uuid.UUID(str(phone.tenant_id))
        if phone.business_id:
            resolved_business_id = uuid.UUID(str(phone.business_id))

    async with rls_uow_factory(tenant_id) as tx:
        agent_stmt = select(Agent).where(Agent.tenant_id == tenant_id, Agent.status == "active")
        if resolved_business_id is not None:
            agent_stmt = agent_stmt.where(Agent.business_id == resolved_business_id)
        agent = (await tx.session.execute(agent_stmt)).scalars().first()
        if agent is None:
            logger.warning("agentstream_no_agent", tenant_id=str(tenant_id))
            return None
        business_id = uuid.UUID(str(agent.business_id))
        agent_id = uuid.UUID(str(agent.id))
        business = (await tx.session.execute(
            select(Business).where(Business.id == business_id)
        )).scalars().first()
        hour_rows = (await tx.session.execute(
            select(BusinessHour).where(
                BusinessHour.tenant_id == tenant_id, BusinessHour.business_id == business_id,
            )
        )).scalars().all()
        conversation = Conversation(tenant_id=tenant_id, agent_id=agent_id, channel="phone")
        tx.session.add(conversation)
        await tx.session.flush()
        conversation_id = uuid.UUID(str(conversation.id))
        call = Call(
            tenant_id=tenant_id, conversation_id=conversation_id, agent_id=agent_id,
            provider="exotel", provider_call_id=session._stream_sid,
            caller_phone_e164=caller, started_at=datetime.now(UTC),
        )
        tx.session.add(call)
        await tx.session.flush()
        call_id = uuid.UUID(str(call.id))

    templates = _build_templates(tenant_id=str(tenant_id), business=business, hours=hour_rows)

    redis = redis_dependency()

    async def execute_tool(tool_name: str, raw_args: dict[str, Any]) -> Any:
        context = ToolContext(
            tenant_id=tenant_id, agent_id=agent_id, business_id=business_id,
            call_id=call_id, conversation_id=conversation_id,
            caller_phone_e164=caller, now_utc=datetime.now(UTC),
        )
        return await execute_tool_router(
            ctx=context, tool_name=tool_name, raw_args=raw_args,
            uow_factory=lambda: rls_uow_factory(tenant_id),
            redis=redis, settings=settings,
        )

    return execute_tool, redis, str(tenant_id), templates


_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

# Outbound media frame size: 16 kHz 16-bit mono → 3200 bytes = 100 ms. Exotel streams
# media in small frames; a single large frame would exceed the WebSocket limit.
_MEDIA_CHUNK_BYTES = 3200


def _fmt_time(t: Any) -> str:
    """Format a time for TTS. A space before AM/PM and no ``:00`` minutes keeps
    Cartesia reading it naturally — ``"3:00PM"`` reads as ~5.7s of slow speech,
    whereas ``"3 PM"`` reads as ~0.7s."""
    hour12 = t.hour % 12 or 12
    suffix = "AM" if t.hour < 12 else "PM"
    if t.minute == 0:
        return f"{hour12} {suffix}"
    return f"{hour12}:{t.minute:02d} {suffix}"


def _build_templates(*, tenant_id: str, business: Business | None, hours: Sequence[BusinessHour]) -> Any:
    """Seed the deterministic template cache from authoritative business data (no invented copy)."""
    address: str | None = None
    if business is not None and isinstance(business.address, dict):
        parts = [str(v) for v in business.address.values() if v]
        address = ", ".join(parts) if parts else None

    hours_text: str | None = None
    if hours:
        by_day: dict[int, tuple[str, str]] = {}
        for h in hours:
            by_day[h.weekday] = (_fmt_time(h.start_time), _fmt_time(h.end_time))
        spans = [
            f"{_WEEKDAYS[d]} {start} to {end}" for d, (start, end) in sorted(by_day.items())
        ]
        if spans:
            hours_text = "Our hours are: " + "; ".join(spans) + "."

    return build_business_templates(
        tenant_id=tenant_id,
        name=business.name if business is not None else "the clinic",
        address=address,
        phone=business.phone_e164 if business is not None else None,
        hours_text=hours_text,
    )

@router.websocket("/agentstream")
async def agentstream_ws(ws: WebSocket) -> None:
    settings = get_settings()
    token = settings.agentstream_token.get_secret_value() if settings.agentstream_token else None

    # Auth has two paths. The legacy/API/simulator path carries the shared secret as a
    # query param, but Exotel's Voicebot applet strips the query string from the
    # handshake and re-delivers it as ``start.custom_parameters``. We therefore accept
    # the handshake and defer the final verdict to the ``start`` event, failing closed:
    # nothing (tenant resolution, STT/LLM/TTS, tools) runs until a token matches.
    authorized = _agentstream_authorized(ws.query_params.get("token"), token)
    await ws.accept()

    agent = build_agent(settings)
    stt = build_stt_provider(settings)
    fallback_stt = build_stt_fallback_provider(settings)
    tts = build_tts_provider(settings)
    if agent is None or stt is None or tts is None:
        await ws.close(code=1011, reason="agent not configured")
        return

    session = AgentStreamSession(
        agent=agent,
        stt=stt,
        tts=tts,
        fallback_stt=fallback_stt,
        policy=_build_policy(settings),
        language=settings.livekit_language,
        sample_rate=16000,
        silence_ms=settings.voice_silence_ms,
        adaptive_floor_ms=settings.voice_adaptive_floor_ms,
    )

    turn_queue: asyncio.Queue[None] = asyncio.Queue()

    async def _turn_worker() -> None:
        while True:
            await turn_queue.get()
            logger.info("agentstream_turn_trigger", stream_sid=session._stream_sid,
                        buffered_bytes=session.buffered_bytes())
            pcm = await session.process_turn()
            if pcm:
                logger.info("agentstream_outbound", stream_sid=session._stream_sid,
                            audio_bytes=len(pcm))
                # Stream the reply in ~100ms chunks (Exotel streams media in small frames;
                # a single frame over the reply would exceed the 1MB WebSocket limit).
                for i in range(0, len(pcm), _MEDIA_CHUNK_BYTES):
                    interruption = session.live_interruption
                    if interruption is not None and interruption.cancelled:
                        # Barge-in: stop sending and tell Exotel to discard queued playback.
                        await ws.send_text(session.clear_event())
                        break
                    await ws.send_text(session.outgoing_media(pcm[i:i + _MEDIA_CHUNK_BYTES]))

    worker: asyncio.Task[None] | None = None
    redis_client: Any | None = None
    logger.info("agentstream_connected", peer=str(ws.client.host) if ws.client else None)
    try:
        while True:
            raw = await ws.receive_text()
            try:
                ev = json.loads(raw)
            except (ValueError, TypeError):
                continue
            etype = ev.get("event")
            if etype == "start":
                start = ev.get("start", {})
                if not authorized:
                    authorized = _agentstream_authorized(_start_event_token(start), token)
                    if not authorized:
                        logger.warning("agentstream_auth_failed",
                                       peer=str(ws.client.host) if ws.client else None)
                        await ws.close(code=1008, reason="unauthorized")
                        return
                session.on_start(start)
                resolved = await _resolve_tenant_and_setup(session, settings, start)
                if resolved is not None:
                    executor, redis_client, tenant_id, templates = resolved
                    session.set_tool_executor(executor)
                    session.set_tenant_id(tenant_id)
                    session.set_templates(templates)
                    logger.info("agentstream_tenant_resolved", stream_sid=session._stream_sid)
                    greeting = templates.get_text(tenant_id=tenant_id, key="general_inquiry")
                    if greeting:
                        pcm = await session.speak_text(greeting)
                        if pcm:
                            logger.info("agentstream_greeting", stream_sid=session._stream_sid,
                                        audio_bytes=len(pcm))
                            for i in range(0, len(pcm), _MEDIA_CHUNK_BYTES):
                                await ws.send_text(
                                    session.outgoing_media(pcm[i:i + _MEDIA_CHUNK_BYTES]))
                            session.note_outbound(pcm)

            elif etype == "media":
                media = ev.get("media") or {}
                # Exotel's extended Voicebot config tags each frame `inbound`/`outbound`
                # when Track=both; drop the bot's own (outbound) echo so it never reaches VAD/STT.
                track = media.get("track")
                if track in ("outbound", "both_outbound"):
                    continue
                try:
                    payload = base64.b64decode(media["payload"])
                except (KeyError, TypeError, ValueError):
                    logger.warning(
                        "agentstream_media_unexpected", stream_sid=session._stream_sid,
                        media_keys=sorted(media.keys()) if isinstance(media, dict) else None,
                    )
                    continue
                if session.on_media(payload):
                    if worker is None or worker.done():
                        worker = asyncio.create_task(_turn_worker())
                    turn_queue.put_nowait(None)
            elif etype == "stop":
                logger.info("agentstream_stopped", stream_sid=session._stream_sid,
                            reason=(ev.get("stop") or {}).get("reason"))
                break
    except WebSocketDisconnect:
        logger.info("agentstream_disconnected", stream_sid=session._stream_sid)
    finally:
        if worker is not None:
            worker.cancel()
        await session.close()
        if redis_client is not None:
            await redis_client.close()
