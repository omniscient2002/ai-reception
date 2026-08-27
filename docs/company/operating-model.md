# Operating Model

## The cycle
```text
Idea → Discovery → Requirements → Architecture → Plan → Implementation → Testing → Security
Review → Code Review → Documentation → Release → Monitoring → Incident Review → Iteration
```

The CTO/orchestrator owns the cycle end-to-end. Subagents (roles) contribute evidence and
recommendations; the orchestrator integrates. A subagent never overrides project policy without
evidence and justification.

## Plan mode policy
For substantial tasks follow **Discovery → Requirements → Plan Mode → Human approval when
required → Implementation**. Plan Mode is for planning and analysis; permissions remain the
actual execution boundary. Plan Mode is not a security mechanism.

## Model routing (authoritative — see `docs/company/model-routing.md`)
- Primary CTO/orchestrator: `aihubmix/deepseek-v4-pro` (analysis, architecture, decisions, complex
  engineering, security/reliability, reviews, final synthesis).
- Secondary free model (routine only): `aihubmix/coding-minimax-m3-free` (documentation, prose,
  changelogs, summaries, scaffolding); fallback order `coding-glm-5.2-free` → `coding-kimi-k3-free`
  → `gpt-5.5-free`.
- The free model is never the final authority for important technical decisions; the CTO validates
  important documentation.

Note: the application's own LLM (`OPENAI_MODEL`, aihubmix `deep-deepseek-v4-pro`, fallback gemini,
in the app `.env`/`config.py`) is independent of the DSH agent model above.

## Permissions policy (current, not changed)
- DSH file policy is `workspace-write` (writes allowed under the repo workspace).
- Approval policy is `ask` (fails closed when no answerer is available).
- Require approval for: destructive filesystem operations, destructive database operations,
  credential changes, force pushes, irreversible migrations, production deployment, system-wide
  modifications.
- Do not enable unrestricted (`danger-full-access`) use merely for convenience.

## Research policy
1. Repository evidence first. 2. Official documentation. 3. Authoritative sources. 4. Other
sources only when necessary. Use web research when information is external, current,
provider-specific, version-sensitive, or official-documentation-dependent. Cite external claims.
Never present guessed provider behavior as fact.

## Testing philosophy
Do not accept 'it should work'. Require: Evidence → Test → Result → Interpretation. Never claim
tested/fixed/working/secure/production-ready unless evidence supports the claim.

## Documentation philosophy
AGENTS.md = permanent instructions · Skills = reusable procedures · Docs = institutional knowledge
· ADRs = decisions and rationale · Session logs = historical execution · Incident reports =
failures and lessons · Source = implementation truth · Tests = executable verification.
Avoid duplicating the same information across layers.