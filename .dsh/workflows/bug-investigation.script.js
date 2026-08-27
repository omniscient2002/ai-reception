// DSH workflow BODY (pass this file's contents as the `script` param of the `workflow` tool).
// Globals available: agent(), pipeline(), parallel(), phase(), log(), args. End with `return <json>`.
phase("Reproduce");
const repro = await agent("Reproduce the bug with evidence. Bug report: " + args.bug, { label: "reproduce" });
phase("Observe");
const observe = await agent("Observe and capture logs/behavior. Repro: " + repro, { label: "observe" });
phase("Root Cause");
const cause = await agent("Determine root cause with evidence. Observation: " + observe, { label: "root-cause" });
phase("Fix");
const fix = await agent("Implement the minimal fix; report files changed. Cause: " + cause, { label: "fix" });
phase("Regression Test");
const regress = await agent("Add and run a regression test for the bug; report result.", { label: "regression-test" });
phase("Full Relevant Tests");
const tests = await agent("Run the relevant test suites and report pass/fail counts.", { label: "tests" });
phase("Review");
const review = await agent("Independent adversarial review of the fix.", { label: "review" });
phase("Documentation");
const docs = await agent("Update changelog/incident docs for the bug and fix.", { label: "documentation" });
return { repro, observe, cause, fix, regress, tests, review, docs };
