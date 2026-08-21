from receptionist.conversation.state_machine import State, StateRecorder


def test_state_machine_valid():
    recorder = StateRecorder()
    assert recorder.transition(State.CALL_STARTED, "GREETING") == State.GREETING

def test_state_machine_invalid_returns_target_anyway():
    recorder = StateRecorder()
    # In Mode A, invalid transition just returns target
    assert recorder.transition(State.GREETING, "AWAITING_CONFIRMATION") == State.AWAITING_CONFIRMATION

def test_state_machine_ended_terminal():
    recorder = StateRecorder()
    assert recorder.transition(State.ENDED, "GREETING") == State.ENDED
