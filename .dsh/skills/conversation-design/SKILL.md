---
name: conversation-design
description: Design the receptionist as a stateful conversation system with explicit state entry, actions, retries, silence, and escalation behavior
whenToUse: When defining or changing the caller conversation flow, intent handling, or prompts that drive dialogue
---

# Conversation Design

## Purpose
Specify the dialogue as states with defined transitions, so behavior is deterministic and testable,
not emergent from a prompt.

## When to use
- New intents, greeting/identification changes, transfer behavior, or confirmation flow.

## Required inspection
- `src/receptionist/conversation/agent.py` (`run_turn`), `src/receptionist/conversation/policy.py`.
- `src/receptionist/conversation/tools/{registry,router,schemas}.py` (available tools).
- `src/receptionist/conversation/state_machine.py` (currently unused — see CODEBASE_ANALYSIS).
- `docs/architecture/` conversation sections and `docs/REQUIREMENTS.md`.

## Procedure
1. Define states: greeting, identification, intent, information collection, confirmation, action,
  escalation, closing.
2. For each state: entry conditions, expected input, valid actions, invalid-input handling,
  retries, silence behavior, timeout, exit conditions.
3. Constrain response style: concise, natural, one question at a time, speech-appropriate.
4. Handle interruptions, misunderstanding, frustration, unsupported requests, repeated failures,
  and human transfer explicitly.

## AI Reception-specific considerations
- Confirmation is server-derived: the assistant may only echo a confirmed booking after a committed
  transaction (guard in `conversation/agent.py`).
- Supported intents live in the tool set; anything else is unsupported or escalated.

## Expected outputs
- A state/transition spec (table or diagram) plus per-state behavior notes.

## Failure handling
- Repeated failures or frustration must route to a human or a safe close, never loop.

## Rules
- Never let the model invent business data or speak uncommitted confirmations.

## Evidence requirements
- Each state maps to implementation (tool, prompt section, or TODO) or is marked as designed-not-built.