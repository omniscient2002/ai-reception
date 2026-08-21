from typing import Protocol

from receptionist.ports.canonical import SynthesizedAudio, VoiceSpec


class TTSProvider(Protocol):
    """Text-to-speech (doc §21). Returns synthesized audio bytes."""

    async def synthesize(self, text: str, voice: VoiceSpec) -> SynthesizedAudio:
        ...
