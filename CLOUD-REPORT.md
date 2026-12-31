# B30 build report: what the run queue uses isn't listed (cloud session)

Notes in progress. Branch `claude/cloud-build-hd-b30`, base `f98e33c3c`. Package: launcher.
Machine: this cloud sandbox (Linux, 4 cores, Chromium only).

- First command 2026-12-30 23:57:55 UTC.
- Base whole non-browser launcher suite (`-n 2`): 15125 passed, 2 failed, 14 skipped, 893 s.
  Both failures pass when run again (5 passed): one was `moxi not found on PATH` while a
  second `uv run` of mine reinstalled the workspace beside it; neither is red at the base.
- S1 (the mark) is written and its own tests pass; the whole suite runs on it now.
