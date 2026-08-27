// DSH workflow BODY (pass this file's contents as the `script` param of the `workflow` tool).
// Globals available: agent(), pipeline(), parallel(), phase(), log(), args. End with `return <json>`.
const report = await agent("Act as SRE. Produce an incident report: summary, impact, detection, timeline, affected systems, last known healthy state, first failure, root cause, contributing factors, mitigation, permanent fix, regression tests, preventive actions. Evidence: " + args.evidence, { label: "incident-report" });
return { report };
