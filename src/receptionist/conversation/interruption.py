"""Barge-in cancellation signal (Phase 13).

Independent channels (VAD/TTS/LLM/playback) share one ``Interruption``; when the caller starts
speaking, any channel requests cancellation and in-flight work checks ``cancelled`` to abort
without side effects.
"""

from __future__ import annotations

import asyncio


class Interruption:
    """A one-shot cancel signal (asyncio.Event backed)."""

    def __init__(self) -> None:
        self._event = asyncio.Event()

    def request(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    async def wait(self) -> None:
        await self._event.wait()
