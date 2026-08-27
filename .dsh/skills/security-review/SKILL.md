---
name: security-review
description: Adversarial security review of auth, webhooks, secrets, PII, prompt/tool injection, and dependency risk with severity-classified, evidenced findings
whenToUse: For security-sensitive changes, before release, or as part of the security-audit workflow
---

# Security Review

## Purpose
Find real, reachable vulnerabilities and classify them with evidence and remediation — no
speculation, no superficial reassurance.

## When to use
- Auth/webhook/tenant changes, prompt changes, dependency updates, and pre-release.

## Required inspection
- `src/receptionist/api/{auth,main}.py`, `api/routes/webhooks_*.py`, `api/deps.py`.
- `src/receptionist/infrastructure/db/engine.py` (RLS), `domain/rbac.py`.
- `src/receptionist/conversation/agent.py` (confirmation guard), `conversation/policy.py`.
- `docs/SECURITY.md`, `docs/CODEBASE_ANALYSIS.md` (security section), `requirements*.txt`.

## Procedure
1. Review: authentication, authorization, webhooks, secrets, PII, recordings, transcripts, logs,
  prompt injection, tool injection, SSRF, command execution, SQL injection, dependency
  vulnerabilities, privilege escalation, insecure defaults, cross-caller data leakage.
2. AI-specific: malicious caller instructions, tool abuse, unauthorized actions, data
  exfiltration, hallucinated information, unsafe arguments.
3. Classify each finding Critical/High/Medium/Low/Informational with evidence and remediation.

## AI Reception-specific considerations
- Known gaps: English-only confirmation gate (P0), any-tenant fallback + unauthenticated
  `/agentstream` (P1), client-trusted tool results on `/v1/agent/turn` (P1), zero foreign keys.
- RLS four-layer isolation is the core control — verify it is actually exercised.

## Expected outputs
- A severity-ordered findings report: severity, file/symbol, issue, impact, evidence, remediation,
  verification method.

## Failure handling
- Do not report speculation as a confirmed defect; mark unverified paths.

## Rules
- Every finding needs evidence and a remediation; never weaken security for convenience.

## Evidence requirements
- Findings cite file/symbol/line and the exploitation or test that demonstrates them.