# B7 cloud build: notes so far

Branch claude/cloud-build-hpf-b7 from 4deba3e786c73e6bd26651a0b2cd5288feddd501 (the ci/queue ref
was gone; the commit was fetched by its id). First command 00:19:30 UTC 2026-12-30.

- Notes copy at /home/user/moxi-notes: 746M, 35928 files (outside .git).
- Read: cloud-prompt-b7.md, brief-b7-build-1.md, base-b7-1.md, note-b7.md, slices-b7.txt,
  design.md sections 8 to 11 and its data block, lead-notes.md (B7 lines), CONTRIBUTING.md.
- Every launch road (run, queue, child, resume, relaunch, fork) composes through
  `compose.build`; slice 1 reads the project's list there unless the resolution carries it.
- Baseline launcher suite running in the background.
