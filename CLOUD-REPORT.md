# Cloud build of tests-red-by-chance B1: notes in progress

Started 2026-12-31 05:21:44 UTC from base 84833db5b80aefafe7ee90ec7de4b481bbd3523e.

- S1 (ui): the phone band's red (`assert False` on the panel's page read after the
  stream's refusal) brought about in Chromium by holding the ui page's script until the
  stream had been answered twice; the revoked phone's red (`Page.goto: Navigation to
  ".../signin" is interrupted by another navigation to ".../signin?n=<hex>"`) brought
  about by holding the stream's reopening past the revoke and answering it just before
  the test leaves the page. Fixes in work.
- S2, S3: not started.

The full report replaces this file at the end.
