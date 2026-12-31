# B1 build: 4 small fixes of ui

Branch `claude/cloud-build-fxui4-b1`, base `da7565c944532844c8d28bc18b16f7f2a4a31796`, built in
a cloud session in place of the lead's computer. One slice: the four fixes of
`small-fixes.md`, each made or left out below, one commit per fix made.

No slice was committed on the branch before this build (`git log da7565c9..` was empty when
it began).

## Slice B1: the fixes of small-fixes.md

| fix | result | commit |
| --- | --- | --- |
| ui-webkit-on-githubs-macos-reads-the-page-inactive-so-focus-checks-fail | made | `6855439e9` |
| ui-snapshot-two-tests-time-out-on-the-windows-test-machine | made (the bound); a second step left to the lead, below | `f46345ad3` |
| ui-settings-borders-test-reads-before-firefox-settles | not made here: already made at the base by `01295b0dc` | none |
| ui-open-last-row-squares-off-a-tables-bottom-corners | made | `7e996bac8` |

The commits were made in the order fix 4, fix 1, fix 2 (no fix names one after another, so the
order carries nothing).

### ui-open-last-row-squares-off-a-tables-bottom-corners: made, `7e996bac8`

- `packages/ui/web/src/kit.ts`: `.moxi-box > .moxi-table > :last-child` gets
  `border-bottom-left-radius` and `border-bottom-right-radius` of `--moxi-radius-lg`, beside
  the first child's top rule. Written as the two corner properties, not the `border-radius`
  shorthand, so a table of one child keeps its top corners too. The file's head comment says
  so. The rebuilt `packages/ui/src/moxi_ui/web/client.js` and `build-stamp.txt` (by `npm run build`;
  no other package's built files changed) and a CHANGELOG line go with it.
- Test: `packages/ui/tests/test_browser_borders.py::test_an_open_last_row_keeps_the_boxs_bottom_corners_round`,
  for each of the four colour sets, at 1280 and 390 px. It mounts a kit table in a
  `.moxi-box` in a shadow root that adopts `kitStyles` and tints an open row as Loadout does
  (`moxi-ui-row[open] { background: var(--moxi-selected-soft) }`), opens the last row, and
  reads a pixel just inside each of the box's four corners (it waits for six still frames,
  as the file's other strips do). Both bottom corners must match the top ones and not the
  tint. Against the base `client.js` it fails at every set and width
  (`assert ((241, 241, 239) != (241, 241, 239))`, the tint, in plain-day). With the fix it passes.
- Runs (Chromium): the new test 5 times under -n 2, 4 passed each time. `test_browser_borders.py`
  whole, 22 passed.
- The Loadout page itself was not shot (render, below).

### ui-webkit-on-githubs-macos-reads-the-page-inactive-so-focus-checks-fail: made, `6855439e9`

What the job's log shows (GitHub job 162089467253, run of batch 1086 at `838ea22c7f`; I read
its log through the API):

- All six focus failures ran on worker `gw1`. The pins file's five failed between two progress
  lines 4 min 17 s apart (23:00:38 to 23:04:55 UTC), and the panels failure is the first `F` in
  the same stretch. The seventh failure, `test_browser_settings_timed.py`, failed on its time
  bound (12.6 s against 8 s) on `gw0`: the runner was loaded.
- `test_order_by_keys_and_by_dragging_unpin_and_the_order_after_a_reload` passed its
  `expect(remove).to_be_focused()` (after `.focus()` and a key) and failed about 20 s later
  at line 1025, after a mouse press.
- Tests in the same run that need a mouse press to leave the focus on the pressed button
  passed. One is `test_a_second_unpin_pressed_while_the_first_is_out_removes_both`: there
  `pinned.ts` moves the focus to Pin something only if the focus was in the removed row
  (`#focusNeighbour`, guarded by `focused !== undefined`).
- Playwright's `to_be_focused` is `activeElement === node && node.ownerDocument.hasFocus()`
  (read in the installed driver, `_activelyFocused`). "inactive" is what it reports for both
  cases.
- Across the 165 most recent queue runs I could list (some job lists returned a server
  error), that job ran to an end once, this one; every other run of it was cancelled. So
  "seen once" means the job finished only once.

Finding: the page lost its active state (`document.hasFocus()` false) on one worker for a
stretch. "WebKit there does not focus a pressed button" does not fit the log: it would fail
in every test and on both workers, and it would fail the tests that passed above.

Change, in the two files the fix names:

