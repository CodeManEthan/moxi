# Python and browser tests that word a date: cloud build notes (in progress)

Branch claude/cloud-build-pwd-b1 from 09bc31e8cc884e8cea63074ce409390ee0b78c7f (fetched by its id; ci/main fetched too). First command 15:39:55 UTC.

So far:
- Sandbox set up (uv with system certificates, user checker, tini, faketime, Chromium 1243 linked as the revision Playwright asks for, 1248).
- Search: test files under packages/*/tests holding a short date ("Nov 8", "Dec 1"): 26; holding 2026: 490; union 495.
- libfaketime (`faketime -f "@2027-01-02 12:00:00"`, TZ=UTC) hangs pytest-xdist workers and some single-process waits; with FAKETIME_DONT_FAKE_MONOTONIC=1 runs finish. Many browsers-package tests fail under it for reasons other than the date; reds are told apart by running each file at the real time too.
- First red by the date: packages/cache/tests/test_times.py::test_the_lowered_date_uses_the_date_form (expects "on Nov 8" for 2026-11-08, gets "on 2026-11-08" at Jan 2, 2027).
