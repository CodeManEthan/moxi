# Fix pass (buu-b6-f1): notes so far

Early notes of the fix pass, at 06:23 UTC; the full report replaces this at the end.

- Start: claude/cloud-build-buu-b6-f1 from a0728f07f9 (present after one fetch). No merge of main.
- Server side done in the tree, not yet committed: L1 (an open round's stages keep their newest
  landed build's words off the strip), L4 (a failing openings read keeps the repo's range words),
  L6 (the longer form of an incomplete build). Their new tests in test_page_usage.py are red
  without the source change (7 failed) and green with it (59 passed).
- Left: L2, L5, L7, L8 (page, browser and privacy tests). L3 takes no action, per the brief.
