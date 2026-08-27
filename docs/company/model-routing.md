# Model Routing Policy

Authoritative model-selection policy for the DSH CTO/orchestrator. Supersedes the earlier
free-first strategy documented in `operating-model.md`. Adopted 2026-08-21 (ADR-001).

## Primary — CTO / Orchestrator
Provider/model: `aihubmix/deepseek-v4-pro`.

Use for: full codebase analysis, project discovery, requirements analysis, architecture, system
design, technical decisions, complex implementation, complex debugging, planning, delegation,
subagent coordination, security decisions, reliability decisions, major refactoring, final
synthesis, final review, and deciding whether work is complete.

Rule: remain on `deepseek-v4-pro` unless it is unavailable or the user explicitly requests another
model. Do not switch the primary to a free model merely because one is available.

## Secondary — free model (routine / low-risk)
Provider/model: `aihubmix/coding-minimax-m3-free`.

Use for: documentation, README updates, changelogs, release notes, routine writing, summaries,
formatting, documentation maintenance, converting confirmed technical findings into prose, simple
scaffolding, and other low-risk repetitive tasks.

Rule: never the final authority for important technical decisions.

## Free-model fallback
If `coding-minimax-m3-free` is unavailable, rate-limited, timed out, or quota-exhausted, fall back
in order:
1. `aihubmix/coding-glm-5.2-free`
2. `aihubmix/coding-kimi-k3-free`
3. `aihubmix/gpt-5.5-free`

Only use models actually available to the account at execution time. Never repeatedly retry a
model whose quota is exhausted.

## Routing rules
### DeepSeek V4 Pro
CTO orchestration, architecture, codebase analysis, difficult coding, difficult debugging, system
design, voice/telephony architecture, security, performance/reliability decisions, database
architecture, major refactoring, implementation plans, technical tradeoffs, important reviews, and
final synthesis.

### AIHubMix free model
Documentation, prose, README, changelog, release notes, summaries, routine writing, low-risk
formatting, basic documentation maintenance.

## Quality gate
The free model must never invent: APIs, architecture, implementation details, test results, business
rules, provider behavior, or security claims. When documentation concerns technical implementation,
it must use verified repository evidence. The CTO/orchestrator must validate important
documentation before it becomes authoritative.

## Quota policy
When the selected free model becomes unavailable:
1. try the next available AIHubMix free model;
2. do not repeatedly retry an exhausted model;
3. use DeepSeek V4 Pro only when the task requires higher intelligence or no suitable free model is
  available;
4. clearly report any model-availability problem.

## Core principle
`DeepSeek V4 Pro = CTO + reasoning + architecture + difficult engineering`.
`AIHubMix Free = documentation + writing + routine work`.
Maximize quality while minimizing primary-model consumption.

## Enforcement in DSH
- Global default: `agent-default-model.model = deepseek-v4-pro` (`~/.dsh/settings.yaml`) so the
  orchestrator session runs on the primary.
- Secondary routing is delegation-time: the workflow engine's `agent()` accepts a `model` override;
  documentation/routine agents are dispatched with the free model (default `coding-minimax-m3-free`,
  overridable via workflow `args` for the fallback chain). The plain `subagent` tool in the current
  session exposes no model selector.
- The orchestrator verifies actual availability and applies the fallback order; model ids must exist
  in the account config, never invented.

## Verified model ids (present in `~/.dsh/settings.yaml`, aihubmix)
`deepseek-v4-pro`, `coding-minimax-m3-free`, `coding-glm-5.2-free`, `coding-kimi-k3-free`,
`gpt-5.5-free`.