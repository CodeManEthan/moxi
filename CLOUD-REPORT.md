# B1 build: 3 small fixes of usage

Branch claude/cloud-build-fxus3-b1, from base 0ea338773ce6fd3e396a292be76bc690f43bc0fe (the
ci/queue ref was gone; the base commit was fetched by its id). No slice was on the branch
before this build.

## Slice B1: the fixes of small-fixes.md

### usage-one-early-reset-recorded-and-told-up-to-four-times: made

Commit a0eb4f022e1c. Its message lost the blank line between subject and body, so git
reads the whole first paragraph as the subject. It was already pushed, so it was not
amended.

- `packages/usage/src/moxi_usage/readings.py`: `_note_unscheduled_reset` records nothing
  when its account window (account, harness, limit_id, window_minutes) already has a row
  whose `scheduled_reset_at` is within the new constant `RESET_SAME_SECONDS` (60 s) of the
  reset time the reading would record. This covers both causes in the fix's text: the
  same 0% answer stored from two sources milliseconds apart, and the stale reading of the
  old percent and old reset time that comes in after the reset and makes the next 0%
  reading look like a second reset. The 60 s allows for a provider whose reset time moves
  by a few seconds. The module doc says the rule. Rows already stored stay.
- `packages/usage/src/moxi_usage/notices.py`: not changed. The notice fires once per
  recorded row, so with one row there is one message. The test below shows it through
  `notices.run`. That is why the second file the fix names has no change.
- Tests are in `packages/usage/tests/test_unscheduled_resets.py`. The fix's text names no
  test file, and that file is where the rule's tests already live, so the new tests went
  there.
  - `test_one_early_reset_stored_from_two_sources_and_read_stale_again_is_recorded_once`
    replays the reset of 2026-12-29: two sources 3 and 16 ms apart, stale readings 25 s
    and 50 s later (the second with its reset time 4 s on), then 0% readings. It expects
    one row.
  - `test_a_later_early_reset_of_the_window_is_recorded_again`: a later early reset of
    the same window, with a new passed-over reset time, and another account's reset are
    still recorded.
  - `test_one_early_reset_read_from_two_sources_and_stale_again_is_told_once`: one
    message and one firing.
  - All three fail at the base: with the readings.py change stashed, the result was 3
    failed and 47 passed.
- Tests on Linux, Chromium:
  - `packages/usage/tests/test_unscheduled_resets.py`: 50 passed.
  - usage's whole suite at -n 2: 3379 passed, 5 skipped, 79 s.
  - usage's browser suite (`-m browser -n 2`): 234 passed, 735 s.
- Checks: `moxi-dev check --only names packages/usage` passed. `ruff` passed on both
  touched files.

### usage-first-pass-bench-near-its-limit-on-windows: left out

The fix turns on the history of the timed show for this test on mini-2. That history is
not here and no Windows machine is reachable, so its cause can't be established from what
this session can run or read.

What I found on Linux. All runs were `pytest -m "timed or slow or not slow" -s -k
first_pass_after_the_upgrade`, 4 workers, on an otherwise idle 4-core sandbox, not under
`moxi-dev timed`'s gate:

| commit | ratio (first pass after the upgrade / rebuild) |
|---|---|
| 7ec2729be9 (last pass on mini-2) | 1.14, 1.11 |
| 415d8ce31c (red on mini-2) | 1.08 |
| base 0ea3387 / a0eb4f0 | 1.14, 1.12, 1.13 |

- On Linux nothing moved between 7ec2729be9 and 415d8ce31c. Here the test sits about 7%
  under its 1.2 bound even when the machine is quiet.
- An earlier build on Linux read 1.03 (listed-fixes-usage b1-build).
- One quiet run on mini-2 in the notes read 0.96 (ci-fixes b37-build).
- macOS reads 1.27 to 1.72 (fewer-install-questions b1-build).
- So on Linux it is close under the bound, not far under. Whether that holds on mini-2
  is the question the fix asks, and its record there answers it.
- The test's assertion takes no `timed_slack()`. It is a ratio, which the timed rule
  leaves alone.

Not guessed at. Owed on mini-2: read the timed show's record of this test across quiet
runs. If it sits near 1.2, find what moved it between 7ec2729be9 and 415d8ce31c. If it
sits far under, make the gate leave it unmeasured on a busy machine.

### usage-month-names-and-500-rows-red-in-webkit-on-macos: left out

Both cases need WebKit on macOS, to read the month-name boxes and the console message
that names the refused sheet. The fix itself says to run them on mac-1 first, and WebKit
isn't available here. In Chromium both pass as part of usage's browser suite: 234
passed. Nothing was changed. The fix goes back to wait:
`moxi rounds fix back moxi usage-month-names-and-500-rows-red-in-webkit-on-macos --reason "needs WebKit on mac-1 to read the boxes and the console message"`.
The bench fix goes back the same way:
`moxi rounds fix back moxi usage-first-pass-bench-near-its-limit-on-windows --reason "needs mini-2's timed record of the test"`.

### What the next slice must know

