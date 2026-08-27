# DSH_SETUP_REPORT.md

Report of the company operating-system setup for the AI Reception repository, 2026-08-21.

## What this established
A complete 'software company' operating layer on top of DeepSeek Harness: permanent rules,
20 reusable skills, 9 subagent roles, 8 workflows, a CTO/orchestrator agent preset, company/product/
architecture/engineering/security/operations/project-management documentation, architectural memory
(ADRs), project state, session/incident structures, and an evidence-based model + permission policy.

## DSH configuration discovered (VERIFIED from installed package sources)
- Skills: project skills discovered at `<projectRoot>/.dsh/skills/<name>/SKILL.md` (rank 100);
  frontmatter requires `name` (kebab) + `description` (`dsh-skill-filesystem`).
- Presets: a preset is a directory named with a kebab id holding `agent.cordis.yml` + optional
  `preset.yml` (`name`/`description`/`order`); the user-writable root is `$DSH_HOME/.agent-presets`
  (`dsh-agent-presets`, `USER_PRESET_DIR`).
- Workflows: no durable registry; workflows are caller-supplied scripts to the `workflow` tool
  (`dsh-tool-workflow`, `dsh-workflow`).
- Subagents: no persistent role registry; spawned per call via `subagent`/`subagent_fork`.
- Permissions: file policy `workspace-write` + approval policy `ask` (fails closed).
- Models: provider `aihubmix` under `llm-pi-ai` in `~/.dsh/settings.yaml`; session default model
  `deepseek-v4-pro-0813`; default preset `code`.

## Models — exact verified ids
All model ids below were verified present in `~/.dsh/settings.yaml` (aihubmix), not assumed:
`coding-glm-5.2-free`, `coding-kimi-k3-free`, `coding-minimax-m3-free`, `gpt-5.5-free`,
`gpt-oss-20b-free`, `deepseek-v4-pro-0813` (default). Recommended specialization:
coding-glm-5.2-free (analysis), coding-kimi-k3-free (independent review), gpt-5.5-free (reasoning),
coding-minimax-m3-free (fast/simple), fallback deepseek-v4-pro-0813.

## Created (summary)
- `.dsh/skills/` — 20 `SKILL.md` (project-discovery, product-requirements, system-architecture,
  voice-ai-design, telephony-exotel, conversation-design, prompt-engineering, backend-engineering,
  frontend-engineering, database-engineering, integration-testing, realtime-voice-debugging,
  security-review, performance-reliability, observability, code-review, documentation,
  deployment-operations, release-management, incident-response).
- `.dsh/roles/` — 9 role mandates + `README.md` (product-manager, architect, developer, qa-engineer,
  security-engineer, reviewer, sre, documentation-engineer, researcher).
- `.dsh/workflows/` — 8 script+meta pairs + `README.md` (new-feature, bug-investigation,
  voice-call-debug, architecture-review, security-audit, release, incident-response,
  full-codebase-review).
- `.dsh/presets/cto-orchestrator/` — preset source-of-truth.
- `.dsh/README.md` — `.dsh` layout explainer.
- `docs/company/{charter,operating-model,roles,quality-bar}.md`.
- `docs/product/{vision,roadmap}.md` + `docs/product/requirements/README.md` (index, not duplicate).
- `docs/architecture/overview.md` + `docs/architecture/decisions/{README,_template}.md` +
  `docs/architecture/diagrams/README.md`.
- `docs/engineering/{conventions,development,testing}.md`.
- `docs/security/{threat-model,security-review}.md`.
- `docs/operations/{deployment,monitoring}.md` + `docs/operations/incidents/_template.md`.
- `docs/project-management/{status,milestones,decisions}.md` + `docs/project-management/sessions/README.md`.
- `.company/{active-project,backlog}.md` + `.company/state/README.md`.
- `docs/COMPANY_AI_OPERATING_SYSTEM.md` and this report.
- Live preset registration at `~/.dsh/.agent-presets/cto-orchestrator/{agent.cordis.yml,preset.yml}`.

## Modified (additive only)
- `AGENTS.md` — added 'Company operating system' and 'Operating principles' sections (existing
  content preserved verbatim).
- `docs/README.md` — added a 'Company operating system' index section.
- `docs/CHANGELOG.md` — added a dated entry.

## Preserved / intentionally unchanged
- All application code (`src/`), tests (`tests/`), migrations (`db/`), and existing docs retained.
- `docs/KNOWN_ISSUES.md` (pre-existing uncommitted change) and `docs/features/` left untouched.
- DSH credentials (`~/.dsh/.credentials.yaml`), `.env`/`.env.example`, model/provider credentials,
  and `agent-presets.default`/`agent-default-model` settings all left unchanged.
- Historical decisions (`docs/DECISIONS.md`) and architecture/build docs not rewritten.

## Validation performed
1. Skills: 20/20 files with matching `name` == directory and a `description`; frontmatter audit
  clean (no colon-space parse hazard). All 20 register live in the DSH session skill catalog.
2. Workflows: 8/8 `node --check` pass (scripts wrapped as async bodies; header-comment stripped).
3. Preset: `diff` vs the installed `standard` preset shows only the header comment and persona
  changed — every tool/skill/subagent/workflow/ralph capability preserved; id matches
  `[a-z0-9][a-z0-9-]*`.
4. Repository health: `pytest` 204 passed; `ruff check` clean; `mypy --strict` clean (unchanged
  this session — no code was modified).
5. `git status`: only documentation + `.dsh`/`.company` additions; no source or test file modified.

## Commands executed (representative)
- `mkdir -p` directory skeleton; `cp` of standard preset; `diff` preset vs standard; `node --check`
  on workflows; `grep`/`sed` frontmatter audit; `git status`/`git diff --stat`; read of DSH
  package sources and `~/.dsh/settings.yaml`.

## Unresolved limitations
- DSH has no durable workflow/subagent registry: roles and workflows are version-controlled prompt/
  script templates the orchestrator supplies at invocation time — not auto-discovered named agents.
- The `cto-orchestrator` preset is registered but not auto-selected: select 'CTO Orchestrator' in
  the preset picker (or set `agent-presets.default`) to run new sessions on it.
- The home-dir preset write required a one-time escalation (`danger-full-access`) because
  `~/.dsh` is outside the workspace sandbox.

## Recommended next steps
1. Adopt the `cto-orchestrator` preset for future sessions.
2. Start with the P0 backlog item (multilingual confirmation gate) using the `new-feature` workflow.
3. Log the next substantive session in `docs/project-management/sessions/`.