- `test_browser_pins.py` gets `_expect_focused(locator, *, timeout_ms=WAIT_MS)`. It waits
  until the page's focus, followed through each shadow root, is on the locator's element,
  and fails with where the focus is after the time. It replaces every
  `expect(...).to_be_focused()` in both files (31 in pins, 13 in panels). `not_to_be_focused`
  (one, in panels) stays as it was. So the checks hold whether or not the window is active,
  and they still hold exactly where the page put the focus.
- `test_browser_panels.py::test_panel_keys_work_with_focus_on_an_implicit_scroll_stop` moves
  the focus with the kit's `tab()`. That helper's docstring in `moxi_ui/testing/browser.py`
  says WebKit on macOS skips controls on a plain Tab and walks them on Option-Tab. This holds
  the test in the "WebKit does not focus" case too, for the key. It is the same key on every
  other engine.
- Not done: no `bring_to_front` and no change to how the tests press. The log gave no cause
  for those.
- Probe: in Chromium, a page with another page brought to the front keeps
  `document.hasFocus()` true, so the inactive state can't be made here. A test that fails
  without the change can only be seen in WebKit on macOS (owed, below).
- Runs (Chromium): `test_browser_pins.py` and `test_browser_panels.py` together, 106 passed,
  5 times under -n 2.
- Correction to the commit's prose (pushed, so not amended): it says the other focus checks
  "passed on the other worker". The log shows they passed in the same run. It doesn't show on
  which worker.

### ui-snapshot-two-tests-time-out-on-the-windows-test-machine: made, `f46345ad3`

The comms message the fix points to is not here, so I worked from the fix's text and the code.

- `TimeoutError: timed out` is the raw socket's timeout in the file's `_get` (and
  `_get_with_head`), bound at 15 s.
- The shell's `_needing` layer (`serve.py`) makes any request under `/m/` wait for the first
  snapshot, up to `FIRST_WAIT`, which is also 15 s (`snapshot.py`). Only then does it route or
  answer. A module's address then needs the module's server too.
- `snapshot.py`'s docstring says a cold first listing on a loaded Windows machine was
  measured at up to 20.5 s. Both tests' first request is to a module's address on a
  cold shell.
- Probe on Linux (a temporary test, not committed): the first listing was made to take 14 s
  before the real one. With the 15 s bound, `_get` read `TimeoutError` at 15.0 s. With the
  new bound, it read the shell's own answer at 15.0 s: the listing 503
  (`{"error":"listing","module":"snone"}`), because the listing plus the real command ran
  past `FIRST_WAIT`.

Change: `ANSWER_WAIT_S = FIRST_WAIT + PROC_WAIT_S` bounds both socket helpers. Every
assertion is unchanged.

Left to the lead, and not made, since it would loosen a test or change the shell:
- If the Windows machine's cold listing runs past 15 s, the first request now reads the 503
  "listing" answer, and the test fails on its `== (200, ...)` assertion instead of a timeout.
  That would mean the shell's `FIRST_WAIT` is shorter than that machine's cold listing.
- `test_a_cold_first_listing_has_the_time_it_needs_and_mounts_the_modules` holds that the
  first request is the module's. Only a longer `FIRST_WAIT` (shell code, not named by the
  fix) keeps that true there.
- The Windows run (owed) tells which of the two it is.

Runs: `test_snapshot.py` whole, 123 passed, 1 skipped. The two tests 5 times under -n 2,
2 passed each time.

### ui-settings-borders-test-reads-before-firefox-settles: already made at the base

- The red run the fix cites is GitHub run 52807606930, batch 1155, tip `04162fec9c`. That
  tip does not hold `01295b0dc` ("ui: wait for the page to settle before reading borders",
  2026-12-30 13:55 -0600). The build's base does.
- `01295b0dc` is the fix's own text: `_capture_still_strip` waits until the table's box
  is the same over six frames (`_JS_WAIT_FOR_STILL_BOX`), reads the four boxes in one call
  (`_JS_TABLE_BOXES`), takes the picture, and reads the boxes again. If they moved it tries
  again, five times at most. It also takes five pixels across the gap and wants the border
  colour exactly once within a pixel of the row's edge.
- I changed nothing, so there is no commit.
- The fix's proof, 20 greens in a row in Firefox on Linux, can't be run here (owed). In
  Chromium, `test_settings_and_phones_borders` passed 20 runs in a row (4 sets each, -n 2).

### What the next slice must know

