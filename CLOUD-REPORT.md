## Fix pass (pbc-b1-f1)

Built in a cloud session on branch `claude/cloud-build-pbc-b1-f1`, starting from
e6088e8e8 (the first builder's tip, the same files as 9cff496e24). Every run below
was on the cloud sandbox (Linux, 4 cores, Chromium 1243 under Playwright's revision
1248 name), as a non-root user, one pytest run at a time, at most `-n 2`.

- **Merge**: none. Main was not fetched or merged, as the brief's note says.
- **Commits**: 89a4cfed6 `ui, usage: fixed text only when a render test asks, and a seed
  on the shot clock` (L16, L17, L18), and ce90be413 `usage: the session tab's render
  tests seed from the shot clock` (L18, a second render test of usage with the same
  cause, found by the proof). **New tip: ce90be413** (the report commit follows it).
- **Citations moved**: none.

### L16 (major): fixed text only when asked for

`ui_render`'s `render(page, *, module, route="", fixed_text=False, clock_at=None)`:
`fixed_text=True` hands `shoot_page` the `FixedText` with pytest's temp root. Without it
`shoot_page` gets `None`, so a module of another project is shot as its page draws
(`packages/ui/src/moxi_ui/testing/__init__.py`). Every render test of Moxi's own
packages passes `fixed_text=True`: 87 calls in 53 test files of 13 packages, plus
moxi-dev's empty-page render test (`packages/moxi-dev/src/moxi_dev/empty_page/test_empty_page.py`),
which `moxi-dev shots` runs for Moxi's own modules. That is one word on each call, so no
shared place was needed. The kit's module doc, the README's render-test and fixed-text
paragraphs and the CHANGELOG entry state the default: off unless asked for, and Moxi's
own render tests ask for it.

Tests:
- `packages/ui/tests/test_testing.py::test_ui_render_writes_fixed_text_only_when_asked_and_fixes_the_clock_at_clock_at[as-it-draws]`
  and `[fixed-text]`. An inner render run in its own process draws `seen at 2:05 PM,
  took 14m` on the page before each shot and reads it back after the shot. Without the
  argument the text is unchanged at all three shots. With `fixed_text=True` it reads
  `seen at 00:00 AM, took 00m`. Before the fix, ui_render always rewrote the text, so
  `[as-it-draws]` failed.
- In `test_the_fixture_page` (the inner run of
  `test_ui_render_with_ui_shots_shoots_the_page_and_writes_its_record`), a call without
  the argument now asserts `shoot_page` gets `fixed_text=None`.

### L17 (minor): one temp path of exactly 100 characters

`FIXED_TEMP_CHARS = 100` and `FIXED_TEMP = "/tmp/test-run-000…"`, padded with zeros to
exactly 100 characters (`packages/ui/src/moxi_ui/testing/browser.py`). The README says
so. Test:
`packages/ui/tests/test_browser_fixed_text.py::test_the_temp_path_reads_one_path_of_100_characters_so_a_path_that_clips_still_clips`.
It pins the length and checks that the run's real temp path is shorter. A box a few
pixels narrower than `in <tmp>/made/notes.md` clips that text. After `fix_text` the
text reads `in <FIXED_TEMP>/made/notes.md` and still clips. Against the old 13-character
path, the length assertion fails, and so does the clip: the fixed text fits the box.

### L18 (major): usage's render-test seed on the shot clock

`ui_render` takes `clock_at`, a time in seconds since the epoch. With it, the shots fix
the page's clock at that time instead of at the call's second. The record's `clock_at`
says which time was used.

- `packages/usage/tests/test_browser_marks.py`: the module fixture `seeded_at` is the
  start of the half hour the module runs in. `SEED` counts each call back from it
  (argv[3], no longer `time.time()`), and the render test passes
  `clock_at=seeded_at`.
- `packages/usage/tests/tab_shells.py` and `test_browser_session_tab.py` (second commit):
  the same for the session tab's three render tests. `seed_shell(..., at=)` passes the
  time to `SEED` and to `READINGS` through `seed_readings(..., at=)`. Without `at`, both
  count from the moment they run, as before, so every other usage test seeds as it did.

Why the half hour and not the call's second: a session's curve labels the whole hours
its calls span (`timeLabels` in `packages/usage/web/src/opened-session.ts`), so where
the labels fall depends on where the seed sits within the hour, whatever the page clock
says. Seeding from the call's second would still move them. A seed on the hour would fix
them, but it puts the warm sessions' last calls up to an hour behind the real clock.
usage then reads them as cold. I probed it: with the seed 3,599 s back, marks'
`test_the_running_sessions_past_their_2x_mark_rise_first_with_cold_and_the_resume_cost`
failed with `planner` cold. On the hour or the half hour, the calls of the pages shot
(`builder-1`, 60 to 40 minutes before; the dearest session, 24 to 20 minutes before) span
no whole hour away from the curve's ends, so the curve draws the same either way. The
subagent's calls fall at the same seconds of their minute. Both files pass with the seed
1,799 s back, the worst case: 11 and 15 passed. `put_clock`'s cache records stay on the
real clock. The pages draw them only as text, which fixed text writes in one form, and
cache reads a record with an old `seen_at` as stale. No shipped code in usage changed.

Why the second commit: the first proof (89a4cfed6) left 14 pictures of
`usage:sessions/claude/0190d000-…-000000000001/a0190d000000000011` different, at every
width. The subagent line read `2 requests from 00:00 to 00:00` in one run and
`2 requests at 00:00` in the other: whether its two calls fall in one minute depended on
where the real clock stood. That is the same cause as L18 in another usage render test's
seed (tab_shells'), so it got the same fix. I read the brief's "test_browser_marks.py's
SEED and whatever else its render tests draw from it" as covering usage's render-test
seeds. I list it below as a decision.

### The proof again: two runs of ce90be413

On the cloud sandbox, one run after the other, in each package's folder:
`uv run --locked python -m pytest -m render -p no:cacheprovider -q --ui-shots=<run>/<package>
--ui-shot-widths=390,1280,1440,1920 --ui-shot-dark-widths=1280`. A picture is one page at
one width, band state and theme, its tiles together.

| Package | Pages (same names both runs) | Equal pictures | Equal files | Run 1 | Run 2 |
|---|---|---|---|---|---|
| services | 12, yes | 168 of 168 | 268 of 268 | 204 s | 207 s |
| usage | 11, yes | 151 of 154 | 220 of 226 | 458 s | 458 s |
| statusline | 1, yes | 14 of 14 | 22 of 22 | 18 s | 18 s |
| loadout | 13, yes | 182 of 182 | 374 of 374 | 230 s | 223 s |
| comms | 3, yes | 41 of 42 | 60 of 61 | 122 s | 119 s |
| cache | 1, yes | 14 of 14 | 11 of 11 | 19 s | 19 s |
| all | 41, yes | 570 of 574 | 955 of 962 | 1051 s | 1044 s |

The four that differ, each cropped where the pixels differ and looked at:
- `usage:compare/claude/0190d000-…-000000000001/claude/0190d000-…-000000000002` at 390,
  band hidden; `usage:sessions/claude/0190d000-…-000000000001` at 390, band hidden;
  `usage:sessions/claude/0190e000-…-000000000401` at 390, band shown. In all three, the
  page's tab strip is scrolled to another place (the leftmost tab cut at another point,
  the open tab's box in another place), in one 277 × 40 px band and nowhere else. This
  is the tab strip scrolling its open tab into view, the redraw-or-scroll case the design
  allows. The first builder saw the same at 390 on other usage pages.
- `comms:agent/planner` at 1440, band hidden: `1 message held` in one run, `2 messages
  held` in the other. The page drew while the test's second message was still arriving.
  The first builder saw the same: the redraw case.

No difference had any other cause, and the compare made no allowance. The first proof,
at 89a4cfed6, gave usage 133 of 154: the 14 subagent pictures above, the tab strip at 390
in 6, and `builder-1`'s page at 390 in 2. Its other packages were equal, except comms,
which was 42 of 42 that time.
`builder-1`'s page (`…401`), 14 differing pictures in the first builder's runs, now
differs only at 390 through the tab strip. The runs printed the same known failures both
times: services 2, comms 1, cache 1, each `another render test already shot <page>`, as
the first builder's runs did.

### Test files this build changes, by package

- cache: test_browser_page.py
- comms: test_browser_page.py, test_browser_words.py
- launcher: test_browser_agents.py, test_browser_components.py, test_browser_home_address.py,
  test_browser_home_asks.py, test_browser_home_line_seat.py, test_browser_home_options.py,
  test_browser_home_panel_feed.py, test_browser_home_recent_sessions.py,
  test_browser_home_sheet.py, test_browser_home_title.py, test_browser_project_facts.py,
  test_browser_title.py, test_browser_tools.py
- loadout: test_browser_shelf.py
- moxi-dev: src/moxi_dev/empty_page/test_empty_page.py (run by `moxi-dev shots`, not by
  moxi-dev's suite)
- projects: test_browser_github.py, test_browser_home_projects.py, test_browser_panel.py,
  test_browser_whole.py
- repo: test_browser_history.py, test_browser_page.py
- rounds: test_browser_home_feed.py, test_browser_home_questions.py, test_browser_page.py,
  test_browser_rounds.py
- services: test_browser_log.py, test_browser_page.py, test_browser_phone.py,
  test_browser_put_back.py, test_browser_run_sessions.py, test_browser_state_facts.py
- sessions: test_browser_acp.py, test_browser_asks.py, test_browser_list.py,
  test_browser_pin.py, test_browser_thread_activity.py, test_browser_typed.py
- statusline: test_browser_page.py
- turns: test_browser_page.py
- ui: test_browser_fixed_text.py, test_browser_home.py, test_browser_modules.py,
  test_browser_rail.py, test_browser_settings.py, test_testing.py
- usage: tab_shells.py (a helper), test_browser_cloud_copy.py, test_browser_marks.py,
  test_browser_overview.py, test_browser_prices.py, test_browser_projects.py,
  test_browser_session_tab.py, test_browser_sessions.py

Outside ui and usage, the only change in each file is `, fixed_text=True` on its
`ui_render` calls. Without `--ui-shots`, `ui_render` runs only the clipped-text check,
where the argument changes nothing.

### Runs (cloud sandbox, Linux, Chromium), at ce90be413

- ui plain, `pytest packages/ui -n 2`: 2302 passed, 16 skipped, 190 s.
- ui browser, all its test files with `-m browser -n 2`, in two parts: 619 passed, 9
  skipped, 829 s; 70 passed, 99 s.
- usage plain, `pytest packages/usage -n 2`: 3323 passed, 5 skipped, 62 s.
- usage browser, `-m browser -n 2` over all its test files: 234 passed, 590 s. Every
  browser file falls in the first of the two halves; the second half had none.
- moxi-dev plain, `pytest packages/moxi-dev -n 2`: 3297 passed, 19 skipped, 202 s.
- Render tests (`-m render -n 2`, the clipped-text form) of the packages the proof doesn't
  shoot: launcher 21 passed (185 s), projects 8 passed, repo 2 passed, rounds 6 passed,
  sessions 16 passed, turns 1 passed. The proof above ran the render tests of services,
  usage, statusline, loadout, comms and cache in shot form, twice.
- Each touched package's tests/test_contract.py ran in the plain runs above (ui, usage,
  moxi-dev).
- Five repeats under `-n 2` of the new and changed tests that wait on a process or a
  page: the new test_testing.py test (both cases) with test_browser_fixed_text.py: 8
  passed each time, 22 to 24 s. test_browser_marks.py with test_browser_session_tab.py:
  26 passed each time, 62 to 64 s.
- Earlier, while building: test_browser_fixed_text.py with test_testing.py (all marks,
  `-n 2`): 156 passed and 2 errors in teardown (`Browser.close: no running event loop`, in
  `test_the_clip_check_passes_whole_text_and_what_is_cut_on_purpose[under-a-fixed-overlay]`
  and `test_a_test_shell_that_lists_no_modules_in_its_time_raises_with_the_error`). Both
  passed when run again alone, and the whole ui browser run above passed with no error. I
  didn't run them at the base.
- `moxi-dev check --static`: names, refs, ruff, release, pronouns, machine, times, reads
  and starts pass. Tags fail only on CLOUD-REPORT.md (this report naming L16, L17 and L18,
  as the build report must). No tag is in code, tests, docs or commit messages.
- `moxi-dev check --only lint packages/ui packages/usage packages/moxi-dev`: the import
  rules are kept in all three, and deptry is clean for ui and usage. It fails on moxi-dev's
  `tests/test_kit.py:960: DEP001 '_wmi'`, a file this build doesn't touch, so it is the
  same at the base. Left as found.
- `moxi-dev check --only names` on all 14 touched packages: clean. `ruff check` on every
  touched file: clean.

### Decisions

- **L18 widened to the session tab's render-test seed** (tab_shells' `SEED` and
  `READINGS`, through an `at` keyword on `seed_shell` and `seed_readings`). It has the
  same cause and was found by the proof. Without it usage stays 14 pictures short of the
  done-when. Weight: major, since the brief named marks' seed alone. It forecloses
  nothing: usage's other tests seed as before.
- **The seed's time is the start of the half hour, not the call's second**, so the curve's
  hour labels and the subagent's minute land alike in every run. The hour would put the
  warm sessions past their cache (see L18). In a zone a whole number of half hours from
  UTC the curve still draws alike; in a zone at a quarter-hour offset the hour labels of
  `builder-1`'s curve can differ between half hours. Weight: minor.
- **`ui_render` gains `clock_at`**, a public keyword of the test kit, off unless given. It
  is what lets a test seed "from the time the page's clock is fixed to". Weight: minor; no
  switch and no deploy step.
- **`fixed_text` is set by a word on each call**, not in a shared place. moxi-dev's
  empty-page test asks for it too. Weight: minor.
- **`put_clock`'s records stay on the real clock** (see L18). Weight: minor.

### The cloud session

- **The notes copy**: at `/home/user/moxi-notes`, beside the checkout. 759 MB and 36,602
  files (`find -type f`, its `.git` included). It was cloned before the session started, so
  I can't tell how long the clone took. Read in `notes/designs/pictures-beside-checks/`:
  `cloud-prompt-pbc-b1-f1-fix.md`, `cloud-brief-pbc-b1-f1-fix.md`,
  `verify-b1-pbc-b1-vb1.md`, `lead-notes.md`, `b1-build.md` and `design.md`. No file the
  brief or the design named was missing from the copy. The helper scripts under the lead's
  tmp folder (vm-suite.sh, vm-static.sh, mini2-turn.sh), the comms messages the brief cites
  and the module-shaping and commit skills aren't notes files and aren't here. None of
  them stopped the work.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): there is no
    round store, and no switch was owed;
  - runs on mini-2, mac-1, mini-1 and mac1-vm (Windows, macOS), Firefox and WebKit runs, a
    render set: listed as owed below;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: the commits carry a
    plain body ending `[skip ci]`;
  - the module-shaping and commit skills: I read CONTRIBUTING.md in their place. Bool
    parameters are keyword-only (`fixed_text`, and `clock_at` names a time, not an amount).
    The new constant carries its unit (`FIXED_TEMP_CHARS`). Comments say what the code
    does. The CHANGELOG entry stays the top bullet of `## Unreleased`. No version changed.
