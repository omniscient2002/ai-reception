# COMPANY_AI_OPERATING_SYSTEM.md

How the AI Reception project is operated as a small software company atop DeepSeek Harness (DSH).

## Layered operating system
| Layer | Location | Semantics |
|---|---|---|
| Permanent rules | `AGENTS.md` (repo root) | non-negotiable; concise, not procedural |
| Reusable procedures | `.dsh/skills/` (20 skills) | DSH-native; the model loads them on task match |
| Subagent roles | `.dsh/roles/` (9 roles) | prompt templates the orchestrator expands |
| Multi-agent orchestration | `.dsh/workflows/` (8 workflows) | scripts passed to the DSH `workflow` tool |
| Institutional knowledge | `docs/company`, `docs/product`, `docs/architecture`, `docs/engineering`, `docs/security`, `docs/operations`, `docs/project-management` | the record |
| Decisions | `docs/architecture/decisions/` (+ `docs/DECISIONS.md`) | ADRs with rationale |
| History | `docs/project-management/sessions/` | per-session logs |
| Failure lessons | `docs/operations/incidents/` | INC reports |
| Current state | `.company/` | active project + backlog (not history) |
| Truth | `src/` + `tests/` | implementation + executable verification |

## Orchestrator
The `cto-orchestrator` DSH agent preset (derived from `standard`) adds the executive persona that
integrates product → architecture → engineering → QA → security → review → release → operations →
documentation → memory. Live registration: `~/.dsh/.agent-presets/cto-orchestrator/`.

## Delegation model
- Subagents provide evidence and recommendations; the orchestrator integrates. No subagent overrides
  project policy without evidence and justification.
- Spawn fresh via `subagent`, or context-inheriting via `subagent_fork`, using a `.dsh/roles/*.md`
  mandate plus the relevant skills.

## Workflows
`new-feature`, `bug-investigation`, `voice-call-debug`, `architecture-review`, `security-audit`,
`release`, `incident-response`, `full-codebase-review`. Run by loading `.dsh/workflows/<name>` into
the `workflow` tool (DSH has no durable workflow registry).

## Model strategy
Primary: `aihubmix/deepseek-v4-pro` (CTO orchestration, architecture, analysis, difficult
engineering, security/reliability decisions, reviews, final synthesis). Secondary (routine only):
`aihubmix/coding-minimax-m3-free`, fallback order `coding-glm-5.2-free` → `coding-kimi-k3-free` →
`gpt-5.5-free`. The free model is never the final authority; the CTO validates important docs. Full
policy: `docs/company/model-routing.md`.

## Permissions
Workspace-scoped (`workspace-write` file policy) with `ask` approval, failing closed. Destructive
filesystem/database ops, credential changes, force pushes, irreversible migrations, production
deployments, and system-wide modifications require approval. `danger-full-access` is never used
merely for convenience.

## How future developers/agents use this
1. New task → `project-discovery` (orient), then `product-requirements` (shape it).
2. Substantial work → Plan Mode → human approval → implement.
3. Implement with tests → `integration-testing` + `code-review` + `security-review` as the work
  warrants → update docs/changelog/ADR per `documentation`.
4. Finish → meet `docs/company/quality-bar.md`; review `git status`/`git diff`; report risks.
5. Record the session in `docs/project-management/sessions/`; incidents in
  `docs/operations/incidents/`.