# .dsh — DeepSeek Harness company configuration

This directory is DSH-native where the harness supports it, and a version-controlled source of
truth where the harness has no durable registry.

| Path | DSH-native? | Purpose |
|---|---|---|
| `.dsh/skills/<name>/SKILL.md` | **yes** (rank-100 project root) | reusable procedures; auto-discovered by `dsh-skill-filesystem` |
| `.dsh/roles/<role>.md` | no (prompt templates) | subagent role mandates the orchestrator expands |
| `.dsh/workflows/<name>.script.js` + `.meta.json` | no (caller-supplied scripts) | persisted workflow bodies + identity passed to the `workflow` tool |
| `.dsh/presets/cto-orchestrator/` | source-of-truth copy | canonical preset; LIVE copy is at `~/.dsh/.agent-presets/cto-orchestrator/` |

## Verification notes
- Skills: the 20 skills register into the session skill catalog at runtime (watcher-picked).
- Preset: a preset is a directory named with a kebab id containing `agent.cordis.yml` + optional
  `preset.yml`; the user-writable root is `$DSH_HOME/.agent-presets` (verified in
  `dsh-agent-presets` source, `USER_PRESET_DIR`).
- Workflows: DSH has no saved-workflow registry; workflows are supplied to the `workflow` tool as a
  script. See `.dsh/workflows/README.md`.