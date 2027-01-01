# Merge of main (sar-b3-m1): notes so far

From a cloud session, first command 2027-01-01 04:04:54 UTC.

- Base: `claude/cloud-build-sar-b3-build-2-sar-b3-f1-sar-b3-f2-sar-b3-f3`, last code commit
  `6863d5403` (checked). Main's commit to merge, `cb0340c765781b159cb203a2b050484eb4f98d5f`, fetched.
- `git merge --no-ff --no-commit`: conflicts in feed.ts, view.ts, views.ts, web/test/views.test.mjs
  and the built web files (page.js, window.js, project-facts.js, build-stamp.txt), as the brief said.
- memory-page B6 is not on main: `openRoute` still gives `?archived=1` for an answer from an
  archive folder. It stays as main has it; the new test covers the link.
- The merge is being settled; this file is replaced by the report at the end.
