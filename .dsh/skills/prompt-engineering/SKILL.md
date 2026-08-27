---
name: prompt-engineering
description: Treat prompts as production artifacts with separated concerns, defined uncertainty and tool selection, and a required regression test matrix
whenToUse: For any change to system policy, business policy, or conversation/tool prompts
---

# Prompt Engineering

## Purpose
Change prompts deliberately: separate concerns, prevent hallucination, and prove behavior with
negative tests rather than vibes.

## When to use
- Prompt edits in `src/receptionist/conversation/policy.py`, persona/business facts, or tool
  selection guidance.

## Required inspection
- `src/receptionist/conversation/policy.py` (system/business policy compiler).
- `src/receptionist/conversation/agent.py` (how policy + tool results are fed to the LLM).
- `tests/unit/test_agent.py` and `evals/` for current regression coverage.

## Procedure
1. Separate: system policy, business policy, conversation behavior, tools, safety rules, escalation.
2. Define model behavior on uncertainty, tool selection, tool errors, fallback, escalation.
3. Every significant change records: reason, intended behavior, regression scenarios, negative
  tests, edge cases.
4. Test: normal, ambiguity, adversarial instruction, missing info, wrong info, unsupported
  request, tool failure, frustration, interruption.

## AI Reception-specific considerations
- Business facts must come from Postgres (tool results), never baked as the model's guess.
- Tenant config (persona/name/address) is untrusted input that reaches the prompt; keep
  sanitization symmetric across all fields.
- The confirmation gate must be language-aware (documented P0); prompt changes cannot weaken it.

## Expected outputs
- The prompt diff plus a test plan and the recorded reason/intended-behavior.

## Failure handling
- If a negative test fails, fix or revert; do not ship a prompt that fails its own matrix.

## Rules
- Never rely on the model for business truth. Version prompts like code.

## Evidence requirements
- Cite the executed tests (including adversarial cases) and their results.