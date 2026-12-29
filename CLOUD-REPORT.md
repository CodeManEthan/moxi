# B2 build report: where handoff before expiry shows

Branch `claude/cloud-build-hbe-b2`, base `32d8c2bb95744d04033242104f490c3d1a2b5b97`.
Slice 1 is built and pushed. Slice 2 is not started: the lead note's stop applies (below).

## Why this stops after slice 1

The lead note says: "If the whole needs more than about 15 files or a second package,
stop after a slice and say so." Slice 1 alone is 21 files in git, all in the launcher:
11 written by hand and 10 built web files. The page's line lives in `web/src/views.ts`,
which nearly every bundle of the launcher's page carries, so the repo's build step
rewrote 9 `.js` files and `build-stamp.txt` (a few renamed short names in each; nothing
was edited by hand, and `npm run check` says the built files match a fresh build).
Slice 2 would add about 4 more (`doctor.py`, `tests/test_doctor.py`, `README.md`,
`CHANGELOG.md`). No second package is needed for either slice. So I stopped after
slice 1's commit, as the note says, and built nothing of slice 2.

## Slice 1: show and the state line

**Commit** `5c8e692e7222103a3f764ca90f9455a5d43023bc`.

**What it built**

- `state.py`: `SessionState.handoff_before_expiry`, a `HandoffPromptState` with `on` and
  `prompted_at`. `on` is true exactly where the launch's recorded row is `on`; a launch
  that left the row out holds `off` (B1's resolver), so it reads off with no test of its
  own here. `SessionState.lines()` adds one line after the keep-warm line and before the
  operator tells: `handoff before expiry on; prompted at <time>`, the time through
  `moxi.times.moment`; `handoff before expiry on` alone while there is no time; no line
  when off. `show --json` carries the part through `as_json`. The module text says so.
- `handoff_prompt.py`: `prompted_at(conn, sid)`, the one new reader. It asks
  `standing_mark` (B1's function, unchanged) for the mark and gives the time of that
  run's `prompt` event; None with no standing mark or no session id. Nothing that
  decides was touched: `ask`, `standing_mark`, `on_prompt`, the text and the resolver are
  as they were.
- `page.py`, `pagehandlers.py`: `SESSION_STATE` gains the part (`on`, `prompted_at`,
  the whole part null for a launch whose state could not be read), and the unreadable
  entry sends null for it. `/api/state` and the `sessions` topic both send it, since both
  are built from `state.of_launch`.
- `web/src/feed.ts`, `web/src/views.ts`: the type, and `stateLines` adds the same line
  from the same part, the time through the page's `times`. The sessions block shows it
  as a line; the state chip carries it in its title. `summary` (the chip's few words) is
  unchanged. A state with no such part (an older page server) draws no line.
- The built files under `src/moxi_launcher/web/`, by `npm run build` at the root.
- `show` still never calls the prompt a keep-warm nudge: `state._keep_warm` was already
  taught by B1 to leave the run out; a test now holds it through `show`'s own lines.

**Tests added or changed**

- `tests/test_state.py`, seven new tests (13 cases): on with no prompt yet (state, line,
  JSON); on and prompted (the prompt event's time and not the run's end, the line, the
  JSON, the keep-warm line with no last run and no nudge, not red); the line stands
  before the operator tells; off, not set, and left out (`sources` says `left-out`),
  each also with a prompt's run in the log: four lines and no word of it; a lifted mark
  leaves `handoff before expiry on`; a prompt whose result is unknown keeps its time and
  the launch is red by its own run; a handoff run that sent no prompt shows no time.
  Times are handed in; nothing waits.
- `tests/test_page_state.py`: one new test (`/api/state` for one session and for every
  live launch carries the part, before and after a prompt), and the unreadable test now
  holds the part null there and present on the readable entry.
- `web/test/views.test.mjs`: one new test (the line with and without the time, in a
  second zone and a 12-hour clock, no line for off, null and a missing part, the chip's
  title); the fixtures of it and of `web/test/feed.test.mjs` carry the part.
- `tests/test_browser_components.py`: a render test (marked `render`), the sessions
  block on the launcher's Components page with a prompted session (long name, long
  folder), one with the setting on and no prompt, and one with it off. No render test
  showed that block with data before. It adds no second package.

**Runs** (Linux, Python 3.12, `-n 2`, one at a time; all from the repository's root)

- The launcher's whole suite, plain (browser tests deselected), once:
  `uv run --locked python -m pytest -q -n 2 -p no:cacheprovider packages/launcher/tests`:
  **14837 passed, 10 skipped** in 595 s, the known return-value warning in
  `test_relaunch.py::test_env`.
- The launcher's whole browser suite in Chromium, `-m browser`, in five parts by file
  (the 37 `test_browser_*.py` files, eight a part in name order): 142, 127, 116, 124 and
  48 passed, **557 passed**, none failed or skipped, 566 + 379 + 485 + 407 + 158 s. The
  new render test is in part 1; its picture is not written here (no `--ui-shots`).
- The Node tests, `npm test --workspace packages/launcher/web`: **718 passed**.
- The two new tests that wait on a socket (the render test and the `/api/state` test),
  five times under `-n 2`: 2 passed each time, about 9.5 s a run.
- Before the suite, the three touched unit files with `test_handoff_prompt.py`: 184
  passed and 1 failed, a test of mine that inserted a Claude launch with no session id,
  which the store refuses; I took the test out (such a launch can't exist) and the
  files then passed.
- Not run at the base separately: nothing is red, so there was nothing to compare.

**Checks**

- `uv run --locked moxi-dev check --only names packages/launcher`: exit 0.
- `ruff check` on the seven touched Python files: passed.
- `uv run --locked moxi-dev stamp`: pass for every page. `npm run check`: 13 packages,
  types and built files match.
- `uv run --locked moxi-dev check --static`: `tags pass | refs pass | names pass | ruff
  pass | release pass | pronouns pass | machine pass | times pass | reads pass | starts
  pass | exit 0`, 184 s.
- `uv run --locked moxi-dev check --only lint packages/launcher`: `sync pass | lint pass |
  exit 0`.
- `uv run --locked moxi-dev check --only lint` with no package (the brief's words) reads
  `lint fail (moxi-dev)`, exit 1: deptry, `packages/moxi-dev/tests/test_kit.py:960:12:
  DEP001 '_wmi' imported but missing from the dependency definitions`. That file is not
  touched by this build and is as at the base; every other package passes, the launcher
  included. Not mended: it is another package.

**What the next slice must know**

- Doctor's place: `doctor._clock_settings(row)` builds the words of a launch's settings
  (`keep-warm`, `clear at expiry`); the new setting joins there with
  `row.values.get(handoff_prompt.ROW) == "on"` and
  `catalog.launcher()[handoff_prompt.ROW].offered(harness=row.harness)`, as
  `recycle_on_expiry` does. The row's texts name the two settings in several places
  (the details in `session_clock_row`, and `_uncovered_words`), and the module text at
  the top lists them ("either setting" four times). `tests/test_doctor.py` pins the
  words from line 738 on (`"no live launch has keep-warm on or a clear or compact at
  expiry set"` and others): each changed sentence has a test that quotes it.
- The README has no paragraph on the setting yet, only B1's sentence under "Asking by
  hand". The places: "Keep-warm" and "A session cache's watcher doesn't cover" (about
  line 2960 to 3055), and "State" (about line 3099), which should name the new line.
- The CHANGELOG's Unreleased section holds B1's line on the setting; slice 1 added no
  line (the brief gives the CHANGELOG to slice 2), so slice 2's line covers `show` and
  the page too.
- State's part is `SessionState.handoff_before_expiry`; doctor needs none of it.

## Decisions the design left open

1. **What the line says before any prompt: the setting alone, `handoff before expiry
   on`.** The design gives one sentence with the time. Weight: small, words only.
   Forecloses nothing.
2. **After the mark is lifted the time goes, and the line reads `handoff before expiry
   on` again.** The time shown is the standing mark's, read through `standing_mark`: so
   "prompted at" on the line means "no further prompt goes until new work comes", and a
   line without it means the session has a prompt to come at its next idle stretch. The
   other reading, keeping the last prompt's time for good as the keep-warm line keeps its
   last run, would need a second read of the launch log beside B1's, which the note
   forbids. Weight: small. Forecloses nothing: a `last` could be added to the part later.
3. **The time is the `prompt` event's**, written as the prompt went, not the run's start
   (a moment before) or its end (when the turn was seen to start). A send whose result is
   unknown keeps the mark in B1, so its time shows too. Weight: small.
4. **A line of its own, after keep-warm and before the operator tells**, not a clause of
   the recycle or keep-warm line: the design writes it as a sentence of its own, and a
   launch may have the setting on with both others off. Existing line numbers that tests
   and readers count on (0 to 3) are unchanged. Weight: small.
5. **`on` is the launch's recorded row and nothing more.** Keep-warm also reads off
   where turns or cache are gone from the install since the launch (`keepwarm.can_act`);
   I added no such test here, since the brief defines on as "the launch took the row".
   On an install that lost cache after the launch, show would still say on while nothing
   can prompt. Weight: small; doctor's row is the place that tests what can act.
6. **The page's part is null for an unreadable launch and the line is skipped for a
   missing part**, as the three other parts are. Weight: small.
7. **The state part is named `handoff_before_expiry`** (the row's name) in JSON and on
   the page, its class `HandoffPromptState`. Without the module-shaping skill I kept the
   new public surface to that class, the field and `handoff_prompt.prompted_at`.
8. **The render test** shows the launcher's Components page (ui's Modules page with the
   launcher's blocks), not Home: Home has its own plan, and the sessions block is where
   the lines are drawn as text.
9. **Stopping after slice 1** on the lead note's file count, with the built files
   counted as git counts them. If the lead counts only hand-written files (11 for slice
   1, about 15 with slice 2), slice 2 fits and is simply left to build.

No restriction and no lost capability was added. No switch was added: the setting's
switch is B1's.

Without the commit skill: no `moxi repo rules`, no Commit-Check line; a plain message
ending `[skip ci]`. CONTRIBUTING.md was read for the naming and time rules (the line's
time goes through `times.moment` in Python and `times` on the page; the new shared-list
entries are in sorted order).

## A thing seen in B1's code, not changed

- `handoff_prompt.standing_mark(conn, sid)` is keyed by session id. After a clear the
  launch's newest session id is a new one, so the state shows no time for the cleared
  session, which is right (it was not prompted). Nothing to mend; said so a reader of
  the line knows why a cleared session's line loses its time.

## Deploy steps for the lead

None. No config, preset or database change.

## Owed on Windows and macOS

Not run here. The changed test files, from the repository's root:

    uv run --locked python -m pytest -q -n 2 packages/launcher/tests/test_state.py packages/launcher/tests/test_page_state.py

and the changed browser file:

    uv run --locked python -m pytest -q -n 2 -m browser packages/launcher/tests/test_browser_components.py

The new tests use no path and no clock of the machine; `test_state.py` compares the
line with `times.moment` of the same stamp, so the zone of the machine doesn't matter.

## The cloud session

**The notes copy.** `/home/user/moxi-notes`, beside the moxi checkout. 732M on disk
(`du -sh`; its `.git` is 148M), 35,150 files outside `.git` (35,183 with it); its own
`moxi-notes-export.json` says 35,149 files, 2,756 left out, made 2026-12-29T13:12:25Z.
The clone's time can't be told exactly: its files were written by 13:12:57Z, about 30 s
after the export was made and 2 s before my first command. Files read, all in
`notes/designs/handoff-before-expiry/`: `cloud-prompt-b2.md`, `brief-b2-build-1.md`,
`base-b2-1.md` (which holds `design-cut-b2.md` whole; of the cut itself only the head, to
see it is the same), `slices-b2.txt`, `b1-build.md` and `lead-notes.md`, whole; of
`design.md` section 7 and the start of section 8. Not read, though the note names it:
`facts.md` (the places were found by their words in the code). Sent to and not there:
`b2-build.md` (no earlier slice, none due); the module-shaping and commit skills. I
could go on without each.

**What this session could not do that a builder on the lead's computer does**

- The rounds commands (claim, next, check, merge-target, finish, switch): none run. No
  switch was added, so none is owed to a record.
- The test machines: no Windows or macOS run; owed above with the commands.
- The commit step: no `moxi repo rules` and no Commit-Check line.
- Skills: module-shaping and commit were not here; CONTRIBUTING.md was read instead.
- Firefox, WebKit, a render set and a look at the render test's picture: not made.
- The report is this file, not `b2-build.md` in the round folder; nothing was written
  to moxi-notes or loadout.

**Installed or worked around**

- uv on the system certificates, the user `checker`, uv and the CA bundle copied, the
  checkout given to `checker`, `tini` by apt: 5 s together. `uv sync --locked`: 3 s.
- Chromium: Playwright asks for revision 1248 and this place holds 1243; symlinks
  `chromium-1248`, `chromium_headless_shell-1248` and `ffmpeg-1013` under
  `/home/checker/.cache/ms-playwright` to the installed ones. Under a minute; every
  browser test ran on it.
- `npm ci` at the root: 1 s (the packages were cached).
- `chown -R` of the checkout before a run makes `uv run` build the workspace packages
  again (about 10 s each time); I gave the checkout back only when I had edited as root.
- The long runs went detached with logs under `/home/checker/logs`, one after the other
  in one script; nothing of mine still runs.

**Times (UTC, 2026-12-29).** First command 13:12:59. Slice 1's push 14:10:51; the
report's push follows this file. Of about 60 minutes of wall time, about 50 were test
and check runs: the unit suite 596 s, the browser parts 1,995 s, the static check 184 s,
the lint runs about 150 s, the smaller runs and the five repeats about 120 s.

**Tokens.** From the one transcript under `/root/.claude/projects`, each assistant
message counted once, taken at 2026-12-29T14:11:57Z, before this report was written:
60 requests; input_tokens 115; cache_read_input_tokens 9,141,548;
cache_creation_input_tokens 181,561; output_tokens 34,949.

## Hand-in

state: left
left: slice 2: doctor's `session.clock` row counting a live launch with the setting on whose session cache's watcher doesn't cover, with its tests; the launcher's README; the launcher's CHANGELOG
owed: the picture set of the new render test and its judge, the font run, and Firefox: `uv run --locked python -m pytest -q -n 2 -m browser --browser firefox packages/launcher/tests/test_browser_components.py` and the render set `uv run --locked python -m pytest -q -m render --ui-shots DIR packages/launcher/tests/test_browser_components.py`
owed: WebKit, if the lane runs it: `uv run --locked python -m pytest -q -n 2 -m browser --browser webkit packages/launcher/tests/test_browser_components.py`
owed: Windows and macOS: `uv run --locked python -m pytest -q -n 2 packages/launcher/tests/test_state.py packages/launcher/tests/test_page_state.py`
owed: the Commit-Check line of the commit (`moxi repo rules`), the cloud check and the queued finish
owed: the lead's word on the file count before slice 2 is built

Slice 1 is built in `5c8e692e7222103a3f764ca90f9455a5d43023bc` on
`claude/cloud-build-hbe-b2`, pushed: `moxi launcher show` and the page's state line say
`handoff before expiry on; prompted at <time>` from one state. Slice 2 is left, in
`packages/launcher`: `doctor.py` (`_clock_settings`, `session_clock_row`,
`_uncovered_words` and the module text), `tests/test_doctor.py`, `README.md` and
`CHANGELOG.md`. Nothing of it is in the tree, committed or not. The stop is the lead
note's file count (21 files in git for slice 1 with the built web files, about 25 for
the whole), not a fault and not the context mark; no question for the operator came up.
The stage's done-when is met for show and the state line and not for doctor's row. The
exact flags of the Firefox, WebKit and render-set commands above are as I read ui's
README and were not run here; the lane's own commands count over them.
