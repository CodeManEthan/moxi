# Fix pass (acy-b1-f1): notes so far

Interim notes; the full report replaces this file at the end.

- Branch claude/cloud-build-acy-b1-f1 from 727622c5a1 (the first builder's tip). No merge of main.
- L1 and L4 are being fixed in packages/launcher by design v2, section 1, points 4, 6, 7 and 8: the put-off and drop words join the hold words for every yes, and where the eight words alone would have read no answer, every word of a yes has to be a known one (point 7's list).
- test_allow_list.py with the fix: 858 passed (-n 2, this sandbox). Without the fix, 130 of its tests fail. The whole launcher suite is running.

## Hand-in

state: left
left: the whole launcher suite, the browser tests, the static and lint checks, the commit of the fix and the report
owed: none yet