There is no next slice. The tests these fixes touched: `packages/ui/tests/test_browser_borders.py`,
`packages/ui/tests/test_browser_pins.py`, `packages/ui/tests/test_browser_panels.py`,
`packages/ui/tests/test_snapshot.py`.

## Tests and checks

All runs were in this sandbox: Linux, 4 cores, Chromium only, as user `checker`, at most
-n 2, each one bounded by `timeout`.

- At the base, `packages/ui` without browser tests: 2323 passed, 16 skipped, 207 s.
- At the tip (`f46345ad3`), `packages/ui` without browser tests: 2324 passed, 15 skipped, 197 s.
- At the tip, `packages/ui` browser tests in Chromium, in four parts:
  - `test_browser_borders.py` to `test_browser_place.py` (alphabetical, 10 files): 212
    passed, 1 failed, 2 skipped, 192 s.
  - The next 10 files: 292 passed, 303 s.
  - The last 9 files: 169 passed, 7 skipped, 377 s.
  - The browser tests in files not named `test_browser_*`: 69 passed, 88 s.
- The one red: `test_browser_gate_pages.py::test_a_revoked_phones_sign_in_page_shows_the_removed_screen_with_no_tap[full-400]`,
  in a file this build does not touch.
  - At the tip it passed alone (4 passed), then 3 runs of its whole file (80 passed each).
  - With the base `client.js` put back, 2 runs of its whole file passed (80 each).
  - Only the failing line was kept from that run, so I don't know its assertion. I can't say
    whether it is red at the base: it did not come again at either.
- The new and changed tests' repeats (5 each, -n 2) and the 20 runs of the settings borders
  test are in each fix's section above.
