# Fix pass (pbc-b2-f1) — notes in progress

Branch `claude/cloud-build-pbc-b2-f1`, from 15cb44fbcd59ee708c94d80ac7b8f886859e8f48.
No merge of main (the cloud prompt forbids it).

Found so far: every finding L21 to L31 of verify-b2-pbc-b2-vb1.md reads true against
the code at the start (`render_step.py`, `sweeping.py`, `next_step.py`). Fixes for all
eleven are written in the working tree; the render and verdict tests pass with them
(178 passed, Linux, -n 2); the new tests for each finding are being written.
The full report replaces this file at the end.
