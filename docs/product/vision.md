# Product Vision

An India-first, multi-tenant AI voice receptionist that answers every call, schedules correctly,
informs accurately, and escalates when needed — starting with dental clinics — while the business
keeps ownership of its domain, scheduling, conversation state, tools, audit, and billing.

## North star
A caller should be able to book or get answers in their own language as naturally as speaking to a
receptionist — and never be told something is confirmed when it is not.

## Pillars
1. **Correctness** — no double-booking, no fabricated confirmations; business truth from Postgres.
2. **Language** — serve the caller's language/code-mixing across the supported set (en/hi/mr/bn/ta/te/kn/ml/gu/pa/or/ur).
3. **Provider independence** — LLM/STT/TTS/telephony/billing/calendar are swappable adapters.
4. **Multi-tenancy** — four-layer isolation with server-derived tenant identity.
5. **Observability** — every call answerable from logs/metrics.

## Non-goals (for now)
- Replacing human staff entirely; a human escalation path is always available.
- Building a general voice-agent framework beyond the receptionist use case.