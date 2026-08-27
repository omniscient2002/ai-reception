"""Unit tests for the front-office domain (pure, no I/O)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from frontoffice.domain.errors import IllegalTransition
from frontoffice.domain.intent import Intent
from frontoffice.domain.memory import ConversationMemory, FactSource
from frontoffice.domain.session import ConversationSession, ConversationState
from frontoffice.infra.intent_classifier import classify
from frontoffice.infra.tool_executor import validate_arguments


def _session(state: ConversationState = ConversationState.INITIALIZING) -> ConversationSession:
    return ConversationSession(id=uuid4(), tenant_id=uuid4(), business_id=uuid4(),
                               channel="voice", state=state, agent_version="1.0")


# --- conversation state machine ---

def test_legal_transitions_apply() -> None:
    s = _session(ConversationState.INITIALIZING)
    assert s.transition(ConversationState.GREETING).state is ConversationState.GREETING
    s2 = _session(ConversationState.GREETING).transition(ConversationState.UNDERSTANDING_INTENT)
    assert s2.state is ConversationState.UNDERSTANDING_INTENT


def test_illegal_transition_rejected() -> None:
    s = _session(ConversationState.COMPLETED)
    with pytest.raises(IllegalTransition):
        s.transition(ConversationState.GREETING)
    with pytest.raises(IllegalTransition):
        _session(ConversationState.GREETING).transition(ConversationState.COMPLETED)


def test_terminal_states_cannot_leave() -> None:
    for terminal in (ConversationState.COMPLETED, ConversationState.FAILED):
        assert _session(terminal).is_terminal
        with pytest.raises(IllegalTransition):
            _session(terminal).transition(ConversationState.UNDERSTANDING_INTENT)


def test_terminate_records_reason() -> None:
    s = _session(ConversationState.ESCALATING).terminate(ConversationState.COMPLETED, "escalated:low_confidence")
    assert s.state is ConversationState.COMPLETED
    assert s.termination_reason == "escalated:low_confidence"


def test_terminate_to_non_terminal_rejected() -> None:
    with pytest.raises(IllegalTransition):
        _session(ConversationState.ESCALATING).terminate(ConversationState.UNDERSTANDING_INTENT, "x")


def test_transition_bumps_version() -> None:
    s = _session(ConversationState.INITIALIZING)
    assert s.version == 0
    assert s.transition(ConversationState.GREETING).version == 1
    assert s.transition(ConversationState.GREETING).transition(ConversationState.UNDERSTANDING_INTENT).version == 2


# --- intent classification ---

def test_classify_booking_request() -> None:
    c = classify("I want to book an appointment")
    assert c.intent is Intent.APPOINTMENT_REQUEST
    assert c.confidence >= 0.7


def test_classify_faq() -> None:
    c = classify("what are your opening hours?")
    assert c.intent is Intent.FAQ


def test_classify_complaint() -> None:
    assert classify("I want to file a complaint").intent is Intent.COMPLAINT


def test_classify_transfer_request() -> None:
    assert classify("let me talk to a human").intent is Intent.TRANSFER_REQUEST


def test_classify_unknown_is_low_confidence() -> None:
    c = classify("xyzzy plugh frobnicate")
    assert c.intent is Intent.UNKNOWN
    assert c.confidence == 0.0


def test_classify_cancel() -> None:
    assert classify("I need to cancel my appointment").intent is Intent.APPOINTMENT_CANCEL


def test_classify_confidence_bounds() -> None:
    for text in ("book", "what", "hello"):
        c = classify(text)
        assert 0.0 <= c.confidence <= 1.0


# --- memory provenance ---

def test_memory_provenance_and_verified_facts() -> None:
    m = ConversationMemory()
    m = m.remember("name", "Alice", FactSource.USER_PROVIDED)
    m = m.remember("hours", "9 to 5", FactSource.VERIFIED_BUSINESS)
    m = m.remember("booking_code", "DM-1", FactSource.TOOL_RESULT)
    m = m.remember("assumption", "probably wants morning", FactSource.MODEL_ASSUMPTION)

    assert m.get("name").is_verified is False
    assert m.get("assumption").is_verified is False
    assert m.get("hours").is_verified is True
    assert m.get("booking_code").is_verified is True
    assert m.verified_facts() == {"hours": "9 to 5", "booking_code": "DM-1"}


# --- tool argument validation ---

_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["hours", "faq"]},
        "key": {"type": "string"},
        "count": {"type": "integer"},
    },
    "required": ["kind"],
}


def test_validate_valid_arguments() -> None:
    args, err = validate_arguments(_SCHEMA, {"kind": "hours", "count": 2})
    assert err is None and args is not None


def test_validate_missing_required() -> None:
    _args, err = validate_arguments(_SCHEMA, {})
    assert err is not None and "missing required" in err


def test_validate_unknown_field() -> None:
    _args, err = validate_arguments(_SCHEMA, {"kind": "hours", "surprise": 1})
    assert err is not None and "unknown fields" in err


def test_validate_wrong_type() -> None:
    _args, err = validate_arguments(_SCHEMA, {"kind": "hours", "count": "two"})
    assert err is not None and "must be integer" in err


def test_validate_bad_enum() -> None:
    _args, err = validate_arguments(_SCHEMA, {"kind": "bogus"})
    assert err is not None and "must be one of" in err


def test_validate_non_dict() -> None:
    _args, err = validate_arguments(_SCHEMA, ["not", "a", "dict"])
    assert err is not None