- None follows.
- Changed test files for the lead's Windows and macOS runs:
  `packages/usage/tests/test_unscheduled_resets.py`.

## Decisions

1. **The tolerance for "the same reset time" is 60 s (`RESET_SAME_SECONDS`).** Weight:
   minor.
   - The fix asked for "a few seconds". 60 s is far under any window's length, the
     shortest being 5 h.
   - It forecloses one case: a second early reset of one window whose passed-over reset
     time is within 60 s of the first one's. Claude keeps its reset time across an early
     reset, so a second early reset inside the same Claude period, with an unchanged
     reset time, now gives no row and no notice. The fix's text asks for this rule, so
     I followed it.
   - The lead may want to judge whether Claude's case needs a narrower key.
2. **notices.py is unchanged.** Weight: minor. One row means one firing, so the notice key
   needed no change. Firings already sent from earlier duplicate rows stay in the record.
3. **Fix order.** The reset fix was built first, then the bench was measured. Neither
   names the other with `after:`, and the bench fix led to no code. Weight: none.
4. **No skill here.** Naming and commit form followed CONTRIBUTING.md and `git log`.
   - The new constant has a unit suffix, `_SECONDS` (MX1).
   - Commits carry no Commit-Check trailer, because there is no `moxi repo rules` here.

## Checks

- `moxi-dev check --static`: exit 0 (names, ruff, tags, refs, reads and the others pass).
- `moxi-dev check --only lint`: usage passes (import contracts kept, deptry clean). It
  fails in moxi-dev only:
  `tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing from the dependency definitions`.
  This build doesn't touch moxi-dev, so the failure is at the base too.
- No deploy step, no switch.

## The cloud session

- **The notes copy:**
  - It is at /home/user/moxi-notes: 760 MB, 36,634 files outside .git. The clone was
    already there when the session started, so I can't time it.
  - Files read in notes/designs/fixes-usage-3: cloud-prompt-b1.md, brief-b1-build-1.md,
    base-b1-1.md, small-fixes.md, lead-notes.md, slices-b1.txt, round-note.md, and the
    heads of queue-fxus3-b1-vb1.md and queue-fxus3-b1-rjudge.md.
  - Excerpts read for the bench history: listed-fixes-usage/b1-build.md,
    ci-fixes/b37-build.md, fewer-install-questions/b1-build.md,
    timed-windows-fixes/live-s8.md, timed-tests/refresh-2026-11-15.md and
    timed-tests/design-records.md.
  - Files I was sent to that are not here:
    - the comms messages 4611686018427466962, 4611686018427472302 and
      4611686018427471948, named in small-fixes.md. I went on from the fixes' text.
    - the timed show's history on mini-2, named by the bench fix. I couldn't go on
      without it, so that fix is left out.
    - the design: there is none for this round; "reads: nothing named".
- **What this session could not do:**
  - the rounds commands: claim, next, check, merge-target, finish, switch, fix back.
  - mini-2 (Windows) and mac-1 (macOS) runs.
  - Firefox and WebKit runs, a render set, and a look at a render picture.
  - `moxi repo rules` and its Commit-Check trailer.
  - the skills (commit, module-shaping).
  - the scheduled timed run under `moxi-dev timed`'s gate.
- **Installs and workarounds:**
  - uv native-tls, the checker user, uv and the CA bundle, and tini: about 1 min.
  - Chromium symlinked from 1243 to the 1248 that Playwright asks for: about 1 min.
  - The ci/queue ref was gone: the commit was fetched by its id, a few seconds.
- **Times (UTC):**
  - first command 09:36:41.
  - first push 09:41:45.
  - last push: the report commit, about 10:12.
  - Test and check runs took about 25 of the 35 minutes: usage suite 1.5, bench 7,
    browser 12, static and lint 5.
- **Tokens, taken 10:10:48 UTC** (the newest transcript under /root/.claude/projects, once
  per message id): input 96, cache read 4,473,531, cache creation 88,865, output 15,735,
  requests 51.

## Hand-in

state: done
left: usage-first-pass-bench-near-its-limit-on-windows (needs mini-2's timed record; left out, see above)
left: usage-month-names-and-500-rows-red-in-webkit-on-macos (needs WebKit on mac-1; left out, see above)
owed: Windows, mini-2: `cd packages/usage; uv run --locked python -m pytest -p no:cacheprovider -q tests/test_unscheduled_resets.py`
owed: macOS, mac-1: `cd packages/usage; uv run --locked python -m pytest -p no:cacheprovider -q tests/test_unscheduled_resets.py`
owed: Firefox and WebKit: `uv run --locked python -m pytest packages/usage/tests -m browser -n 2 --ui-browser firefox` and `--ui-browser webkit`. This build changes no page, so it has no render set.
owed: `moxi rounds fix back` for the two fixes left out, as written above.
owed: `moxi-dev check --only lint` fails in moxi-dev (`_wmi` DEP001 in tests/test_kit.py). That failure isn't from this build.

The reset fix is made in a0eb4f022e1c. Its tests are red at the base and green at the tip
on Linux. The other two fixes are left out because their causes can only be seen on
mini-2 and mac-1.
