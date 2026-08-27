---
name: realtime-voice-debugging
description: Debug a silent or failing voice call by locating the last working and first failing pipeline stage with evidence, before changing any code
whenToUse: When a call connects but the agent misbehaves, is silent, drops audio, or a stage fails
---

# Realtime Voice Debugging

## Purpose
Find the failing boundary with evidence first; do not shotgun prompts or code.

## When to use
- Calls connect but no speech, no transcript, no LLM reply, no audio, or premature termination.

## Required inspection
- `src/receptionist/adapters/voice/exotel/agentstream.py` (AgentStreamSession, per-stage logging).
- `src/receptionist/api/routes/agentstream.py` (tenant setup + queue).
- `src/receptionist/conversation/agent.py` (`run_turn`), `adapters/stt/*`, `adapters/tts/*`,
  `adapters/llm/*`.
- Logs: `docker logs ai-reciption-api-1`, grep `agentstream_*`, `llm_*`, `*_turn_failed`.

## Procedure
1. Build the timeline: call received → connected → media connected → audio received → speech
  detected → transcript partial → transcript final → LLM request → first token → completion → TTS
  request → first audio → playback → interruption → termination.
2. For each stage: last confirmed working stage, first failed stage, evidence, root cause,
  alternative explanations, next diagnostic experiment.
3. Only then change code, and re-run the exact reproduction.

## AI Reception-specific considerations
- Content VAD (threshold ~500, ~500 ms silence) determines end of turn; misconfiguration here
  looks like 'never replies' or 'cuts off'.
- Sarvam STT 30 s cap vs. the 25 s trailing-slice buffer: audio too long truncates.
- Tool-loop exhaustion can leave `reply_text` None (silence) after 5 tool rounds.

## Expected outputs
- A stage-by-stage trace with timestamps and the confirmed failing boundary + root cause.

## Failure handling
- Never randomly modify prompts/code before identifying the failing boundary when evidence exists.

## Rules
- Timestamp everything; distinguish confirmed vs. suspected stages.

## Evidence requirements
- Each conclusion cites a log line, metric, or reproduction step.