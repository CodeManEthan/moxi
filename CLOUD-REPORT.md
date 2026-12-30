# B3 build (cloud session): notes so far

First command 2026-12-30 11:13:38 UTC. Branch claude/cloud-build-oc2-b3 from 5af33e29653011a000057d782982955f69b9da8b.

## The reading of a real OpenCode 2.7.0 store

`npm install -g @opencode/cli@2.7.0` worked here (scratch prefix, HOME and XDG in a scratch folder, no sign-in); `opencode --version` says `opencode v2.7.0`, `opencode debug paths` names `db .../opencode/opencode.db`. The free model `opencode/big-pickle` could not be reached (the sandbox's proxy refuses opencode.ai and models.opencode.ai, 403), so the turn was run against a local stand-in OpenAI-compatible server given to OpenCode as a provider in `OPENCODE_CONFIG_CONTENT`: the rows are the ones OpenCode 2.7.0 itself wrote for a turn with a thought and a tool call, a subagent, a fork, a compaction (failed: the stand-in's summary did not match OpenCode's template), a synthetic item and an interrupted turn. Full definitions and row shapes follow in the final report.
