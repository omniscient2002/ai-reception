// DSH workflow BODY (pass this file's contents as the `script` param of the `workflow` tool).
// Globals available: agent(), pipeline(), parallel(), phase(), log(), args. End with `return <json>`.
phase("Release Gate");
const gate = await agent("Act as Release Manager. Run the gate: git status, git diff, tests, lint, typecheck, build, security review, dependency review, migrations, docs, changelog. Report pass/fail with evidence.", { label: "release-gate" });
phase("Release Report");
const report = await agent("Produce a release report (version, changes, validation, known issues, deployment steps, rollback plan, final verification). Gate result: " + gate, { label: "release-report" });
return { gate, report };
