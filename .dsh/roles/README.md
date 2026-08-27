# Roles — how to use

Each `.md` here is a prompt template for one subagent role. The CTO/orchestrator composes a role
by:

1. Reading the role file + the listed skill files (via `skill`/read).
2. Spawning a subagent with `subagent` (fresh context — role prompt + skill instructions must be
   fully embedded) or `subagent_fork` (inherits this conversation — reference and extend).
3. Integrating the subagent's evidence/recommendations; no subagent overrides project policy
   without evidence and justification.

Do not paste this entire system prompt into every role; depend on the role file + relevant skills.

Roles: product-manager, architect, developer, qa-engineer, security-engineer, reviewer, sre,
documentation-engineer, researcher.