- `uv run --locked moxi-dev check --only names packages/ui`: pass.
- ruff on each touched file before each commit: pass.
- `moxi-dev stamp`: pass.
- `npm run check`: 14 packages, types and built files match.
- `npm test --workspaces --if-present`: 14 workspaces, 0 failed (ui's 486 passed).
- `uv run --locked moxi-dev check --static`: exit 0. It read "packages: none" since the
  repository's main here is old. Tags, refs, names, ruff, release, pronouns, machine, times,
  reads and starts passed.
- `uv run --locked moxi-dev check --only lint packages/ui`: sync pass, lint pass (deptry: no
  issues).
- `moxi rounds check` was not run here; the lead or the queue sends it.

## Decisions

- Fix 3 is counted as already made at the base, with no commit of its own. Weight: low. It
  forecloses nothing: if Firefox is still red at the tip, it is a new finding against
  `01295b0dc`'s wait.
- Fix 1: Playwright's `to_be_focused` is replaced in both files by a wait on where the page
  holds the focus. Weight: medium. A test there no longer fails when the window is inactive
  but the focus is right. That is the point of the fix, but it means these tests no longer
  catch a page that leaves its window inactive, and no test caught that before.
  `not_to_be_focused` is left as it was. It forecloses nothing: other files keep
  `to_be_focused`.
- Fix 2: only the bound is changed. A `FIRST_WAIT` shorter than a Windows cold listing is
  reported, not changed (shell behaviour, a file the fix doesn't name). Weight: medium. It is
  the lead's call if the Windows run then shows the 503.
- Fix 4: a render test was not added. The kit's CSS reaches every page with a `.moxi-box`
  table. The new borders test fills one such table and checks its corners by pixel, but it
  is not marked render. A render of the Loadout page with a row open would be in loadout, a
  second package. Weight: low.
- No switch, no deploy step, no setting added.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout. Size 804M, 38391 files.
  I could not tell how long its clone took: it was cloned before my first command.
- Files of it I read: `notes/designs/fixes-ui-4/cloud-prompt-b1.md`, `brief-b1-build-1.md`,
  `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `round-note.md`, `slices-b1.txt`.
- Files I was sent to that were not there:
  - `b1-build.md`: named by the brief, for earlier slices' sections. None were built, so I
    could go on without it.
  - The round's design: the brief says to read "the frozen design" and its builds section's
    entry. There is none for this fix round, and the lead note says small-fixes.md is the
    scope. I went on.
  - The commit skill and the module-shaping skill: named by the brief's lines.
  - The comms message 4611686018427470758 (fix 2) and 4611686018427474619 (fix 4): named by
    small-fixes.md. I went on from the fixes' text.
- What this session could not do that a builder on the lead's computer does, each in a line:
  - the rounds commands: claim, next, check, merge-target, finish, switch;
  - `moxi repo rules` and its Commit-Check trailer;
  - the commit skill: I committed in the repo's style from git log, under this place's
    identity, with `[skip ci]` last;
  - Windows (mini-2) and macOS (mac-1) runs, and `moxi remote run`;
  - Firefox and WebKit runs;
  - the render step and a look at its pictures;
  - the module-shaping skill: not needed, since no public surface was added.
- Without the skills I used CONTRIBUTING.md for the rules: CHANGELOG only for a change a
  user sees (the kit fix), none for test-only commits (as `01295b0dc` and `9aba5724d` did),
  no tags in code or commit prose.
- What I installed or worked around:
  - uv's `native-tls` and the CA bundle for the checker user, under 1 min;
  - the checker user and tini: tini's apt install took about 15 s;
  - Playwright 1.58 wants Chromium revision 1248 and the preinstalled one is 1243. I
    symlinked `chromium-1248` and `chromium_headless_shell-1248` to the 1243 folders, under
    1 min, and it ran.
  - `npm ci` at the root for the web build, under 1 min.
  - The GitHub job logs read through `gh api`: a few minutes, the run survey included.
  - One rule broken: once, a probe pytest run (fix 2's 14 s probe, about 35 s) ran beside the
    background repeats of fix 1's files. Both passed. Otherwise every pytest run was one at
    a time.
- Times (UTC), on 2026-12-31: first command 02:14:52, last push the report's own push, about 03:18 (this commit).
  About 45 of the 62 minutes of wall time were test and check runs (the base run, the
  whole suite at the tip, the repeats, the 20 runs, the static check and lint).
- Tokens: summed at 03:16 UTC from `/root/.claude/projects/-home-user/<session>.jsonl` (the newest),
  once per message id. The figures:
  - input_tokens 233;
  - cache_read_input_tokens 17,507,735;
  - cache_creation_input_tokens 180,833;
  - output_tokens 60,098;
  - requests 124.

## Hand-in

state: done
left: the fix's proof of the Firefox borders test on Linux, 20 greens in a row: `for i in $(seq 1 20); do timeout -s INT -k 30 600 uv run --locked python -m pytest packages/ui/tests/test_browser_borders.py -m browser --ui-browser firefox -k settings_and_phones -n 2 -q || break; done`
left: Windows (mini-2), the snapshot fix: `timeout -s INT -k 30 900 uv run --locked python -m pytest packages/ui/tests/test_snapshot.py -n 2 -q`, run twice; a 503 "listing" in place of the TimeoutError is the `FIRST_WAIT` question above
left: macOS (mac-1) in WebKit, the focus fix: `timeout -s INT -k 30 1800 uv run --locked python -m pytest packages/ui/tests/test_browser_pins.py packages/ui/tests/test_browser_panels.py -m browser --ui-browser webkit -n 2 -q`
left: Windows and macOS runs of every changed test file, in each engine there: `packages/ui/tests/test_browser_borders.py`, `packages/ui/tests/test_browser_pins.py`, `packages/ui/tests/test_browser_panels.py`, `packages/ui/tests/test_snapshot.py` (e.g. `timeout -s INT -k 30 1800 uv run --locked python -m pytest <file> -m browser --ui-browser <chromium|firefox|webkit> -n 2 -q`, and test_snapshot.py without `-m browser`)
owed: Firefox and WebKit runs of `packages/ui/tests/test_browser_borders.py::test_an_open_last_row_keeps_the_boxs_bottom_corners_round`: `timeout -s INT -k 30 900 uv run --locked python -m pytest packages/ui/tests/test_browser_borders.py -m browser --ui-browser firefox -k open_last_row -n 2 -q` (and `--ui-browser webkit`)
owed: the render step at the tip (`moxi rounds render`) and a look at its pictures, the Loadout page with a row open among them
owed: `moxi rounds check` at the tip
owed: the lead's call on fix 3, made at the base: closed as made, or back to wait with `moxi rounds fix back moxi ui-settings-borders-test-reads-before-firefox-settles --reason TEXT`

The fixes are in three commits on `claude/cloud-build-fxui4-b1`: `7e996bac8` (kit corners),
`6855439e9` (focus checks), `f46345ad3` (snapshot bound). This report is the last commit. The
settings borders fix needed no commit: `01295b0dc` in the base already does what its text
asks. All Chromium runs at the tip are green except one gate-pages red that did not come again.
Nothing of this session is still running.
