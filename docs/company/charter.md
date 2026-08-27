# Company Charter

## Mission
Operate an India-first, multi-tenant AI voice receptionist that reliably answers, schedules, informs,
and escalates — starting with dental clinics — while keeping the business in control of its own
domain, scheduling, conversation, tools, audit, and billing.

## Product purpose
A provider-independent conversation platform: we own decision-making (domain, scheduling, state,
tools, audit, billing) and treat voice/LLM/STT/TTS/telephony providers as swappable adapters.

## Quality philosophy
- Correctness first: the database is the source of truth; the model requests, never writes.
- Evidence over confidence: nothing is tested, fixed, working, or secure without executed proof.
- Safety over fluency: never speak 'confirmed' without a committed transaction.

## Customer and caller priorities
1. Callers: fast, natural, understandable conversations; correct bookings; a clear path to a human.
2. Business staff: an aid, not a burden — accurate bookings, no double-booking, no fake confirmations.
3. Administrators: multi-tenant isolation, auditability, and observability.

## Engineering principles
- Inspect before modifying; evidence before assumptions; distinguish facts from inference.
- Modularity without unnecessary complexity; provider integrations behind `ports/`.
- Telephony, STT, LLM, TTS, and playback are separate failure boundaries.
- Security is a design input, not a cleanup task (RLS, server-derived tenant identity, webhook
  signatures).
- Ship iteratively with tests, review, and documentation as part of done.