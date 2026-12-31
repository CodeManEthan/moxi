# Fix pass (tos-b2-f1), in progress

Cloud session notes, written early. Base 1e0957cbc9 (the first builder's tip, the same files as 3f0f3371c1).
No merge of main. Baseline at the base: services' plain suite, 2294 passed, 1 skipped (119 s, Linux, -n 2).

Plan: the thirteen findings of verify-b2-tos-b2-vb1.md under design v10 (section 3, "Removing a service"):
listeners in a child of `moxi.proc.run` (60 s, end_leftovers, a tag per row), the child ending when services ends,
a removal claim per row, the created stamp exact, the uninstall refusing while a listener package is installed.

## Hand-in

state: left
left: the whole fix pass; this commit holds notes only
