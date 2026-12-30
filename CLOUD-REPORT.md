# B1 build: the 3 small fixes of services

## Slice 1: every fix of small-fixes.md

### Commits

- `120152bb7` services: give the background-shell mark a shorter name (fix 1)
- `77d04346d` services: wait for a stopped daemon to read stopped before the verdict (fix 3)
- `305df9e8c` services: drop the scroll to an addressed row once the person has acted (fix 2)

### The fixes, one line each

1. **background-shell-mark-path: made**, in `120152bb7`. The mark's name is the session id's sha256 cut to its first 16 hex characters (`MARK_NAME_CHARS`).
2. **services-row-scroll-moves-the-page-under-a-press: made**, in `305df9e8c`, to the rule as the fix writes it.
3. **services-stop-says-not-stopped-on-macos-though-it-works: made**, in `77d04346d`. After a stop the re-read reads again every 0.1 s while the daemon reads active, for at most 5 s, then judges as before.

The commits went in the order 1, 3, 2: no fix names another of this round after it, so the order was free, and fix 3 was the shorter one to finish while fix 2's browser test took shape.

### What was built

**Fix 1** (`packages/services/src/moxi_services/background_shell.py`, `packages/services/tests/test_background_shell.py`, plus `packages/services/CHANGELOG.md`):
- `_mark` names the mark by `sha256(session).hexdigest()[:MARK_NAME_CHARS]`, 16 characters (64 bits): plenty to tell one session's mark from another's in one account's folder.
- With a state folder 200 characters deep, the mark's path is now 200 + `/background-shell-marks/` (24) + 16 = 240 characters, under Windows' 260. Before, it was 288.
- New test `test_a_deep_state_dir_keeps_the_marks_path_under_windows_limit`. It sets services' state root (`MOXI_SERVICES_STATE_HOME`) so that the state folder is exactly 200 characters. It runs the reminder through the real after-tool row, and checks that the reminder comes once and that the mark's path is under 260 characters. Without the fix it fails: `assert 288 < 260`. Linux has no 260 limit, so the write itself can't fail here. The length is what the test can hold on every system.
- The test name says `state_dir`, not `folder`: the names check (MX3) refuses `folder` in a definition's name.

