from typing import Protocol

from receptionist.ports.canonical import TranscribeConfig, Transcript


class STTProvider(Protocol):
    """Speech-to-text (doc §20). One-shot transcription of a finished audio
    buffer; streaming is a later refinement behind the same port."""

    async def transcribe(self, audio: bytes, cfg: TranscribeConfig) -> Transcript:
        ...
