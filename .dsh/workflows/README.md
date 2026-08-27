# Workflows

DSH has no durable workflow registry (verified from `dsh-workflow`, `dsh-tool-workflow` sources): a
workflow is a caller-supplied script passed to the `workflow` tool at invocation time. These files
are the persistent, version-controlled source of that script + its identity.

## Layout
- `<name>.script.js` — the workflow BODY (pass its contents, minus the header comment, as the
  `script` param). Uses engine globals: `agent()`, `pipeline()`, `parallel()`, `phase()`, `log()`,
  `args`; ends with `return <json>`.
- `<name>.meta.json` — the `meta` param (`name`, `description`, `whenToUse`, `phases`).
- This README — the registry.

## Registry
| Workflow | Purpose |
|---|---|
| new-feature | requirements → architecture → plan → impl → tests → security → review → docs → verify |
| bug-investigation | reproduce → observe → root cause → fix → regression → tests → review → docs |
| voice-call-debug | telephony → media → STT → turn → state → LLM → tools → TTS → playback → termination |
| architecture-review | single-role architecture/ADR review |
| security-audit | discovery → threat model → code/dep/runtime review → findings → remediation → verify |
| release | release gate + release report |
| incident-response | evidence-based incident report |
| full-codebase-review | full analysis → independent review → master findings → roadmap |

## To run
The orchestrator loads `<name>.script.js` and `<name>.meta.json`, then calls the `workflow` tool
with `script` = the body and `meta` = the meta object (plus `args` where the workflow expects it).