**Fix 3** (`packages/services/src/moxi_services/acts.py`, plus `packages/services/tests/test_acts.py` and `packages/services/CHANGELOG.md`):
- `_check_running(row, want=False)` (the re-read after a daemon's stop) now passes its first read through `_read_until_stopped`. While the read says `active`, that reads again every `STOP_READ_EVERY_S` (0.1 s), until a read doesn't, or until `STOP_WAIT_S` (5 s) has passed. Then the verdict is as before.
- Start and restart (`want=True`) are as before: the fix names only the stop.
- The wait comes after the act's core lock is let go (`_run_body` holds `_locked()` only around the act), so it holds up no other act.
- It runs on every system, not only macOS. A stop that reads stopped at once (systemd, Task Scheduler) costs one read, as before.
- **Another file:** the fix names only `acts.py`. I added two tests in `packages/services/tests/test_acts.py` so that the wait has a test that fails without it:
  - `test_a_stop_reads_again_until_the_daemon_has_ended`: the fake supervisor's unit reads active for the first three reads after the stop, then stopped. The stop exits 0. Without the fix it exits 1 with `services/web reads active, not stopped`.
  - `test_a_stop_that_does_not_end_fails_after_the_wait`: a unit that stays active fails after the wait, with the same line as before. The wait is cut to 0.2 s for the test.

**Fix 2** (`packages/services/web/src/page.ts`, `packages/services/tests/test_browser_put_back.py`, plus the built `packages/services/src/moxi_services/web/page.js` and `build-stamp.txt` from `npm run build`, and `packages/services/CHANGELOG.md`):
- The page listens on the window, in the capture phase and passively, for `keydown`, `pointerdown`, `touchstart` and `wheel` (`ACTS`). Any of them sets `#acted`. On the window, a press on the shell's own controls, such as the Pages button, counts as well.
- `pointerdown` counts at the press's start, so a press still under way counts.
- `#take`, the step that takes a new address (at connect, and at each new `route`), clears `#acted`: a new address starts the rule over.
- In `updated()`, the scroll asked for by `#openPending` is dropped, not put off, when `#acted` is set: `#scrollTo` is cleared either way. The row still opens as before (`#setOpen`, the address written back). With no act it scrolls as before.
- I did not count a `scroll` event. A scroll the page or the shell makes itself would count as the person's. A scroll by wheel, key or touch is counted through its own event. A drag of the scroll bar is counted only where the browser sends a `pointerdown` for it.
- Two new browser tests in `test_browser_put_back.py`. Each holds the rows read (`/m/services/api/rows`) at the network with `page.route`, opens `/m/services/row/sched/relay` at 390 by 500, and lets the read go:
  - `test_a_press_held_while_the_rows_arrive_keeps_the_pages_button_under_it`:
    - The mouse goes down on `#moxi-pages-button` before the rows are let go.
    - After the row has opened and two frames have been drawn, the button's box and `scrollY` (0) are unchanged.
    - The mouse goes up, and exactly one click has reached the button. That proves the fix with one press: the kit's `press` and band flip are not used, so there is no second press.
    - The row is left out of view.
    - Without the fix it fails: the button's top goes from 9.5 to -1985.5.
  - `test_with_no_act_of_the_persons_the_addressed_row_is_scrolled_into_view`: the row ends in view and `scrollY` is above 0, so the layout does put the row below the window. That guards the first test's premise.
- The test kit is unchanged (the fix forbids making it wait until the page has settled).
- `addressed` waits for the held route in short steps of 25 ms, at most 10 s in all. That is a bounded wait on a condition, not a fixed sleep: Playwright hands a held route over only while the test is inside one of its calls.

### Not looked at, as the fix asks: scrolls of the same kind elsewhere

I did not widen fix 2, and I did not check whether each of these waits for a read. A grep finds a scroll to a row or section in each package the fix names:
- rounds: `page.ts:468`, `:911`, `:1397`
- repo: `page.ts:433`
- loadout: `page.ts:658`
- launcher: `agents.ts:463`, `launches.ts:464`, `:472`, `prompt.ts:2117`
- usage: `prices.ts:198`, `sessions-tab.ts:417`
- projects: `page.ts:1253`

None of these was run under a press here, so none is shown to have the same fault.

### Tests and checks (all on Linux here, Chromium)

- services plain suite at fix 1's tip (`-n 2`): **2242 passed, 1 skipped** (81 s).
- services plain suite with fix 3 (`-n 2`): **2244 passed, 1 skipped** (79 s). Slowest test 1.18 s: no other test waits on the stop's 5 s.
- `test_acts.py` with fix 3, 5 times under `-n 2`: 142 passed each time.
- `test_browser_put_back.py`, `-m browser`: 2 passed at the base; 4 passed with fix 2 (21.8 s). The two new tests, 5 times under `-n 2`: 2 passed each time (7.2 s).
- Without each fix, its new test fails (checked by stashing the source change): fix 1 `288 < 260`; fix 3 exit 1 `reads active, not stopped`; fix 2 the button moved from y 9.5 to y -1985.5.
- services browser suite in Chromium, whole (`-m browser`, `-n 2`): **219 passed** (407 s), with fix 2 in the tree, before its commit. It was not run again at the tip: the commit changed nothing since.
- `moxi-dev check --only names packages/services`: exit 0 before each commit.
- `ruff check` on each changed Python file: passed.
- `npm run check` (types and built files against a fresh build): passed, 13 packages.
- At the tip `305df9e8c`:
  - services plain suite (`-n 2`): **2244 passed, 1 skipped** (77 s).
  - `moxi-dev check --static`: exit 0. tags, refs, names, ruff, release, pronouns, machine, times, reads and starts passed. It printed `packages: none` for the committed tree, and its stamps and web steps read `not run`. So I ran these myself:
    - `npm run check`: passed.
    - services' Node tests, `npm test -w packages/services/web`: 144 passed.
  - `moxi-dev check --only lint packages/services`: sync pass, lint pass (import contracts kept, deptry clean), exit 0.
- Changed test files, for the lead's runs on Windows and macOS:
  - `packages/services/tests/test_background_shell.py`
  - `packages/services/tests/test_acts.py`
  - `packages/services/tests/test_browser_put_back.py` (skipped off Linux by the package's browser marks)

### What the next slice must know

There is no next slice. Nothing is left out, so no fix goes back with `moxi rounds fix back`.

- Fix 1's `after: moxi/start-line-per-package:B10` can't be checked here, since there is no round store. Nothing in this fix reads that round's work.
- Marks written by an older version under the 64-character name are left where they are. The new name doesn't match them, so a session that had a mark is reminded once more after the update, and the old file stays. Removing old marks would be a behaviour the fix's text doesn't name.

## Decisions the design left open

- **Fix 1, how much of the digest:** 16 hex characters. Light; forecloses nothing (the length is one constant).
- **Fix 3, the bound and the pace:** 5 s at most, a read every 0.1 s. The fix names "a bounded time" and the measured close took about 1 s. Light; forecloses nothing.
- **Fix 3, which acts wait:** only the stop, as the fix names. `disable` of a daemon also stops it, and its re-read (`_check_enabled`) still reads at once. On macOS it may show the same false `not stopped`. I didn't see it, so I left it alone. Light; it forecloses nothing, and the same helper can be called there if it shows.
- **Fix 2, what counts as an act:** `keydown`, `pointerdown`, `touchstart` and `wheel` on the window, not `scroll`. Light; forecloses nothing.
- **Fix 3, a test file the fix doesn't name:** tests in `test_acts.py`, so the wait has a test that fails without it. Light.
- No switch was added, no deploy step is needed, and nothing new was refused.

## The cloud session

**The notes copy:**
- It was at `/home/user/moxi-notes`, beside the checkout: 748M, 36,055 files. I can't tell how long its clone took; it was in place before my first command.
- Files I read:
  - `notes/designs/fixes-services-1/`: `cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`, `lead-notes.md`, `round-note.md`, `slices-b1.txt`
  - `notes/designs/fixes-ui-2/b1-build.md`: its slice section and "What fix 1 found"
- Files I was sent to that were there but I did not read: `designs/ui-page-connector/b5-live.md` (fault 2 of fix 3). The fix's text was enough.
- Files I was sent to that were not there: none. The two comms messages the fixes cite (`comms:4611686018427471666`, `comms:4611686018427472216`) are not in the copy. I went on from the fixes' text.

**What this session could not do that a builder on the lead's computer does:**
- The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here. No switch was needed.
- Windows (mini-2) and macOS (mac-1) runs, and a `moxi remote run`.
- Firefox and WebKit runs, a render set, and a look at what a render test draws.
- The commit skill's step (`moxi repo rules` and its Commit-Check trailer). The commits are in the repo's style with `[skip ci]` last.
- Skills (the commit skill, module-shaping): instead I followed CONTRIBUTING.md's naming rules, its CHANGELOG rule (a bullet at the top of `## Unreleased`) and its comment rules. No public surface was added beyond module constants.

**What I installed or worked around:**
- uv's `native-tls`, the `checker` user, uv and the CA bundle copied, tini from apt: about 1 min.
- Playwright wants revision 1248 and the image has 1243. I linked `/opt/pw-browsers/*-1243` under `/home/checker/.cache/ms-playwright/*-1248` (Chromium 159 started): under 1 min.
- `npm ci --prefer-offline` for the web build: 1 s.
- The base ref `ci/queue-a06ab10f1b36-1123` was gone. The fetch by commit id worked.

**Times (UTC, 2026-12-30):**
- First command: 01:45:15.
- Last push: the report's commit, just after 02:17.
- Test and check runs took about 17 min of the roughly 32 min of wall time: the browser suite 7 min, the plain suites 4 min, `--static` 3 min, the rest names, lint, repeats and single files.

**Tokens:** taken at 02:16:37 UTC from `/root/.claude/projects/-home-user/<session>.jsonl`, summed once per message id:
- input_tokens 155
- cache_read_input_tokens 8,550,268
- cache_creation_input_tokens 119,401
- output_tokens 35,680
- requests 82

## Hand-in

state: done
left: macOS proof of fix 3 on mac-1: `moxi services stop connector/server` exits 0 and no longer says `not stopped` (3 runs). Then `uv run --locked python -m pytest packages/services/tests/test_acts.py -k "stop_reads_again or does_not_end"` there.
left: Windows proof of fix 1 on mini-2 under a long work folder: `uv run --locked python -m pytest packages/services/tests/test_background_shell.py` (13 tests; 5 failed there before the fix).
left: Firefox and WebKit runs of fix 2's tests: `uv run --locked python -m pytest packages/services/tests/test_browser_put_back.py -m browser --ui-browser firefox`, and the same with `--ui-browser webkit` (on Linux: the package's browser tests skip off Linux). The Firefox run under load on mac1-vm, where the lost press was seen, is the one that matters.
left: render set for services, for the put-back page's render test: `uv run --locked python -m pytest packages/services/tests/test_browser_put_back.py -m render --ui-shots DIR`.
owed: the cloud check of the tip: `moxi rounds check moxi/fixes-services-1 B1 --wait`.
owed: services' plain suite on Windows and macOS: `uv run --locked python -m pytest packages/services/tests -n 2`.

All 3 fixes of small-fixes.md are made, one commit each: `120152bb7` (fix 1), `77d04346d` (fix 3), `305df9e8c` (fix 2), on `claude/cloud-build-fxsv1-b1` from base `a06ab10`. Each new test fails without its fix. The services plain suite (2244 passed, 1 skipped), its Chromium browser suite (219 passed), `--static`, lint and the web check are green on Linux. The finish is the lead's to queue after the check and the verification.
