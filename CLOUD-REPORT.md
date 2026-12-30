## Fix pass (oc2-b4-f1)

In progress. Branch `claude/cloud-build-oc2-b4-f1` from `ff436120c` (the first builder's tip; the same files as `a5809e121e`). No merge of main.

Plan, by the fix terms:
- L1: the ACP adapter takes OpenCode's version from the running agent (turns' ACP host's `initialize` answer, `agentInfo.version`, as a new optional `agent_version` key of the `session` answer). `--version` only as a fallback, only when the configured command is OpenCode itself, and only a line that is nothing but a version counts. An unknown version asks nothing and refuses, saying comms couldn't tell which OpenCode this is.
- L2: a report's `cache_store` key, null included, replaces the store and the database together; a missing key leaves both.
- L3: the expected no-clock case logs at info; the warning stays for a listed store with no database.
- L4: tests for a named store with cache absent and for the legacy unreadable case through the real sender.

## Hand-in

state: left
left: the whole slice; this is an early note
owed: see the final report
