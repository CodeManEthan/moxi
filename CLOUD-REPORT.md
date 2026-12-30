# Cloud build of B4 (previous-panel): notes in progress

- First command 10:04:32Z. Branch claude/cloud-build-rap-b4 from de0848a2b0a40b49076b34d2586be879501f83b6.
- Notes copy at /home/user/moxi-notes: 761M, 36678 files. Read: cloud-prompt-b4.md, brief-b4-build-1.md, note-b4.md, slices-b4.txt, design.md (sections 1, 5, 6, 7, data block), facts.md F38-F54 and F62-F66, live-try-1.md, turns-read-v1.md point 6, lead-notes.md (B4 lines), base-b4-1.md (head).
- Sandbox set up (uv native-tls, user checker, tini). Baseline of turns' suite runs in the background.
- Claude Code 2.1.358 is on PATH here (newer than panes), so `claude plugin test` runs the plugins' own tests.
- Work in hand: S1, the third plugin `moxi-turns-previous` and the version rule.
