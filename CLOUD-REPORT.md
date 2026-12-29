# B1 build: the 6 small fixes of ui

Branch `claude/cloud-build-fxu2-b1`, from the build's base `5de951b9426803350347e05169db523fd9cf1114`. No slice had been committed on it before this session (`git log 5de951b..HEAD` was empty at the start).

## Slice 1: every fix of small-fixes.md

### Commits

- `bb54ab430` ui: drop the word that no shipped module announces a pin kind
- `0ca96e231` ui: scale the Settings timing limits by the machine's measured speed

### The fixes, one line each

1. **ui-pages-button-gives-way-under-pointer-while-panel-reads: left out.** Cause found, but the mend needs a behaviour the fix's text doesn't name. See "What fix 1 found" below.
2. **ui-settings-timing-limits-do-not-fit-mini-1: made**, in `0ca96e231`. The limits now scale by the machine's speed, measured in the same run.
3. **ui-kit-render-test-times-out-in-firefox-on-windows: left out.** Its cause can't be found here: there is no Firefox, no Windows machine and no mini-2 log here, and GitHub's Windows jobs run ui in Chromium only.
4. **ui-webkit-on-githubs-macos-reads-the-page-inactive-so-focus-checks-fail: left out.** I can't tell from what I can run or read which of the two causes the fix names is the real one. It showed a second time today, at this build's base. See "What fix 4 found" below.
5. **ui-panels-doc-says-no-shipped-page-places-the-pin-control: made**, in `bb54ab430`. I dropped the sentence instead of listing what announces kinds and places the control, because such a list would only go stale.
6. **ui-settings-full-install-timed-test-over-its-budget-on-the-windows-test-machine: made by fix 2's commit**, `0ca96e231` (same test, same file, same cause). It has no commit of its own. Of the three choices the fix offers, I took the first: the test scales its limits by a measured machine speed. Whether mini-2 now passes is owed (see Hand-in).

### What was built

**Fix 5** (`packages/ui/docs/panels.md`, plus `packages/ui/README.md` and `packages/ui/CHANGELOG.md`):
- The docs sentence near line 177 is gone. Launcher announces `session` and rounds announces `round` (each declares `pin_kind`).
- Six web sources place `<moxi-ui-pin>`: launcher's launches, recent sessions and agents, projects' page, rounds' boxes and sessions' list. Any list in the doc would go stale as more pages add it.
- The README had the same false sentence ("No shipped module announces a kind yet.", line 435), so I removed it there too. That is the one file outside the fix's list, and this is why.

