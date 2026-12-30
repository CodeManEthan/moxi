# B1 build: making pictures repeat

Round moxi/pictures-beside-checks, stage B1, built in a cloud session on branch
`claude/cloud-build-pbc-b1` from base b8650e4a5a021d4241892e0263335eafbc06b83a. Both
slices are built, each in one commit. Every test run below ran on the cloud sandbox
(Linux, 4 cores, Chromium 1243 under Playwright's revision 1248 name), as a non-root user,
with at most `-n 2`, one run at a time.

## S1: fixed text in shoot_page and moxi ui shots

Commit 860d2a602 `ui: write times, lengths and the temp folder in one form before each shot`.

What it built:

- `packages/ui/src/moxi_ui/testing/browser.py`: `FixedText` (its `temp_dirs`, and
  `paths()`, each folder as given and resolved, with `/` and with `\`, longest first),
  `fix_text(page, fixed)` and the page script behind it, `FIXED_TEMP` (`/tmp/test-run`),
  `FIXED_DIGITS` and `FIXED_AGO_DIGITS`; `shoot_page(..., fixed_text=None)` calls
  `fix_text` after `settled` and just before each take (`_tiles`), the first take and
  each `require_stable` retake. The script walks the document and each open shadow root
  (a queue of roots, each element's `shadowRoot` added), rewrites text nodes (not in
  `script` or `style`) and the value of text-like `input`s and `textarea`s, once per
  call, and returns how many it changed. It never watches the page, so a page that puts
  its own text back costs at most the bounded takes `require_stable` already has.
- What it matches (only well-formed text):
  - a time of day `H:MM` or `HH:MM`, optional `:SS`, optional `AM`/`PM` (with or without
    a space), hour 0 to 23 (1 to 12 with AM/PM), minutes and seconds 0 to 59; not after
    a word character, `:`, `.`, `/`, `\`, `+` or `-` (so not inside an ISO stamp after
    `T`, nor an offset), not before a word character, `:`, `.digit`, `Z`, ` UTC` or an
    offset. It reads `00:00 AM` (12-hour, the gap kept) or `00:00`, `:00` added with
    seconds.
  - a length: a number, optional fraction, then `ms` or `s` (a space allowed) or `m`,
    `h`, `d` (no space), not inside a word or a number, not after `<` (so `<1m` stays).
    The whole part becomes zeros, at least `FIXED_DIGITS[unit]` of them and never fewer
    than it had; the fraction keeps its count of digits as zeros.
  - a spelled length before `ago` (`12 minutes ago`): zeros, at least two.
  - each temp folder form, read as `FIXED_TEMP`, before the time and length rules.
- `packages/ui/src/moxi_ui/shots.py`: `--fixed-text` (off by default); `open_browser(...,
  fixed_text=False)` and `_shoot(..., fixed_text=False)` hand `FixedText()` to
  `shoot_page`. The module doc says so.
- `packages/ui/README.md`: the option's row in the shot runner's table and a "Fixed
  text" paragraph saying what is written, the widths, what stays, and when to use it and
  when not; the test kit's `FixedText` argument. `packages/ui/CHANGELOG.md`: one entry.
- Tests: new `packages/ui/tests/test_browser_fixed_text.py` (5 tests):
  `test_fixed_text_writes_times_and_lengths_in_one_form_and_leaves_faults` (35 lines of
  text, in the light DOM, in an open shadow root and in a text field; `NaN:NaN`, a raw
  ISO stamp, `Z`, ` UTC`, a fraction, an offset, out-of-range hours and minutes,
  `1280px`, a hash, `5 m`, `v1.5s` and `16:9` stay; a second call changes nothing),
  `test_the_temp_path_reads_one_path_as_given_and_resolved_with_either_slash` (a symlink
  given, the resolved path and both slashes matched),
  `test_without_fixed_text_a_page_is_shot_as_it_is` (off by default: other bytes, the
  page's text untouched), `test_with_fixed_text_two_drawings_of_other_times_shoot_the_same_bytes`,
  `test_a_page_that_puts_its_own_text_back_is_shot_as_it_draws` (a MutationObserver
  that restores its text: the shot ends within its takes). In
  `packages/ui/tests/test_shots.py` the fake browser takes and keeps `fixed_text`, and
  `test_fixed_text_is_off_unless_asked_for` reads `False` without the flag and `True`
  with it. In `packages/ui/tests/test_browser_shots.py`
  `test_with_fixed_text_two_pages_of_other_times_are_shot_the_same` runs the real
  runner in its own process over two pages that differ only in a time and a length:
  their pictures differ without the flag and are byte-equal with it.

Tests and checks (cloud sandbox, Linux):

- `pytest packages/ui -n 2` (plain, browser tests deselected): 2302 passed, 16 skipped,
  203 s.
- `pytest packages/ui/tests/test_testing.py packages/ui/tests/test_browser_shots.py
  packages/ui/tests/test_browser_fixed_text.py -m browser -n 2`: 71 passed, 93 s.
- `moxi-dev check --only names packages/ui`: clean. `ruff check` on the touched files:
  clean.

What the next slice must know: the argument is `fixed_text=FixedText(temp_dirs=(...))`;
`None` is today's behaviour.

## S2: Moxi's render tests ask for it; a fixed page name in launcher

Commit c5b2a6ce1 `ui, launcher: render tests shoot with fixed text and a fixed page name`.

What it built:

- `packages/ui/src/moxi_ui/testing/__init__.py`: `ui_render`'s shots hand `shoot_page`
  `FixedText(temp_dirs=(str(tmp_path_factory.getbasetemp()),))`. Under xdist that is the
  worker's own temp root (`.../popen-gwN`), so the worker's number does not show either.
  The fixture's doc, the README's render-test paragraph and a CHANGELOG entry say so.
- `packages/ui/tests/test_testing.py`: the inner render run's `test_the_fixture_page`
  asserts each `shoot_page` call gets that `FixedText`.
- `packages/launcher/tests/test_browser_home_address.py`:
  `test_the_box_on_an_earlier_launch_and_on_a_gone_preset_renders_whole` launched
  headless and shot `ui:box/again/<random uuid>`. It now gives that launch the id
  `earlier-launch` (`with_fixed_id`: every column of the launch log that names a launch,
  `*request_id`, `relaunch_of`, `resume_of`, foreign keys off for the update), checks the
  row reads back with its brief, and shoots `ui:box/again/earlier-launch`. Its other
  expectations (posture text, the go button) all ran on the renamed row and pass.

Two runs of one commit (c5b2a6ce1, a clean tree), on the cloud sandbox, one after the
other: in each of services, usage, statusline, loadout, comms and cache, from the
package's folder, `uv run --locked python -m pytest -m render -p no:cacheprovider -q
--ui-shots=<run>/<package> --ui-shot-widths=390,1280,1440,1920 --ui-shot-dark-widths=1280`,
the command `moxi-dev shots` runs for a package, with no `--ui-shot-pages`. A picture is
one page at one width, band state and theme, its tiles together.

| Package | Pages (same names both runs) | Equal pictures | Equal files | Run 1 | Run 2 |
|---|---|---|---|---|---|
| services | 12, yes | 168 of 168 | 268 of 268 | 223 s | 208 s |
| usage | 11, yes | 134 of 154 | 210 of 226 | 471 s | 459 s |
| statusline | 1, yes | 14 of 14 | 22 of 22 | 19 s | 18 s |
| loadout | 13, yes | 182 of 182 | 371 of 371 | 228 s | 226 s |
| comms | 3, yes | 41 of 42 | 60 of 61 | 129 s | 121 s |
| cache | 1, yes | 14 of 14 | 11 of 11 | 20 s | 18 s |
| all | 41, yes | 553 of 574 | 942 of 959 | 1090 s | about 1050 s |

So the done-when holds for services, statusline, loadout and cache, and the page names
are the same for all six; usage and comms still differ in 21 pictures, none of them in
text the rewrite is for. Each pair was cropped where the pixels differ and looked at:

- usage, 17 pictures (every shot of `usage:sessions/claude/0190e000-...-000000000401`, 14,
  and `usage` at 1440, 3): **where** a chart draws a time, not its text. The session's
  time axis has one `00:00` tick in one run and two in the other, and on `usage` the
  `full 00:00` marker of the window chart sits a few pixels apart. The test seeds its data
  from the real clock while the page's clock is fixed at the call's second, so the ticks
  fall at other places as the minute moves. No text rule can mend that; the test's seed
  would have to be fixed to the shot clock. Left as found: the brief makes no allowance in
  a compare and names no change to usage.
- usage, 3 pictures (`usage:prices`, `usage:sessions/claude/0190d000-...-000000000001` and
  its `.../a0190d000000000011`, each at 390, band hidden): the page's tab strip is
  scrolled to another place (`Prices` fully in view in one run, cut in the other). A page
  caught while it scrolls its tab into view: the "caught while it redraws" case.
- comms, 1 picture (`comms:agent/planner` at 1440, band hidden): `1 message held` in one
  run, `2 messages held` in the other, so the row wraps differently. The page drew while
  the test's second message was still arriving: data, not a time.

The runs also printed, both times alike, failures that are no fault of this build: in a
run with no `--ui-shot-pages`, a second render test of a page already shot fails with
`another render test already shot <page>` (services 2, comms 1, cache 1: tests
parametrised over `ui_times`, or two tests of one page); `moxi-dev shots` names its pages.
The first test that shoots a page is the same in both runs, so the compare is of the
same tests.

The launcher test was run alone: `pytest
packages/launcher/tests/test_browser_home_address.py::test_the_box_on_an_earlier_launch_and_on_a_gone_preset_renders_whole
-m "browser or not browser"`: 1 passed, 58 s. ui: `pytest packages/ui/tests/test_testing.py
-m "browser or not browser" -n 2`: 149 passed, 104 s. Names and ruff on the touched files:
clean.

## Decisions the design left open

- **The widest form of each length** (settled by the lead: as wide as the widest the
  packages print). `FIXED_DIGITS`: `ms` 4, from statusline's `Rendered in ${ms.toFixed(1)}
  ms` (`packages/statusline/web/src/views.ts:163`), which reaches `1234.5 ms`; `s` 2, from
  sessions' `${(ms / 1000).toFixed(1)} s` under a minute
  (`packages/sessions/web/src/views.ts:131`, at most `59.9 s`); `m` 2 and `h` 2 from
  `times.duration` (`packages/ui/web/src/times.ts:318` and `moxi.times.duration`: `59m`,
  `9h 59m`, `23h`, `9d 23h`); `d` 3, since `duration` counts days with no bound
  (`12d`, `365d`). The fraction keeps its count of digits. A value longer than its floor
  keeps every digit, so the fixed form is never narrower than the real one. `3h 05m`
  reads `00h 00m` as the design gives; `2d 4h` reads `000d 00h`. Weight: minor. It
  forecloses nothing: the floors are one table.
- **A time of day's fixed form is one form per clock**: `00:00 AM` for every 12-hour time,
  `PM` included, as the design writes it. Weight: minor.
- **`moxi ui shots --fixed-text` matches no temp folder**: the runner makes none of its
  own, and a served project's paths are its own content. It writes times and lengths
  only. Weight: minor; a `--temp-dir` could be added later.
- **Spelled lengths only before `ago`** (`12 minutes ago`); `for 12 minutes` and other
  spelled lengths stay, since those are more often content (a setting's value). Weight:
  minor.
- **Text fields**: the value of an `input` with no type or of type text, search or url,
  and of a `textarea`, is rewritten too (a path shown in a field); a `time` input is not.
  Weight: minor.
- **Where `ui_render` gets the temp folder**: `tmp_path_factory.getbasetemp()`, which
  under xdist is the worker's folder, so `popen-gwN` is inside the matched path. Weight:
  minor.
- **Moxi's own render tests ask for it through `ui_render`**, not test by test: every
  render test of every package goes through that fixture, and no other project's code
  calls it. Weight: minor; a per-call opt-out could be added if a Moxi page ever shows a
  time as its content.
- **The launcher page's fixed name** comes from renaming the launch's id in the test's
  own launch log after the launch, not from a hook in launcher's code: no shipped code
  changes. Weight: minor.
- No switch is added (both are arguments, off by default), and no deploy step is owed.

## The whole suites and checks before hand-in

All on the cloud sandbox (Linux, Chromium), at c5b2a6ce1, one run at a time, `-n 2`:

- ui plain: `pytest packages/ui -n 2`: 2302 passed, 16 skipped, 203 s (run at S1's tree;
  S2 changed only `testing/__init__.py` and `test_testing.py` of ui, whose run is below).
- ui browser, in two parts by file (`-m browser`, the 31 files that mark browser tests):
  393 passed, 2 skipped, 376 s; 293 passed, 7 skipped, 527 s.
- launcher plain: `pytest packages/launcher -n 2`: 14919 passed, 14 skipped, 1 warning,
  596 s.
- launcher browser, its 38 `test_browser_*.py` files in four parts (`-m browser`): 184
  passed, 592 s; 179 passed, 525 s; 147 passed, 511 s; 88 passed, 222 s. 2,849 s in all,
  past the 1,200 s floor the lines set.
- Five repeats under `-n 2` of the tests that wait on a process or a page: the new
  `test_browser_shots.py::test_with_fixed_text_two_pages_of_other_times_are_shot_the_same`
  with `test_browser_fixed_text.py` (6 tests): 6 passed each time, 12 s; the changed
  launcher test: 1 passed each time, 50 to 51 s.
- `moxi-dev check --static`: exit 0 (names, ruff, refs, pronouns, machine, times, reads,
  starts pass). `moxi-dev check --only lint packages/ui packages/launcher`: sync pass,
  lint pass, exit 0. `moxi-dev check --only names packages/ui packages/launcher`: clean.

No test was red, so none was compared with the base. The ui baseline run at the start
(`test_testing.py`, `test_shots.py`, `test_browser_shots.py`, all marks: 191 passed) ran
while S1's first edits were going in, so it is no clean base; nothing needed one.

## The cloud session

- **The notes copy**: at `/home/user/moxi-notes`, beside the checkout; 754 MB, 36,391
  files (`find -type f`, its `.git` included). Its clone was made before the session
  started, so its time can't be told here. Read: `cloud-prompt-b1.md`,
  `brief-b1-build-1.md`, `note-b1.md`, `base-b1-1.md` (it holds design section 1 to 7
  and the stage table, so `design.md` itself was not opened), `picture-repeat-test.md`,
  `lead-notes.md`, `recheck-v2.md`, `slices-b1.txt`, and the listing of `versions/`.
  Sent to but not there: no earlier build report (`b1-build.md` is this stage's own, not
  yet written; no earlier stage exists), and the module-shaping and commit skills the
  commission names; neither stopped the work.
- **What this session could not do** that a builder on the lead's computer does:
  - the rounds commands (`claim`, `next`, `check`, `merge-target`, `finish`, `switch`):
    no round store; no switch was owed anyway;
  - Windows (mini-2) and macOS (mac-1) runs, Firefox and WebKit runs, a render set and a
    look at a render test's picture: listed as owed below;
  - the commit step's `moxi repo rules` and its Commit-Check trailer: commits carry a
    plain body and `[skip ci]` instead;
  - the module-shaping and commit skills: CONTRIBUTING.md was read in their place. Its
    naming rules were held (`fixed_text`, `temp_dirs`, `FIXED_DIGITS`; the check's MX3
    caught a test name with "folder", renamed), the CHANGELOG entries are new bullets at
    the top of `## Unreleased`, and no version changed.
- **Installed or worked around**: uv set to trust the system certificates, a `checker`
  user, tini, and Playwright's Chromium name (revision 1248) linked to the preinstalled
  1243 build: about 4 minutes in all. `uv` reinstalls the workspace's packages before
  most runs here (about 10 s each). The harness moved several waits to the background;
  each was waited on.
- **Times (UTC)**: first command 06:02:25; first push 06:19 (S1); S2 pushed 06:24; last
  push: the report's own commit, about 08:15. Of that wall time, about 1 h 55 min was
  test, shot and check runs (the two shot runs 36 min, the whole suites 56 min, the
  rest the slice runs, repeats and checks).
- **Tokens** (this session's transcript, each assistant message counted once by its id,
  taken 08:10 UTC): input 267, cache read 24,949,906, cache creation 200,786, output
  65,831, 141 requests.

## Hand-in

state: done
left: byte-equal pictures of usage (134 of 154 equal) and comms (41 of 42): the 17 usage pictures differ in where a chart draws a time, because usage's render tests seed their data from the real clock while the page's clock is fixed at the call; a fix is in usage's tests, outside this stage's two packages, so it is the lead's call
owed: Windows run: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py packages/ui/tests/test_shots.py packages/ui/tests/test_browser_shots.py packages/ui/tests/test_testing.py -m "browser or not browser" -n 2
owed: Windows run: uv run --locked python -m pytest packages/launcher/tests/test_browser_home_address.py -m "browser or not browser" -n 2
owed: macOS run: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py packages/ui/tests/test_shots.py packages/ui/tests/test_browser_shots.py packages/ui/tests/test_testing.py -m "browser or not browser" -n 2
owed: macOS run: uv run --locked python -m pytest packages/launcher/tests/test_browser_home_address.py -m "browser or not browser" -n 2
owed: Firefox run: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py packages/ui/tests/test_testing.py -m browser --ui-browser firefox -n 2
owed: WebKit run: uv run --locked python -m pytest packages/ui/tests/test_browser_fixed_text.py packages/ui/tests/test_testing.py -m browser --ui-browser webkit -n 2
owed: the render step at the tip: moxi rounds render moxi/pictures-beside-checks B1 (no page file changed, so no picture set is owed by the owed rule; the lead's computer runs it if the step asks)
owed: the check: moxi rounds check moxi/pictures-beside-checks B1 --wait

Both slices are built: S1 in 860d2a602 and S2 in c5b2a6ce1, on
`claude/cloud-build-pbc-b1`; nothing is uncommitted. The finish is the builder's in the
commission, but this build hands in and the lead queues the finish. Two runs of one
commit gave 553 of 574 equal pictures over the six pages' packages (services,
statusline, loadout and cache all equal), with the same page names in each; the 21 that
differ are named above with their causes, and no allowance was made in the compare. The
changed test files that run on Windows and macOS are
`packages/ui/tests/test_browser_fixed_text.py`, `packages/ui/tests/test_shots.py`,
`packages/ui/tests/test_browser_shots.py`, `packages/ui/tests/test_testing.py` and
`packages/launcher/tests/test_browser_home_address.py`.