- **Installed or worked around**: uv set to trust the system certificates, a `checker`
  user, tini, and Playwright's Chromium name (revision 1248) linked to the preinstalled
  1243 build: about 3 minutes. The harness moved several waits to the background; I waited
  on each.
- **Times (UTC)**: first command 09:02:56. First push 09:08 (notes), fix pushed 09:20, the
  second fix 10:01, last push the report's own commit at about 11:40. About 2 h 20 min of
  the wall time was test, shot and check runs: the two proofs 37 min each, the whole
  suites, render runs and repeats 48 min, the static check and lint 5 min, and the rest
  slice runs and probes.
- **Tokens** (this session's transcript, each assistant message counted once by its id,
  taken at 11:29 UTC): input 201, cache read 16,061,268, cache creation 181,608, output
  60,965, 107 requests.

## Hand-in

state: done
left: the whole suites (plain and `-m browser`) of the 11 other packages whose render tests now pass `fixed_text=True`: cache, comms, launcher, loadout, projects, repo, rounds, services, sessions, statusline, turns. Each `uv run --locked python -m pytest packages/<pkg> -n 2`, then `-m browser` in capped parts, launcher's browser tests in four parts of at most 140. Their render tests ran here; each file's only change is the argument.
owed: Windows run (mini-2): uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py packages/ui/tests/test_testing.py packages/ui/tests/test_browser_home.py packages/ui/tests/test_browser_modules.py packages/ui/tests/test_browser_rail.py packages/ui/tests/test_browser_settings.py -m "browser or not browser" -n 2
owed: macOS run (mac-1): uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py packages/ui/tests/test_testing.py packages/ui/tests/test_browser_home.py packages/ui/tests/test_browser_modules.py packages/ui/tests/test_browser_rail.py packages/ui/tests/test_browser_settings.py -m "browser or not browser" -n 2
owed: Windows and macOS runs of the other changed browser test files, per package, each as uv run --locked python -m pytest <files> -m "browser or not browser" -n 2: the files are listed above under "Test files this build changes". usage's browser tests skip off Linux by their own mark.
owed: Firefox run: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py packages/ui/tests/test_testing.py -m browser --ui-browser firefox -n 2
owed: WebKit run: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py packages/ui/tests/test_testing.py -m browser --ui-browser webkit -n 2
owed: the render step at the tip: moxi rounds render moxi/pictures-beside-checks B1
owed: the check: moxi rounds check moxi/pictures-beside-checks B1 --wait

L16, L17 and L18 are fixed and committed (89a4cfed6, ce90be413), with nothing left
uncommitted. Two runs of ce90be413 gave 570 of 574 equal pictures over services, usage,
statusline, loadout, comms and cache, with the same page names. services, statusline,
loadout and cache are equal. The three usage pictures and one comms picture that differ
are the redraw-and-scroll cases the design allows, each named above. The finish is the
builder's in the commission, but this pass hands in and the lead queues the finish.
