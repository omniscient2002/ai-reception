# 5. Memory, workflow, human-in-the-loop, multi-channel

## §11. Memory architecture

| Scope | What | Validation | Retention | Confidence | Injection defense |
|---|---|---|---|---|---|
| **Session** | current conversation turns, entities, pending actions | none needed (ephemeral) | end of call | high | already sandboxed |
| **Customer** | name, preferences, history, "prefers evening", car model | written via *validated extraction* (into typed fields), never raw LLM prose | tenant policy / DPDP | tagged `verified`/`inferred` | treated as untrusted input |
| **Business** | stable facts, policies, procedures | curated (imported/edited by staff) | until changed | authoritative | staff-authored, reviewable |
| **Operational** | recent events, open items, pending callbacks | derived from real events (system-of-record), not LLM-written | short TTL | high (derived) | none (machine-generated) |

### Key rules

- **Memory is injected, never trusted.** Customer memory enters the prompt in a *marked, isolated*
  section; it can inform tone/context but **never** supply tool arguments (a customer can't poison a
  phone number into a booking). Malicious instructions stored in memory are inert because (a) memory
  is not executed, and (b) it can never cross the capability gate.
- **Confidence:** `verified` (extracted from a committed, confirmed interaction) vs `inferred`
  (model guessed). Only `verified` facts influence actions; `inferred` facts influence phrasing only.
- **Deletion/privacy:** every memory row is tenant-scoped with RLS, erasable on customer request
  (DPDP erasure), excluded from the "forget me" boundary.
- **Operational memory is derived, not remembered:** pending callbacks, unresolved tickets, and
  recent events are *computed* from events/entities — never "stored as the AI's recollection" (which
  drifts and lies).

## §12. Workflow / automation engine

**Durable, stateful, event-driven.** Steps are idempotent; the workflow is a state machine persisted
in Postgres.

Primitives: `WHEN` (event/time trigger) · `IF/ELSE` · `WAIT UNTIL` (durable timer) · `RETRY`
(backoff) · `PARALLEL` · `LOOP` · `CALL AI` · `CALL TOOL` · `ASK HUMAN` (approval/task) ·
`CREATE TASK` · `SEND MESSAGE` · `MAKE CALL` · `END`.

```text
lead.created
  → WAIT 10m
  → CALL AI (qualify)
  → IF qualified
      → CALL TOOL booking.book
    ELSE IF unanswered
      → SEND MESSAGE whatsapp
      → RETRY next-day
```

```text
booking.cancelled
  → FIND waitlist (entity query)
  → CALL AI (offer slot to next customer)
  → IF accepted → booking.book
```

```text
call.missed
  → SEND MESSAGE (template)
  → CREATE TASK or lead/booking/callback (policy decides)
```

**Why durable-stateful-event-driven, not just one:** events *trigger*, state *survives restarts*,
and `WAIT` timers must be durable (Postgres-scheduled, not in-process `asyncio.sleep`).

**Implementation choice:** do **not** adopt Temporal/Kubernetes at this stage — a Postgres-backed
workflow engine + arq workers is enough for thousands of businesses. But define the step interface so
Temporal can slot in later if you outgrow it. Deliberate "simplicity now, no dead-end later" line.

## §13. Human-in-the-loop

| Mode | Mechanism | Human receives |
|---|---|---|
| Warm transfer | bridge the call, whisper context | live transcript + summary |
| Cold transfer | SIP transfer | summary + call metadata |
| Takeover | staff joins the realtime session (or takes the phone) | full live context |
| Callback | queue a task with priority + context | summary + suggested next action |
| Task | create ticket/todo | structured task + context |
| Approval | approval request (risk-gated) | the exact action, its inputs, risk, alternatives |
| Pause/resume | staff mutes the AI mid-call | state snapshot |

**The human gets a generated *escalation summary*, not raw logs:** who the customer is, what they
want, what's been done, what's pending, why the AI escalated, and the single recommended next action.
Produced deterministically from conversation state + memory — fast and can't hallucinate (or, if
LLM-written, it's labeled as a summary and the *facts* come from structured state).

## §14. Multi-channel conversation

- **Identity resolution:** a `Person` is the stable identity; contact points (phone, email, WhatsApp,
  site visitor) link to it by verified match (OTP/consent) or probabilistic match (same phone). Phone
  number is the primary key in India-first flows.
- **Conversation stitching:** all channels write to the same `Conversation` (thread) — Phone →
  WhatsApp → Email → Phone is one thread. Each `Message` records channel; the context builder
  assembles the cross-channel history.
- **Channel-specific policies:** WhatsApp requires pre-approved templates for outbound and
  consent/opt-in rules; SMS has DLT in India; voice has DND hours. Each channel carries its own
  `allowed_actions`, `templates`, `consent_state`, `quiet_hours`.
- **Channel-specific capabilities:** you can't "book" inside an email in real time the same way; but
  you can send a booking link. The manifest builder filters capabilities by channel.
- **Consent + preferences:** per-Person, per-channel opt-in, contact time windows, and preferred
  channel — all first-class, all honored by outbound workflows.
