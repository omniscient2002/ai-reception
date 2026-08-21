from typing import Protocol

from receptionist.ports.canonical import CallLegRef, CallRoute, NumberRef


class TelephonyProvider(Protocol):
    """PSTN carriage (doc §18). Numbers, call routing, transfers, playback."""

    async def purchase_number(self, area: str) -> NumberRef:
        ...

    async def set_route(self, number: NumberRef, route: CallRoute) -> None:
        ...

    async def transfer(self, leg: CallLegRef, dest_e164: str) -> None:
        ...

    async def play_audio(self, leg: CallLegRef, audio_url: str) -> None:
        ...
