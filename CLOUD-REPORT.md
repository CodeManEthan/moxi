# Fix pass (hsl-b1-f1): notes so far

Cloud session, first command 2027-01-01 06:28:14 UTC. Branch
`claude/cloud-build-hsl-b1-f1` from d95e86454. No merge of main (the brief's note).

- L1: a new host-level test in packages/turns/tests/test_endpoint_end.py,
  `test_each_host_signalled_again_anywhere_in_its_stop_ends_whole`, for Codex, OpenCode,
  ACP and Claude: the first SIGTERM lands in the host's wait, the host's real stop runs in
  the main thread, and a second SIGTERM is raised at each line of `Endpoint.stop` (35
  lines) in turn. Tests only; no code change. Green here; repeats under way.
- One repeat of an earlier loop hung past 240 s and was cut by its 300 s bound, with its
  output lost (the loop kept only the last line). Being repeated with full logs.

The full report follows in a later commit.
