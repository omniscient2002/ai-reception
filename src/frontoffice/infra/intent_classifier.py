"""Deterministic keyword-based intent classifier (no LLM required).

Structured intent classification with an explicit confidence score. The engine gates
consequential actions on confidence; low/zero confidence is escalated or clarified, never
acted upon. Strong, action-specific keywords (cancel, complaint, transfer, …) outweigh generic
ones (appointment, book) so "cancel my appointment" classifies as cancellation, not booking.
"""

from __future__ import annotations

from frontoffice.domain.intent import Intent, IntentClassification

_KEYWORDS: dict[Intent, tuple[str, ...]] = {
    Intent.APPOINTMENT_REQUEST: ("book", "appointment", "schedule", "reserve", "slot", "checkup", "see the doctor"),
    Intent.APPOINTMENT_CHANGE: ("reschedule", "change my appointment", "move my appointment", "another time"),
    Intent.APPOINTMENT_CANCEL: ("cancel", "cancellation"),
    Intent.FAQ: ("what", "how", "do you", "hours", "price", "cost", "location", "address", "open", "close", "closing"),
    Intent.LEAD_INQUIRY: ("new patient", "become a patient", "sign up", "register", "pricing", "plans"),
    Intent.CUSTOMER_LOOKUP: ("my appointment", "my booking", "my visit", "look up", "existing appointment"),
    Intent.CALLBACK_REQUEST: ("call me back", "callback", "return my call", "call back"),
    Intent.TRANSFER_REQUEST: ("talk to a human", "speak to someone", "representative", "agent", "transfer", "real person"),
    Intent.PAYMENT_REQUEST: ("pay", "payment", "bill", "invoice", "charge", "refund"),
    Intent.COMPLAINT: ("complaint", "complain", "unhappy", "frustrated", "angry", "bad service", "disappointed"),
    Intent.GENERAL_INQUIRY: ("hello", "hi", "thanks", "thank you", "good morning", "good afternoon"),
}

_STRONG: frozenset[str] = frozenset({
    "cancel", "cancellation", "reschedule", "change my appointment", "move my appointment",
    "complaint", "complain", "refund", "pay", "payment", "transfer",
    "talk to a human", "speak to someone", "call me back", "callback",
})


def classify(text: str) -> IntentClassification:
    """Classify caller text into a structured intent with confidence."""
    lowered = text.lower()
    scores: dict[Intent, int] = {}
    evidence: dict[Intent, set[str]] = {}
    for intent, keywords in _KEYWORDS.items():
        matched = {kw for kw in keywords if kw in lowered}
        if matched:
            weight = sum(2 if kw in _STRONG else 1 for kw in matched)
            scores[intent] = weight
            evidence[intent] = matched

    if not scores:
        return IntentClassification(Intent.UNKNOWN, 0.0)

    best, best_score = max(scores.items(), key=lambda kv: kv[1])
    second = max((s for i, s in scores.items() if i is not best), default=0)

    confidence = min(0.9, 0.5 + 0.15 * best_score)
    if best_score == second:
        confidence = min(confidence, 0.6)  # ambiguous tie → lower confidence
    return IntentClassification(best, round(confidence, 2), frozenset(evidence[best]))
