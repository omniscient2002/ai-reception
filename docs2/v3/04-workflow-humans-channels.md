# 04 — Workflow, Human-in-the-loop, Multi-channel

## §19. Workflow engine (lightweight + durable, not a Temporal clone)

Primitives: `WHEN` (event/time trigger) · `IF/ELSE` · `WAIT UNTIL` (durable timer) · `RETRY`
(backoff) · `PARALLEL` · `LOOP` · `CALL AI` · `CALL TOOL` · `ASK HUMAN` (approval/task) ·
`CREATE TASK` · `SEND MESSAGE` · `MAKE CALL` · `END`.

```text
lead.created → WAIT 10m → CALL AI (qualify)
  → IF qualified → CALL TOOL booking.book
  → ELSE IF unanswered → SEND MESSAGE whatsapp → RETRY next-day
```

```text
booking.cancelled → FIND waitlist → CALL AI (offer slot) → IF accepted → booking.book
```

```text
call.missed → SEND MESSAGE (template) → CREATE TASK / lead / booking / callback (policy decides)
```

### Design decisions

- **`CALL TOOL` goes through the same gate.** A workflow step executes a capability via the **same
  Decision → Execution path** as the AI and the human — the workflow is simply the `actor`. There is **no
  backdoor to mutation**: a workflow cannot bypass trust/policy/preconditions/domain-transition, and its
  actions produce the same `ActionExecution`s (`actor: workflow_instance_id`). Workflows may *schedule*
  work, but they never gain authority the runtime doesn't grant.
- **State persisted in Postgres** (`workflow_instances` + step history JSONB). Steps are idempotent.
- **Durable timers:** `WAIT` is a Postgres-scheduled job, never in-process `asyncio.sleep` — a restart
  must not lose a pending callback. Each scheduled wake stores **wake reason** + **next wake time**,
  so a late wake can decide whether to run or skip.
- **Execution lease:** an active workflow instance holds a lease (owner worker + `lease_until` +
  fencing token), so two workers can't run the same instance simultaneously (same mechanism as §8).
- **Retries:** per-step, exponential backoff, bounded; a failed step dead-letters for replay, never
  silently drops.
- **Idempotency:** every step keys on `(workflow_instance, step, idempotency_key)`; re-delivery is a no-op.
- **Compensation:** only for multi-external flows (§43); single-transaction domain state does not need it.
- **Event triggers:** workflows subscribe to the outbox event stream (§27); `WHEN EventType` is a
  durable subscription.
- **Versioning:** workflow definitions are versioned; running instances keep their version; new events
  route to the latest *compatible* version.
- **Deterministic replay:** steps are deterministic functions of state; a crashed instance resumes by
  replaying step history.

### Workflow concurrency policy

Each workflow defines how duplicate triggers collapse, to prevent automation storms:

| Mode | Behavior | When |
|---|---|---|
| `ALLOW_MULTIPLE` | one instance per trigger | independent, idempotent work (a log, a metric) |
| `SINGLE_ACTIVE` | block a new instance if one is running | the default for stateful flows (qualify-then-book) |
| `COALESCE` | fold a new trigger into the existing instance (drop the duplicate) | debounce: rapid repeated "missed call" events |
| `LATEST_WINS` | cancel the running instance, start fresh with latest state | re-drive on significant new info |
| `QUEUE` | serialize triggers in order | strict FIFO processing (rare; prefer COALESCE) |

**Default is `SINGLE_ACTIVE`** (safest). `COALESCE`/`LATEST_WINS` are opt-in where re-entrancy is safe.

**Start with internal workflows only** (missed-call, reminder, waitlist, follow-up). Expose a public
visual DSL *later*, only after the engine has proven itself in production — building the no-code UI
first is premature.

## §20. Human-in-the-loop

| Mode | Mechanism | Human receives |
|---|---|---|
| Warm transfer | bridge the call, whisper context | live transcript + summary |
| Cold transfer | SIP transfer | summary + call metadata |
| Live takeover | staff joins the realtime session | full live context |
| Pause/resume | staff mutes the AI mid-call | state snapshot |
| Callback | queued task with priority + context | summary + next action |
| Task | ticket/todo | structured task + context |
| Approval | approval request (risk-gated) | the exact action, inputs, risk, alternatives |
| Reassignment | route to another staff/agent | context + reason |

**The Human Handoff Packet** (generated deterministically from structured state, not raw logs):

```text
HandoffPacket:
  customer         (identity, trust level, contact)
  issue            (one-line + structured intent/entities)
  what_happened    (bounded timeline of messages/actions)
  what_ai_did      (committed ActionExecutions this conversation)
  what_is_pending  (open items: unresolved approval, held booking, callback)
  why_escalated    (reason code: policy / trust / repeated-failure / explicit)
  recommended_next (single concrete next action, with pre-filled context)
  conversation_ref (deep link + redacted transcript)
```

**Handing control back to the AI:** human actions are recorded as **authoritative domain events** (a
`Message`, a `Booking` change, an `Approval` result). The Situation is rebuilt; the AI resumes from the
*state*, not from a memory of the conversation. The AI never "remembers" what the human did — it reads
the new facts. Human interventions are themselves `ActionExecution`s (`actor: human_user_id`), so the
audit trail is unbroken across AI↔human boundaries.

## §21. Multi-channel conversation

- **Identity resolution:** a `Person` is the stable identity; contact points (phone, email, WhatsApp,
  site visitor) link by verified match (OTP/consent) or probabilistic match (phone = primary anchor in
  India-first flows).
- **Conversation stitching:** all channels write to the same `Conversation` thread — Phone → WhatsApp →
  Email → Phone is one thread; each `Message` records channel + direction; the context builder assembles
  cross-channel history.
- **Message normalization:** every inbound (voice transcript, WA, SMS, email, web chat) is normalized to
  a canonical `Message {channel, text, media, ts, direction}` before it reaches the runtime.
- **Channel policies:** WhatsApp requires approved outbound templates + opt-in; SMS has DLT (India);
  voice has DND hours. Each channel carries `allowed_actions`, `templates`, `consent_state`, `quiet_hours`.
- **Channel-specific capabilities:** voice can commit a booking synchronously; email can send a booking
  *link*. The manifest builder filters capabilities by channel (§7).
- **Outbound preferences:** per-Person, per-channel opt-in + preferred channel + contact windows,
  honored by all outbound workflows.
