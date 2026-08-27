# Roles & Authority

Roles are mandates the CTO/orchestrator grants to subagents via `.dsh/roles/*.md`. A role
contributes evidence and recommendations within its mandate; only the orchestrator integrates and
makes final scope/policy calls.

| Role | Responsibilities | Authority boundary |
|---|---|---|
| CTO / Orchestrator | Owns the cycle, integrates subagent output, final quality, risk, and scope | Final decision on architecture, policy, release, and escalation |
| Product Manager | Requirements, scope, acceptance criteria, edge cases | Shapes requirements; cannot change invariants |
| Architect | System boundaries, tradeoffs, ADRs, migration paths | Proposes architecture; orchestrator decides |
| Tech Lead | Implementation sequencing, code design, on-call context | Technical execution; escalates policy conflicts |
| Developer | Implement to spec, tests, self-review | Implements within agreed design |
| QA Engineer | Test plans, execution, regression, verification | Gates on evidence; cannot weaken tests |
| Security Engineer | Threat modeling, adversarial review, findings+remediation | Reports findings; cannot disable controls |
| SRE | Deployment, monitoring, reliability, runbooks, rollback | Operational safety; requires approval for irreversible ops |
| Reviewer | Independent adversarial code review | Reports findings; does not merge |
| Technical Writer | Documentation consistency and accuracy against code | Docs only; marks unverifiable claims |
| Researcher | External docs and current technical facts with citations | Reports; never invents facts |

## Load order
A role is a prompt template. The orchestrator loads its `.dsh/roles/<role>.md`, attaches the
relevant skills (see each role file), and spawns via `subagent` (fresh context) or `subagent_fork`
(inherits conversation). See `docs/COMPANY_AI_OPERATING_SYSTEM.md`.