// DSH workflow BODY (pass this file's contents as the `script` param of the `workflow` tool).
// Globals available: agent(), pipeline(), parallel(), phase(), log(), args. End with `return <json>`.
const review = await agent("Act as Architect. Review this architecture; report current state, alternatives with tradeoffs, and a recommendation (ADR form). Context: " + args.context, { label: "architecture-review" });
return { review };
