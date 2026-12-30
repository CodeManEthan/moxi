# Cloud build of stage B8 (rounds-sweep-timer): notes so far

state: in progress

- First command: 2026-12-30 00:21:26 UTC.
- Branch claude/cloud-build-sas-b8 from f833b971895e8cd7b4736ef4e3eb3e548318ea63 (the ci/queue ref was gone; the commit was fetched by its id).
- The notes copy is at /home/user/moxi-notes: 746M, 35961 files. The brief, the base brief, the note and the design were found.
- B7 is in the base: sweep.armed and sweep.at_start default true.
- The core's install already asks about a timer with no switch under --units-only and holds it with nobody at the keyboard (`moxi._settle._decide`), so S2 needs a run-time declaration in rounds and no core change.
