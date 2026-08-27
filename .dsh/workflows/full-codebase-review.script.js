// DSH workflow BODY (pass this file's contents as the `script` param of the `workflow` tool).
// Globals available: agent(), pipeline(), parallel(), phase(), log(), args. End with `return <json>`.
phase("Repository Discovery");
const discovery = await agent("Map the repository, entry points, and architecture.", { label: "discovery" });
phase("Architecture Analysis");
const architecture = await agent("Analyze architecture and boundaries. Discovery: " + discovery, { label: "architecture" });
phase("Dependency Analysis");
const dependencies = await agent("Analyze dependencies and integrations.", { label: "dependencies" });
phase("Data Flow");
const dataflow = await agent("Trace critical data and execution flows.", { label: "data-flow" });
phase("Security");
const security = await agent("Security assessment with classified findings.", { label: "security" });
phase("Performance");
const performance = await agent("Performance assessment.", { label: "performance" });
phase("Reliability");
const reliability = await agent("Reliability assessment.", { label: "reliability" });
phase("Testing");
const testing = await agent("Test coverage assessment.", { label: "testing" });
phase("Independent Review");
const review = await agent("Independent adversarial review (prefer a different model).", { label: "independent-review" });
phase("Master Findings");
const findings = await agent("Synthesize prior inputs into prioritized, evidenced findings. Inputs: " + JSON.stringify({ discovery, architecture, dependencies, dataflow, security, performance, reliability, testing, review }), { label: "findings" });
phase("Roadmap");
const roadmap = await agent("Produce a prioritized roadmap. Findings: " + findings, { label: "roadmap" });
return { discovery, architecture, dependencies, dataflow, security, performance, reliability, testing, review, findings, roadmap };
