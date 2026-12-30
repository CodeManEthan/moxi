# Cloud build of stage B6 (projects: the packages list)

Notes so far (the full report replaces this at the end).

- First command: 2026-12-30 20:28:30 UTC.
- Base: df140c5f06b19bce6e0499a415069aa06b610766 (the ci/queue ref was gone; fetched by commit).
- Notes copy: /home/user/moxi-notes, 780M, 37763 files. Read: cloud-prompt-b6.md,
  brief-b6-build-1.md, base-b6-1.md, note-b6.md, design.md (1, 8, 9.3, 9.4, 10, 11, data
  block), lead-notes.md (B6 lines), b5-build.md (next-stage notes, decisions).
- Sandbox set up: uv native-tls, user checker, tini, npm ci, uv sync. Baseline run of
  projects' plain suite started.