**Fixes 2 and 6** (`packages/ui/tests/test_browser_settings_timed.py`, plus `packages/ui/CHANGELOG.md`):
- **How speed is measured.** Just before the page opens, the test times `CONTROL_RUNS` (7) fresh starts of `python -P -m moxi config --help`. That is a Python start plus the core CLI's import, the work every section's read starts with, and the cost the old comment said is about six times slower on Windows.
- **How the limits scale.** Both limits are multiplied by `scale()`: the median start over `CONTROL_S` (35 ms, measured on this machine, where the page drew at 0.78–0.83 s and read at 1.76–2.14 s), at least 1. A machine as fast as that keeps the plain limits, so the limit is not raised for all.
- **The cap.** `most_scale()` caps the scale so the read's limit, timed slack included, never goes past the read's own `CONFIG_TIMEOUT` (10 s). Where the plain limit times the slack is already past it (Windows at CI's slack 2), the scale is 1. So a section that runs out its own limit still fails on any machine. That was the old comment's intent.
- **Other changes to the file.** The module-level `pytestmark` moved onto the page's test, so three new plain tests hold the scale and its cap and run in every pytest run. The printed line now gives the scale. The `timed_reading` budget is the scaled one.
- **Windows constant.** I kept `READ_S` on Windows at 5.0. The scale is applied on top of it, within the cap.

### Tests and checks (all on Linux here, Chromium)

- ui plain suite at the base: **2228 passed, 16 skipped** (220 s, `-n 2`).
- ui plain suite at the tip: **2231 passed, 16 skipped** (205 s, `-n 2`). The 3 new tests are the scale tests. They fail without the fix, because `scale` and `most_scale` don't exist there.
- `test_browser_settings_timed.py` page test, `-m "browser and slow"`:
  - 7 runs, all passed: 5 under `-n 2`, and 2 alone with `-s`.
  - Alone: drawn 780 ms, read 1763 ms, scale 1.00.
  - Under 6 busy loops on 4 cores: scale 2.07, drawn 948 ms, read 2348 ms, passed.
- ui browser suite in Chromium, in two parts: odd-numbered files of `test_browser_*.py` and `test_testing*.py`, **325 passed, 9 skipped** (641 s, `-n 2`); even-numbered, **287 passed** (314 s, `-n 2`). `test_testing.py`, the file fix 3 names, is in these and is green in Chromium. I did not run the browser suite at the base: the only test file these commits change is the timed test, which I ran on its own above.
- `moxi-dev check --static`: exit 0. Every step it runs passed: tags, refs, names, ruff, release, pronouns, machine, times, reads, starts.
- `moxi-dev check --only lint packages/ui`: exit 0 (sync and lint pass).
- `moxi-dev check --only names packages/ui`, `--only machine` and `--only refs`: pass. `ruff check` on the changed test file: pass.
- `tests/test_readme.py`: passed after fix 5.

### What fix 1 found

I made an instrumented Chromium run of `packages/services/tests/test_browser_put_back.py::test_put_it_back_puts_a_changed_env_line_back_and_the_approval_holds`. A throwaway observer in the kit's `_flip_band` logged, each frame and at each pointer event, the button's box, `scrollY`, what is under the button's centre, and every scroll and focus call with its stack. The probe was reverted and is not in any commit.

What moves the button is the window scrolling, not something covering it:
- On the first band flip (390 px), 32 ms after the press, the Services panel read (`data-reading` 1, then 4) lands.
- At 66 ms the Services page's `updated()` calls `scrollIntoView({block: "nearest"})` on the addressed row (`packages/services/web/src/page.ts:583`, set at `:709` once the rows read answers a pending row address).
- The window scrolls 385 px. The Pages button goes from top 16 to top −369, and the point under it becomes `moxi-services-page`.

In Chromium the press had already ended by then. Playwright scrolls the button back into view before the next press, so the test passes. In Firefox under load the scroll fell between pointerdown and pointerup, which matches the trace in the fix's text: up "hit a div", and the click went to `#moxi-shell`.

The fix asks to keep the button under the pointer in `shell.ts` or `shell.css`. When the cause is the page scrolling the window, the only shell-side way is a top line that stays put while the window scrolls (`position: sticky` on `.moxi-top`, with scroll padding so a page's `scrollIntoView` lands below it). That is a new behaviour on every page and changes every render shot, and the fix's text doesn't name it. The other ways are in other packages:
- Services scrolls to its row only before the person acts, or not while a press is under way.
- The kit flips the band only once the page has settled. That would hide the fault, which the fix forbids.

So I left fix 1 out for the lead to choose. It needs a ruling on a sticky top line, or a fix moved to services.

### What fix 3 found

The inner run's two errors are both the kit's first load of the shell:
- `Locator.wait_for ... #moxi-panel > moxi-ui-page` is `_open_settled` in `packages/ui/src/moxi_ui/testing/__init__.py:931`. A Firefox shot context there loads the landing twice per context.
- The four setup errors with a `TimeoutError` fit the same wait in `ui_contexts`' landing.

The fix names the lead's logs, mini-2-browser.log and mini-2-ff-again.log, which are not here. Without them, or a Firefox on Windows, I can't tell whether the inner shell server's start or the first page load gives out.

The fix asks whether GitHub's Windows shows it. It can't: ui's Windows job on GitHub runs Chromium only. In the last check runs the ui browser jobs are `windows-latest, chromium`, `macos-latest, chromium` and `macos-latest, webkit`. There is no Firefox job on Windows or macOS.

### What fix 4 found

- **Second occurrence.** The same six tests failed again on GitHub today, at this build's base `5de951b`: run 52593687155, job 162742056917, `browser-other (ui, macos-latest, webkit)`, 6 failed, 599 passed. So it was not seen only once.
- **Same worker.** All six failures were on worker `gw1`.
- **What "inactive" means.** Playwright's `to_be_focused` reads `inactive` either when the element is not its root's `activeElement` or when `document.hasFocus()` is false (`_activelyFocused` in Playwright's injected script). The log can't tell which.
- **A pointer towards the page losing its active state.** `test_panel_keys_work_with_focus_on_an_implicit_scroll_stop` sets the focus by script and then presses Tab, with no mouse press. That suggests the page lost its active state, not that WebKit doesn't focus a pressed button.
- **Why I made no change.** A mend that holds either way, such as making the page active when each test opens it or reading the focused element regardless of window activity, can't be checked without WebKit on macOS. I tried one (`page.bring_to_front()` in both files' `_open`) and reverted it, because nothing I can run here shows it works.

### What the next slice must know

There is no next slice. Fixes 1, 3 and 4 go back to wait:

    moxi rounds fix back moxi ui-pages-button-gives-way-under-pointer-while-panel-reads --reason "cause is the Services page scrolling its row into view; the ui-side mend is a sticky top line, a new behaviour to rule on"
    moxi rounds fix back moxi ui-kit-render-test-times-out-in-firefox-on-windows --reason "cause needs mini-2 Firefox and the lead's logs; GitHub's Windows runs ui in Chromium only"
    moxi rounds fix back moxi ui-webkit-on-githubs-macos-reads-the-page-inactive-so-focus-checks-fail --reason "cause not separable without WebKit on macOS; red again at 5de951b, job 162742056917"

## Decisions the design left open

- **How speed is measured (fixes 2 and 6).** I measured the machine's speed in the same run, from fresh starts of the core's CLI against a 35 ms reference. I did not use a set factor per machine, because `MOXI_TEST_TIMED_SLACK` already exists for that and the operator sets it. Weight: minor. It forecloses nothing: the slack still multiplies on top, and the reference can be re-set from the lead's machines.
- **Where the scale stops.** The cap is at the read's own `CONFIG_TIMEOUT`, so a section that runs out its own limit still fails. On a machine slower than the cap allows, the test stays red. That is the case for mini-2 reads above 10 s, which then cross the section limit itself. Weight: minor. It forecloses only a run that passes a section waiting out its limit.
- **Windows constant.** I kept `READ_S` = 5.0 on Windows instead of letting the measured start replace it. Weight: minor. It can be dropped once mini-2's figures with the scale are in.
- **Fix 6 has no commit of its own.** It is made by fix 2's change. Weight: minor.
- **Fix 1 needs a ruling.** A sticky top line in ui, or a fix in services: a design question for the lead. Weight: major for fix 1. Nothing was built.
- **No switch and no deploy step.**

## The cloud session

- **The notes copy.**
  - It was at `/home/user/moxi-notes`: 742 MB, 35,636 files outside `.git`. It was already cloned when the session started, so I can't tell how long the clone took.
  - Files I read: `notes/designs/fixes-ui-2/cloud-prompt-b1.md`, `brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md`, `round-note.md`, `lead-notes.md` and `slices-b1.txt`. From `notes/designs/listed-fixes-band-flip-press/` I read `b1-build.md` (lines 1–44, for the trace fix 1 names).
  - Files I was sent to that are not there:
    - comms:4611686018427467386, 4611686018427467521 and 4611686018427468202 (comms messages, named in small-fixes.md). I went on without them.
    - `mini-2-browser.log` and `mini-2-ff-again.log` (fix 3). Without them, I could not establish fix 3's cause.
    - `fxu1-b1-cmp-{base,tip,base2,tip2}-mini-2.log` (fix 6). I went on without them.
    - The band-flip build's scratch trace `services-pair-load-3-trace.tar.gz` and `bfp-b1-22086-event-probe.log` (fix 1). I went on: my own probe found the cause.
    - CONTRIBUTING.md was in the moxi checkout and I read it. There was no module-shaping skill, which I didn't need because no public surface changed.
- **What a builder on the lead's computer does that this session could not:**
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - test runs on mini-2 (Windows), mac-1 (macOS) and mini-1;
  - Firefox and WebKit runs, and a render set;
  - the commit step's `moxi repo rules` and its Commit-Check trailer (here: the repo's message style, no trailers, `[skip ci]`);
  - the commit skill (here: CONTRIBUTING.md read in its place: CHANGELOG bullets at the top of Unreleased, names and units rules).
- **Installs and workarounds:**
  - uv `native-tls`, the `checker` user, uv and the CA bundle copied, and tini from apt: about 1 min.
  - Playwright's chromium-1248 symlinked to the preinstalled 1243 build: about 1 min.
  - `moxi-dev check` and probes run with HOME, MOXI_HOME, XDG and MOXI_ANCHOR_HOME under `/home/checker/scratch/home`: about 2 min.
  - The test fence refused my probe's log file and stripped my env var, so the probe printed to stdout instead: about 3 min.
  - A local `main` branch set to the base, so `moxi-dev check --static` compares with it. It is not pushed.
- **Times (UTC):**
  - first command 19:44:18, last push at the end of this report's commit, about 20:29;
  - test and check runs took 32 of the about 45 minutes of wall time: the base and tip plain suites, the browser parts, the timed-test runs, the probe runs, static, lint and names.
- **Tokens:** measured at 20:27:06 UTC from `/root/.claude/projects/-home-user/c06581a4-e490-5a86-8c12-6ff9a00a3a3b.jsonl`, counting each message id once: input_tokens 191, cache_read_input_tokens 12,833,856, cache_creation_input_tokens 171,404, output_tokens 56,817, over 102 requests. The few requests after that point are not counted.

## Hand-in

state: done
left: fix ui-pages-button-gives-way-under-pointer-while-panel-reads: cause found (Services' page.ts scrollIntoView of the addressed row after its rows read scrolls the window under the press); a ui-side mend is a sticky top line, which needs a ruling
left: fix ui-kit-render-test-times-out-in-firefox-on-windows: cause not established without mini-2 Firefox and the lead's logs
left: fix ui-webkit-on-githubs-macos-reads-the-page-inactive-so-focus-checks-fail: cause not separable without WebKit on macOS; red again at 5de951b (run 52593687155, job 162742056917)
owed: Windows (mini-2, PowerShell, from packages\ui): uv run --locked python -m pytest tests\test_browser_settings_timed.py -p no:cacheprovider -q ; then uv run --locked python -m pytest tests\test_browser_settings_timed.py -m "browser and slow" -s -p no:cacheprovider -q, twice, alone (the printed scale and both times; fix 6's figures were drawn 2.8–3.5 s, read 9.0–11.4 s)
owed: macOS (mac-1, from packages/ui): timeout -s INT -k 30 300 uv run --locked python -m pytest tests/test_browser_settings_timed.py -p no:cacheprovider -q ; then timeout -s INT -k 30 300 uv run --locked python -m pytest tests/test_browser_settings_timed.py -m "browser and slow" -s -p no:cacheprovider -q
owed: mini-1 (from packages/ui), three times: timeout -s INT -k 30 300 uv run --locked python -m pytest tests/test_browser_settings_timed.py -m "browser and slow" -s -p no:cacheprovider -q (fix 2's figures to compare: drawn 1.9–2.8 s, read 5.0–6.3 s)
owed: Firefox and WebKit (Linux, from packages/ui): timeout -s INT -k 30 300 uv run --locked python -m pytest tests/test_browser_settings_timed.py -m "browser and slow" -s -p no:cacheprovider -q --ui-browser firefox ; the same with --ui-browser webkit
owed: render set: none is due, since no page's files changed

The build made fixes 2, 5 and 6 and left 1, 3 and 4 out with what was found. Changed test file for the lead's Windows and macOS runs: `packages/ui/tests/test_browser_settings_timed.py`. Fix 5 changes only docs. The lead queues the check and the finish.
