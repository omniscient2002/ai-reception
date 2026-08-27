# Quality Bar — Universal Definition of Done

A task is **not done** until every item holds, with evidence:

1. Requirements understood (problem, users, goals, non-goals).
2. Acceptance criteria defined and testable.
3. Implementation complete against the agreed design.
4. Tests added or updated for the change.
5. Tests executed and results recorded (counts, failures).
6. Failures investigated and resolved or escalated — never hidden.
7. Security considered (`security-review` for security-sensitive work).
8. Independent review complete (`code-review`) for non-trivial changes.
9. Documentation updated (architecture, changelog, ADR, incident as applicable).
10. Git diff reviewed for scope and accidental changes.
11. Repository status reviewed (`git status`).
12. Remaining risks reported honestly.

## Evidence rule
Every 'done' claim cites the executed evidence (test output, lint/typecheck output, review
report). 'It should work' is not evidence.