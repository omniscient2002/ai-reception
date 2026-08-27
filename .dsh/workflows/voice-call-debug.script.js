// DSH workflow BODY (pass this file's contents as the `script` param of the `workflow` tool).
// Globals available: agent(), pipeline(), parallel(), phase(), log(), args. End with `return <json>`.
const stages = ["Telephony", "Media", "STT", "Turn Detection", "Conversation State", "LLM", "Tools", "TTS", "Playback", "Termination"];
const trace = await pipeline(stages, async (prev, item) => {
  const label = "stage-" + item.toLowerCase().split(" ").join("-");
  return { stage: item, finding: await agent("Diagnose the " + item + " stage of this call. Prior-stage results: " + JSON.stringify(prev) + ". Call evidence: " + args.evidence + ". Report last-working/first-failing evidence for THIS stage, or null if it is not the boundary.", { label }) };
});
return { trace };
