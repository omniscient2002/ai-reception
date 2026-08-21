from enum import Enum

import structlog

logger = structlog.get_logger(__name__)

class State(str, Enum):
    CALL_STARTED = "CALL_STARTED"
    GREETING = "GREETING"
    IDENTIFYING_INTENT = "IDENTIFYING_INTENT"
    COLLECTING_DETAILS = "COLLECTING_DETAILS"
    CHECKING_AVAILABILITY = "CHECKING_AVAILABILITY"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    EXECUTING_ACTION = "EXECUTING_ACTION"
    CONFIRMING_RESULT = "CONFIRMING_RESULT"
    ANSWERING_FAQ = "ANSWERING_FAQ"
    CLARIFYING = "CLARIFYING"
    HANDOFF = "HANDOFF"
    ENDING = "ENDING"
    ENDED = "ENDED"
    FAILED = "FAILED"

TRANSITIONS: dict[State, frozenset[State]] = {
    State.CALL_STARTED: frozenset([State.GREETING, State.FAILED, State.HANDOFF]),
    State.GREETING: frozenset([State.IDENTIFYING_INTENT, State.ANSWERING_FAQ, State.FAILED, State.HANDOFF]),
    State.IDENTIFYING_INTENT: frozenset([State.COLLECTING_DETAILS, State.ANSWERING_FAQ, State.FAILED, State.HANDOFF, State.CLARIFYING, State.ENDING]),
    State.COLLECTING_DETAILS: frozenset([State.CHECKING_AVAILABILITY, State.EXECUTING_ACTION, State.CLARIFYING, State.FAILED, State.HANDOFF]),
    State.CHECKING_AVAILABILITY: frozenset([State.AWAITING_CONFIRMATION, State.CLARIFYING, State.FAILED, State.HANDOFF]),
    State.AWAITING_CONFIRMATION: frozenset([State.EXECUTING_ACTION, State.CHECKING_AVAILABILITY, State.CLARIFYING, State.FAILED, State.HANDOFF]),
    State.EXECUTING_ACTION: frozenset([State.CONFIRMING_RESULT, State.FAILED, State.HANDOFF]),
    State.CONFIRMING_RESULT: frozenset([State.IDENTIFYING_INTENT, State.ENDING, State.FAILED, State.HANDOFF]),
    State.ANSWERING_FAQ: frozenset([State.IDENTIFYING_INTENT, State.ENDING, State.FAILED, State.HANDOFF]),
    State.CLARIFYING: frozenset([State.IDENTIFYING_INTENT, State.COLLECTING_DETAILS, State.FAILED, State.HANDOFF]),
    State.ENDING: frozenset([State.ENDED, State.FAILED, State.HANDOFF]),
    State.HANDOFF: frozenset([]),
    State.ENDED: frozenset([]),
    State.FAILED: frozenset([]),
}

# Any state can transition to FAILED or HANDOFF
for st, allowed in TRANSITIONS.items():
    if st not in (State.ENDED, State.FAILED, State.HANDOFF):
        s = set(allowed)
        s.add(State.FAILED)
        s.add(State.HANDOFF)
        TRANSITIONS[st] = frozenset(s)

class StateRecorder:
    def transition(self, current: State, event: str) -> State:
        # In Mode A, we don't strictly enforce event-driven state machine transitions from the webhook
        # Just map event to state best-effort and check transitions
        # Here we just assume 'event' is the target state string for simplicity
        target = State(event)
        
        if current == State.ENDED:
            logger.info("late_arrival", current=current, target=target)
            return current
            
        allowed = TRANSITIONS.get(current, frozenset())
        if target not in allowed:
            logger.warning("invalid_transition", current=current, target=target)
            # return fallback (just return target anyway in Mode A)
            return target
            
        return target
