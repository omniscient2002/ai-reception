// DSH workflow BODY (pass this file's contents as the `script` param of the `workflow` tool).
// Globals available: agent(), pipeline(), parallel(), phase(), log(), args. End with `return <json>`.
phase("Discovery");
const discovery = await agent("Map the attack surface and assets. Scope: " + args.scope, { label: "discovery" });
phase("Threat Model");
const threat = await agent("Build a threat model. Discovery: " + discovery, { label: "threat-model" });
phase("Code Review");
const code = await agent("Adversarially review the code for vulnerabilities. Threat model: " + threat, { label: "code-review" });
phase("Dependency Review");
const deps = await agent("Review dependencies for known issues and mismatches.", { label: "dependency-review" });
phase("Runtime Review");
const runtime = await agent("Review runtime configuration, secrets handling, and defaults.", { label: "runtime-review" });
phase("Findings");
const findings = await agent("Synthesize findings into a severity-ordered list (Critical/High/Medium/Low/Informational) with evidence.", { label: "findings" });
phase("Remediation Plan");
const remediation = await agent("Produce a remediation plan from the findings.", { label: "remediation" });
phase("Verification");
const verification = await agent("Define how each remediation will be verified.", { label: "verification" });
return { discovery, threat, code, deps, runtime, findings, remediation, verification };
