"""LiveKit Agents worker entrypoint (doc §5-6, §43).

Run with:
  python -m receptionist.adapters.voice.livekit.worker dev   # dev (no server)
or in docker as the agent worker connected to the LiveKit server.
"""
from typing import Any

from livekit.agents import cli, voice
from livekit.agents.worker import WorkerOptions

from receptionist.adapters.voice.livekit.agent import build_voice_agent
from receptionist.composition import build_llm_provider
from receptionist.config import get_settings

DEFAULT_POLICY = (
    "You are a warm, concise dental clinic receptionist. "
    "Speak short spoken sentences in the caller's language. "
    "Say an appointment is confirmed only after booking succeeds."
)


async def entrypoint(ctx: Any) -> None:
    settings = get_settings()
    llm = build_llm_provider(settings)
    if llm is None:
        raise RuntimeError("LLM not configured (set LLM_PROVIDER + key)")

    language = getattr(settings, "livekit_language", "en-IN")

    await ctx.connect()
    agent = build_voice_agent(
        settings=settings, llm_provider=llm,
        system_prompt=DEFAULT_POLICY, language=language,
    )
    session: voice.AgentSession = voice.AgentSession()
    await session.start(agent, room=ctx.room)


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
