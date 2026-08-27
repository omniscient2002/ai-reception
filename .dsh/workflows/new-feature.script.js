// DSH workflow BODY (pass this file's contents as the `script` param of the `workflow` tool).
// Globals available: agent(), pipeline(), parallel(), phase(), log(), args. End with `return <json>`.
phase("Product Requirements");
log("new-feature: start");
const req = await agent("Act as Product Manager. Convert this request into a requirements note (problem, users, goals, non-goals, requirements, constraints, acceptance criteria, success metrics, edge cases, open questions). Request: " + args.request, { label: "product-requirements" });
phase("Architecture");
const arch = await agent("Act as Architect. Produce an ADR draft from the requirements. Requirements: " + req, { label: "architecture" });
phase("Plan");
const plan = await agent("Act as Tech Lead. Produce a concrete implementation plan with steps and test points. Architecture: " + arch, { label: "plan" });
phase("Implementation");
const impl = await agent("Act as Developer. Implement the plan; report files changed and tests added. Plan: " + plan, { label: "implementation" });
phase("Tests");
const tests = await agent("Act as QA Engineer. Execute tests, report command outputs and pass/fail counts, investigate failures.", { label: "qa" });
phase("Security Review");
const security = await agent("Act as Security Engineer. Review the change for security issues; report classified findings with evidence.", { label: "security" });
phase("Code Review");
const review = await agent("Act as Reviewer. Independent adversarial review; report findings with evidence.", { label: "review" });
phase("Documentation");
const documentation = await agent("Act as Documentation Engineer. Update changelog and relevant docs to match the change.", { label: "documentation", model: args.docModel || "coding-minimax-m3-free" });
phase("Verification");
const verification = await agent("Act as QA/SRE. Verify the release gate (lint, typecheck, tests, git diff) and report evidence.", { label: "verification" });
return { requirements: req, architecture: arch, plan, implementation: impl, tests, security, review, documentation, verification };
