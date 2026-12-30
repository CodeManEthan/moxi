# Fix pass (lcc-b2-f1): notes so far

Work in progress, from claude/cloud-build-lcc-b2-build-2 at 30717a06b. Read: the brief, lead-finding-b2-l9.md,
verify-b2-lcc-b2-vb1.md, b2-build.md, the B2 code (cloud_split.py, cloud_check.py, cloud_send.py,
cloud_place.py) and B1's receipt (moxi-dev check.py).

L1's stop is not met: B1's receipt lists one `suite` session for every package of its `packages`, always
(check.py, `order = [*chosen, ...]`), so a package of the pick with no suite session is a receipt that left
it out; the judge can require one without a change to the receipt's format.

Baseline of the eight named test files runs at the base. Slice 1 (the judge) is being built.
