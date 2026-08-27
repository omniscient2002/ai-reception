# Security Review

Process: run the `security-review` skill (adversarial, evidence-based). Record each review as a
dated entry below with a severity-classified findings table linking to `docs/CODEBASE_ANALYSIS.md`
and `docs/KNOWN_ISSUES.md` for remediation tracking.

## Recording template
```markdown
## YYYY-MM-DD — <scope>
- Reviewer: <role/model> · Scope: <files/area>
- Findings: Critical/High/Medium/Low/Informational counts.
- Evidence: each finding cites file/symbol/line.
```

## Current known findings (canonical)
`docs/CODEBASE_ANALYSIS.md` §7 — English-only confirmation gate (P0), any-tenant fallback +
unauthenticated `/agentstream` (P1), client-trusted tool results (P1), zero FKs (P1), hardcoded
dev secrets in compose, fail-open DB password, `os.environ` outside config.py, etc.

Rule: never weaken security for convenience; every finding needs a remediation.