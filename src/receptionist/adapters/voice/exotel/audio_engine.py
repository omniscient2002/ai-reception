"""Audio engine for the live voice path (Phase 11): PCM buffering, amplitude VAD, and
adaptive end-of-turn detection for one call.

Pure and deterministic (no I/O), extracted from the inline content-based VAD in
``AgentStreamSession`` so it is unit-testable and so the pipeline can later consume the
confidence signal (speculation / latency controller). End-of-turn is declared when trailing
silence reaches the configured threshold (the conservative floor); ``early_end_ratio`` < 1.0
allows an *adaptive* earlier cut at ``trailing_silence >= silence_samples * early_end_ratio``.
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass

_DEFAULT_VOICE_THRESHOLD = 500


@dataclass(frozen=True)
class EndOfTurn:
    """Verdict for one fed PCM chunk."""

    ended: bool
    confidence: float
    trailing_silence_ms: int


class AudioEngine:
    """Owns buffering, VAD, and adaptive end-of-turn for one call."""

    def __init__(
        self,
        *,
        sample_rate: int = 16000,
        silence_ms: int = 500,
        voice_threshold: int = _DEFAULT_VOICE_THRESHOLD,
        early_end_ratio: float = 1.0,
    ) -> None:
        if not 0.0 < early_end_ratio <= 1.0:
            raise ValueError("early_end_ratio must be in (0, 1]")
        self.sample_rate = sample_rate
        self.silence_ms = silence_ms
        self.voice_threshold = voice_threshold
        self.early_end_ratio = early_end_ratio
        self._buffer = bytearray()
        self._had_voice = False
        self._trailing_silence = 0
        self._end_signaled = False

    @property
    def silence_samples(self) -> int:
        return max(1, self.silence_ms * self.sample_rate // 1000)

    def buffered_bytes(self) -> int:
        return len(self._buffer)

    def has_audio(self) -> bool:
        return len(self._buffer) > 0

    @property
    def has_voice(self) -> bool:
        """True once voice has been detected in the current turn."""
        return self._had_voice

    @property
    def ended(self) -> bool:
        """True once end-of-turn has been signalled for the current turn."""
        return self._end_signaled

    def drain(self) -> bytes:
        """Return and clear the buffered PCM (the turn's audio)."""
        pcm = bytes(self._buffer)
        self._buffer = bytearray()
        return pcm

    def feed(self, payload: bytes) -> EndOfTurn:
        """Feed a PCM chunk; return the end-of-turn verdict for this chunk."""
        self._buffer.extend(payload)
        if self._has_voice(payload):
            self._had_voice = True
            self._trailing_silence = 0
        else:
            self._trailing_silence += len(payload) // 2  # 16-bit mono samples

        confidence = min(1.0, self._trailing_silence / self.silence_samples)
        trailing_ms = self._trailing_silence * 1000 // max(1, self.sample_rate)

        ended = False
        if self._had_voice and not self._end_signaled and confidence >= self.early_end_ratio:
            self._end_signaled = True
            ended = True
        return EndOfTurn(ended=ended, confidence=confidence, trailing_silence_ms=trailing_ms)

    def reset(self) -> None:
        """Reset turn-detection state (buffer is drained separately via :meth:`drain`)."""
        self._had_voice = False
        self._trailing_silence = 0
        self._end_signaled = False

    def mark_ended(self) -> None:
        """Mark the current turn as ended (used by the caller when an *adaptive*
        early end-of-turn fires before the conservative silence threshold)."""
        self._end_signaled = True

    def reset_end(self) -> None:
        """Clear the end-of-turn signal so it can be re-evaluated (used by the
        caller to briefly *delay* EoT while waiting for a better interim)."""
        self._end_signaled = False

    def _has_voice(self, payload: bytes) -> bool:
        samples = array("h")
        samples.frombytes(payload)
        return any(abs(s) > self.voice_threshold for s in samples)
