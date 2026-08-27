"""The conversation orchestrator: intent → decision → tool → authoritative result → reply.

This is the single place the engine decides what to do with a turn. It never mutates
authoritative state directly and never fabricates success: replies are built strictly from
authoritative tool results, and consequential actions happen only after classification,
confidence gating, and authorization.

Conversation state is fenced with optimistic concurrency: each turn is applied with a
compare-and-set on the session version, so a concurrent turn cannot silently overwrite
newer memory/state.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from frontoffice.domain.caller import CallerResolution
from frontoffice.domain.errors import FrontOfficeError
from frontoffice.domain.escalation import EscalationReason
from frontoffice.domain.intent import Intent, IntentClassification
from frontoffice.domain.memory import ConversationMemory, Fact, FactSource
from frontoffice.domain.session import ConversationSession, ConversationState
from frontoffice.domain.tool import ToolRequest, ToolResult, ToolStatus
from frontoffice.domain.turn import ConversationEvent, TurnOutcome
from frontoffice.ports import (
    CallerRepository,
    ConversationRepository,
    IntentClassifier,
    KnowledgeRepository,
    ToolExecutor,
    ToolRegistry,
)

_KNOWLEDGE_INTENTS = frozenset({Intent.FAQ, Intent.GENERAL_INQUIRY, Intent.LEAD_INQUIRY})

_BOOKING_RE = re.compile(r"doctor[-_ ]?(?P<resource>\w+)|(?P<date>\d{4}-\d{2}-\d{2})|(?P<time>\d{2}:\d{2})")


@dataclass(frozen=True)
class _Turn:
    """The result of processing a turn: the final session state + the reply outcome."""

    session: ConversationSession
    outcome: TurnOutcome


class ConversationService:
    def __init__(
        self,
        *,
        conversations: ConversationRepository,
        knowledge: KnowledgeRepository,
        callers: CallerRepository,
        classifier: IntentClassifier,
        tools: ToolRegistry,
        executor: ToolExecutor,
        agent_version: str = "1.0",
        confidence_threshold: float = 0.7,
        max_low_confidence: int = 2,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._conversations = conversations
        self._knowledge = knowledge
        self._callers = callers
        self._classifier = classifier
        self._tools = tools
        self._executor = executor
        self._agent_version = agent_version
        self._threshold = confidence_threshold
        self._max_low_confidence = max_low_confidence
        self._now = now or (lambda: datetime.now(UTC))

    async def start(
        self,
        tenant_id: uuid.UUID,
        business_id: uuid.UUID | None,
        channel: str,
        caller_phone: str | None = None,
    ) -> ConversationSession:
        session = ConversationSession(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            business_id=business_id,
            channel=channel,
            state=ConversationState.INITIALIZING,
            agent_version=self._agent_version,
        ).transition(ConversationState.GREETING)

        if caller_phone is not None:
            resolution = await self._callers.resolve(tenant_id, "phone", caller_phone)
            if resolution.resolution is CallerResolution.KNOWN:
                session = replace(session, caller=resolution.single)
            elif resolution.resolution is CallerResolution.MULTIPLE:
                session = _with_memory(session, _remember(session.memory, "caller_ambiguity", caller_phone, FactSource.USER_PROVIDED))

        await self._conversations.save(session)
        await self._emit(session, "state", {"state": session.state.value})
        return session

    async def handle_turn(self, tenant_id: uuid.UUID, session_id: uuid.UUID, caller_text: str) -> TurnOutcome:
        try:
            session = await self._conversations.load(session_id)
        except Exception:
            return TurnOutcome("I'm sorry, something went wrong. Please try again.", ConversationState.FAILED)
        if session is None or session.tenant_id != tenant_id:
            raise FrontOfficeError("unknown or cross-tenant conversation session")

        try:
            turn = await self._process(session, caller_text)
        except Exception as exc:  # failure containment — never escape uncontrolled
            await self._emit(session, "failed", {"error": str(exc)})
            return TurnOutcome("I'm sorry, something went wrong. Let me connect you with a colleague.",
                               ConversationState.FAILED)

        # Optimistic-concurrency fence: apply only if no concurrent turn committed meanwhile.
        saved = await self._conversations.save_optimistic(turn.session, session.version)
        if not saved:
            return TurnOutcome("One moment — could you say that again?", turn.session.state)

        await self._emit(turn.session, "turn", {"state": turn.session.state.value})
        return turn.outcome

    async def _process(self, session: ConversationSession, caller_text: str) -> _Turn:
        if session.is_terminal:
            return _Turn(session, TurnOutcome("This conversation has already ended.", session.state))

        # Continuation of an in-progress booking: caller provides details, not a fresh intent.
        if session.state is ConversationState.COLLECTING_INFORMATION and _extract_booking(caller_text):
            return await self._handle_booking(session, session.memory,
                                              IntentClassification(Intent.APPOINTMENT_REQUEST, 1.0), caller_text)

        session = _enter(session)
        classification = self._classifier(caller_text)
        memory = _remember(session.memory, "last_caller_text", caller_text, FactSource.USER_PROVIDED)
        await self._emit(session, "intent", {
            "intent": classification.intent.value,
            "confidence": classification.confidence,
            "evidence": sorted(classification.evidence),
        })

        if classification.intent is Intent.TRANSFER_REQUEST:
            return await self._escalate(session, memory, classification, EscalationReason.CALLER_REQUEST)
        if classification.intent is Intent.COMPLAINT:
            return await self._escalate(session, memory, classification, EscalationReason.SENSITIVE_REQUEST)
        if classification.intent is Intent.PAYMENT_REQUEST:
            return await self._escalate(session, memory, classification, EscalationReason.POLICY_RESTRICTION)

        if classification.intent is Intent.UNKNOWN or classification.confidence < self._threshold:
            return await self._low_confidence(session, memory, classification)

        if classification.intent in _KNOWLEDGE_INTENTS:
            return await self._answer_from_knowledge(session, memory, classification, caller_text)

        if classification.intent is Intent.APPOINTMENT_REQUEST:
            return await self._handle_booking(session, memory, classification, caller_text)

        # change/cancel/lead/callback not yet wired to the spine → conservative escalation.
        return await self._escalate(session, memory, classification, EscalationReason.POLICY_RESTRICTION)

    # --- intent handlers ---

    async def _answer_from_knowledge(self, session: ConversationSession, memory: ConversationMemory,
                                     classification: IntentClassification, caller_text: str) -> _Turn:
        kind = "hours" if ("hour" in caller_text.lower() or "open" in caller_text.lower()) else "faq"
        result = await self._executor.execute(
            ToolRequest("business.lookup", {"kind": kind}, session.tenant_id, uuid.uuid4().hex),
            permissions=frozenset({"knowledge.read"}),
        )
        await self._emit(session, "tool_result", {"name": "business.lookup", "status": result.status.value})

        if result.succeeded:
            items = (result.payload or {}).get("items", [])
            text = items[0]["value"] if items else "I couldn't find that."
            state = session.transition(ConversationState.CONFIRMING_RESULT)
            fact = Fact(f"knowledge.{kind}", text, FactSource.VERIFIED_BUSINESS)
            memory = _remember(memory, fact.key, fact.value, fact.source)
            return _Turn(replace(state, memory=memory),
                         TurnOutcome(text, state.state, classification.intent, tool_result=result, facts=(fact,)))
        return await self._escalate(session, memory, classification, EscalationReason.TOOL_FAILURE,
                                    reply="I'm not sure about that — let me connect you with a colleague.")

    async def _handle_booking(self, session: ConversationSession, memory: ConversationMemory,
                              classification: IntentClassification, caller_text: str) -> _Turn:
        facts = _extract_booking(caller_text) or _booking_ready(memory)
        if facts is None:
            state = session.transition(ConversationState.COLLECTING_INFORMATION)
            return _Turn(replace(state, memory=memory),
                         TurnOutcome("When would you like to come in, and with which doctor?",
                                     state.state, classification.intent))

        executing = session.transition(ConversationState.EXECUTING_ACTION)
        args = {"resource_id": facts["resource_id"], "window_start": facts["window_start"], "window_end": facts["window_end"]}
        result = await self._executor.execute(
            ToolRequest("booking.request", args, session.tenant_id, uuid.uuid4().hex),
            permissions=frozenset({"booking.write"}),
        )
        await self._emit(session, "tool_result", {"name": "booking.request", "status": result.status.value})
        reply = _booking_reply(result)
        if result.succeeded:
            state = executing.transition(ConversationState.CONFIRMING_RESULT)
            memory = _remember(memory, "booking.result", result.status.value, FactSource.TOOL_RESULT)
            return _Turn(replace(state, memory=memory),
                         TurnOutcome(reply, state.state, classification.intent, tool_result=result,
                                     facts=(Fact("booking.result", result.status.value, FactSource.TOOL_RESULT),)))
        memory = _remember(memory, "booking.result", result.status.value, FactSource.MODEL_ASSUMPTION)
        return await self._escalate(executing, memory, classification, EscalationReason.TOOL_FAILURE, reply=reply)

    async def _low_confidence(self, session: ConversationSession, memory: ConversationMemory,
                              classification: IntentClassification) -> _Turn:
        streak = _streak(memory) + 1
        memory = _remember(memory, "low_confidence_streak", streak, FactSource.USER_PROVIDED)
        if streak >= self._max_low_confidence:
            return await self._escalate(session, memory, classification, EscalationReason.REPEATED_MISUNDERSTANDING,
                                        reply="I'm having trouble understanding — let me get someone to help you.")
        state = session.transition(ConversationState.UNDERSTANDING_INTENT)
        return _Turn(replace(state, memory=memory),
                     TurnOutcome("I'm sorry, could you say that a little differently?", state.state, classification.intent))

    async def _escalate(self, session: ConversationSession, memory: ConversationMemory,
                        classification: IntentClassification, reason: EscalationReason,
                        reply: str | None = None) -> _Turn:
        await self._emit(session, "escalation", {"reason": reason.value})
        ended = _terminate(session.transition(ConversationState.ESCALATING), reason.value)
        ended = replace(ended, memory=memory)
        await self._emit(ended, "terminated", {"reason": ended.termination_reason})
        return _Turn(ended, TurnOutcome(reply or "I'll connect you with a member of our team.",
                                        ended.state, classification.intent, escalation=reason))

    # --- observability ---

    async def _emit(self, session: ConversationSession, kind: str, payload: dict[str, Any]) -> None:
        await self._conversations.append_event(ConversationEvent(
            id=uuid.uuid4(), tenant_id=session.tenant_id, session_id=session.id,
            kind=kind, payload=payload,
        ))


# --- pure helpers ---


def _remember(memory: ConversationMemory, key: str, value: Any, source: FactSource) -> ConversationMemory:
    return memory.remember(key, value, source)


def _with_memory(session: ConversationSession, memory: ConversationMemory) -> ConversationSession:
    return replace(session, memory=memory)


def _enter(session: ConversationSession) -> ConversationSession:
    """Entry transition: a new caller utterance resumes from any rest state into understanding."""
    if session.state in (ConversationState.GREETING, ConversationState.IDENTIFYING,
                         ConversationState.CONFIRMING_RESULT, ConversationState.COLLECTING_INFORMATION):
        return session.transition(ConversationState.UNDERSTANDING_INTENT)
    return session


def _streak(memory: ConversationMemory) -> int:
    fact = memory.get("low_confidence_streak")
    return int(fact.value) if fact is not None else 0


def _terminate(session: ConversationSession, reason: str) -> ConversationSession:
    return session.terminate(ConversationState.COMPLETED, f"escalated:{reason}")


def _extract_booking(text: str) -> dict[str, str] | None:
    resource = date = time = None
    for m in _BOOKING_RE.finditer(text):
        if m.group("resource") and resource is None:
            resource = m.group("resource")
        elif m.group("date") and date is None:
            date = m.group("date")
        elif m.group("time") and time is None:
            time = m.group("time")
    if resource and date and time:
        return {"resource_id": resource, "window_start": f"{date}T{time}:00", "window_end": f"{date}T{time}:30"}
    return None


def _booking_ready(memory: ConversationMemory) -> dict[str, str] | None:
    resource = memory.get("booking.resource_id")
    start = memory.get("booking.window_start")
    end = memory.get("booking.window_end")
    if resource and start and end:
        return {"resource_id": resource.value, "window_start": start.value, "window_end": end.value}
    return None


def _booking_reply(result: ToolResult) -> str:
    """The zero-fabrication gate: a confirmation code is spoken only from an authoritative result."""
    if result.succeeded:
        code = (result.payload or {}).get("confirmation_code")
        if code:
            return f"You're confirmed. Your confirmation code is {code}."
        return "That's done for you."
    if result.status is ToolStatus.TIMEOUT:
        return "That's taking a little longer than expected — let me check and get back to you."
    return "I wasn't able to complete that booking."
