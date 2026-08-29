"""Unit tests for the Phase 11 audio engine, deadline, and fallback ladder."""

from __future__ import annotations

import struct

import pytest

from receptionist.adapters.voice.exotel.audio_engine import AudioEngine
from receptionist.conversation.deadline import TurnDeadline
from receptionist.conversation.fallback import degraded_reply


def _voice_chunk() -> bytes:
    return struct.pack("<320h", *([3000] * 320))


def _silence_chunk() -> bytes:
    return b"\x00\x00" * 320


def _engine(silence_ms: int = 800, **kw) -> AudioEngine:
    return AudioEngine(sample_rate=16000, silence_ms=silence_ms, **kw)


# --- AudioEngine: VAD / end-of-turn ---


def test_engine_triggers_after_trailing_silence():
    engine = _engine()
    assert engine.feed(_voice_chunk()).ended is False
    for _ in range(39):
        assert engine.feed(_silence_chunk()).ended is False
    verdict = engine.feed(_silence_chunk())
    assert verdict.ended is True
    assert verdict.confidence == 1.0


def test_engine_signals_ready_only_once_per_turn():
    engine = _engine()
    engine.feed(_voice_chunk())
    for _ in range(39):
        engine.feed(_silence_chunk())
    assert engine.feed(_silence_chunk()).ended is True
    for _ in range(10):
        assert engine.feed(_silence_chunk()).ended is False


def test_engine_ignores_silence_before_any_voice():
    engine = _engine()
    for _ in range(50):
        assert engine.feed(_silence_chunk()).ended is False


def test_engine_drain_and_reset():
    engine = _engine()
    engine.feed(_voice_chunk())
    assert engine.has_audio() and engine.buffered_bytes() > 0
    pcm = engine.drain()
    assert pcm == _voice_chunk()
    assert not engine.has_audio()
    # reset() re-arms turn detection without touching the (now empty) buffer.
    engine.reset()
    assert engine.feed(_silence_chunk()).ended is False


def test_engine_adaptive_early_end_ratio():
    # With a 0.5 ratio the turn ends at half the conservative silence threshold.
    engine = _engine(early_end_ratio=0.5)
    engine.feed(_voice_chunk())
    verdict = None
    for _ in range(20):
        verdict = engine.feed(_silence_chunk())
    assert verdict is not None and verdict.ended is True  # 20*320 = 6400 >= 0.5*12800
    # Conservative engine (ratio=1.0) does not end at 20 chunks.
    conservative = _engine()
    conservative.feed(_voice_chunk())
    for _ in range(20):
        assert conservative.feed(_silence_chunk()).ended is False


def test_engine_confidence_grows_with_silence():
    engine = _engine()
    engine.feed(_voice_chunk())
    confidences = [engine.feed(_silence_chunk()).confidence for _ in range(40)]
    assert confidences == sorted(confidences)
    assert confidences[-1] == 1.0


def test_engine_rejects_invalid_early_end_ratio():
    with pytest.raises(ValueError):
        AudioEngine(early_end_ratio=1.5)
    with pytest.raises(ValueError):
        AudioEngine(early_end_ratio=0.0)


# --- TurnDeadline ---


def test_deadline_reports_remaining_and_not_expired():
    d = TurnDeadline(1000.0)
    assert d.budget_ms == 1000.0
    assert not d.expired()
    assert 0.0 <= d.remaining_ms() <= 1000.0


def test_deadline_rejects_non_positive_budget():
    with pytest.raises(ValueError):
        TurnDeadline(0)
    with pytest.raises(ValueError):
        TurnDeadline(-5)


# --- fallback ladder ---


def test_degraded_reply_is_truthful_and_non_committal():
    for stage in ("stt", "llm", "tts", "deadline"):
        reply = degraded_reply(stage)
        assert reply.strip()
        assert "confirmed" not in reply.lower()


def test_degraded_reply_unknown_stage_falls_back_to_filler():
    assert degraded_reply("nonsense") == degraded_reply("llm")
