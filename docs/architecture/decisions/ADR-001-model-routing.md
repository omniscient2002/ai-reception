# ADR-001 — Model Routing (primary deepseek-v4-pro + secondary free model)

> Status: accepted.

## Context
The DSH environment selects one agent model per session (`agent-default-model`); delegated work can
override the model per agent inside workflows. The prior strategy documented in `operating-model.md`
defaulted analysis to free models.

## Problem
Balance output quality (architecture/security/review correctness) against primary-model
consumption, and keep a quota-aware free tier for routine writing.

## Decision
Primary CTO/orchestrator = `aihubmix/deepseek-v4-pro`. Secondary free model =
`aihubmix/coding-minimax-m3-free` for routine/documentation work, with fallback order
`coding-glm-5.2-free` → `coding-kimi-k3-free` → `gpt-5.5-free`. Never use a free model as final
authority for important technical decisions; never re-try an exhausted free model.

## Alternatives Considered
- Free-model-first (prior approach): cheaper but weakens architecture/review authority.
- Single model everywhere: simplest but wastes primary capacity on routine writing.

## Why This Decision
Strongest model where intelligence matters; free models where requirements are low; explicit
quota fallback.

## Consequences
- Higher-quality authoritative analysis; routine docs offloaded to the free tier; more delegation
  discipline required for availability checking.

## Risks
- Free-model quota exhaustion mid-task; mitigated by the fallback order + availability checks.
- `deepseek-v4-pro` unavailability; mitigated by staying on it unless unavailable or explicitly
  overridden.

## Verification
- Model ids verified present in `~/.dsh/settings.yaml`.
- `agent-default-model` set to `deepseek-v4-pro`.
- `new-feature` workflow routes its documentation agent to `coding-minimax-m3-free` (syntax-checked).