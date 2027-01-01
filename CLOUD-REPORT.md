# B1 build: the comms roster's test takes a start whose text is short at any hour

Branch `claude/cloud-build-rsst-b1`, base `cb0340c765781b159cb203a2b050484eb4f98d5f`. One
slice, one commit. Machine for every run below: this cloud sandbox (Linux x86_64, 4 cores,
Chromium 1243 under Playwright's 1248 name, faked clock and font only in probes).

## S1: the roster test's two sessions start today at a fixed time with a short text

Commit `0155ebcb7` (comms tests: the roster test's sessions start at a short time of today).

### What changed

Only `packages/comms/tests/test_browser_page.py`:

- a constant `SHORT_START = (9, 5)`: the hour and minute in the shell's zone every session
  of `warm_today_shim` starts at today; one digit for the hour in the 12-hour clock;
- `warm_today_shim` writes the transcript's first line (the `user` line) at today's
  9:05 in `zone`, whatever the time is now, instead of at the request's stamp. The request
  (`assistant` line) is unchanged: now, or in the last hour of the day far enough back
  that the warm hour ends a second before midnight. Its docstring says what it does now.

The assertion is as it was (one line in every cell, both time styles); no font is set in
the committed test; no source, built page, version or changelog changed.

### What the start and "today" are, read from the code

- The start is sessions' header `started`: the stamp of the first of a Claude
  transcript's head lines that has one (`claude_header` in
  `packages/sessions/src/moxi_sessions/source.py`). So the first (`user`) line sets it.
- The page words it with `startedWords` (`packages/comms/web/src/session-model.ts`):
  `started today <clock>` whenever `times.day(at)` is the page's `today`, with no test of
  past or future; `whenWords` is used only for another day. A start later than now but
  on today's date reads `started today 9:05 AM`.
- The cache clock (`packages/cache/src/moxi_cache/claude.py`) is the newest request line;
  the prompt before it only gives `response_s`, and `response_span` in
  `packages/cache/src/moxi_cache/clock.py` returns None for an input stamped after the
  request. So a start ahead of now (Kolkata's hours 0 to 9:04) leaves the cache warm until
  an hour after the request, as before. The hour-0 and hour-1 proofs below run that case.
- Today is in this year, so the start is never written with its year.

### The red at the base, and the proof

Clock: moved in the probe alone with libfaketime, system-wide for the run only
(`/etc/ld.so.preload` naming `libfaketimeMT.so.1`, `/etc/faketimerc` holding a relative
offset in seconds to HH:20 in Asia/Kolkata; both removed after each run), because the
repo's test fence clears the environment and a `FAKETIME` variable does not reach the
test, the shell or Chromium. The test process and the page both printed the moved time
(e.g. `2027-01-01T23:20:21+05:30` and `2027-01-01T17:50:21.658Z`). Hour 11 and hour 12
were the real clock plus 0 and about 27 minutes.

Font: set in the probe alone, after the page opened, by
`document.documentElement.style.setProperty("--moxi-font-sans", '"DejaVu Sans"', "important")`
(a style tag is refused by the page's CSP, and a fontconfig file did not reach Chromium:
the page still measured in Inter). Without it this sandbox draws in Inter and the
unchanged test is green at hour 11 ("started today 11:40 AM · claude", 207 px in a 242 px
cell; DejaVu Sans measures 225 px and wraps).

The red line of the unchanged test (12-hour, DejaVu Sans, Kolkata 11:43):

    assert [rows.nth(at).evaluate(CELL_LINES) for at in range(3)] == [[1, 1, 1], [1, 1, 1, 1], [1, 1, 1, 1]]
    E  assert [[1, 1, 1], [... [1, 1, 2, 1]] == [[1, 1, 1], [... [1, 1, 1, 1]]
    E  At index 1 diff: [1, 1, 2, 1] != [1, 1, 1, 1]

Each probe run: `-k test_the_roster_is_one_table`, both time styles, in Chromium.

| Kolkata hour | base (unchanged test) | fix |
|---|---|---|
| 0 (00:20) | red: `started today 12:20 AM · claude` takes 2 lines; 1 failed, 1 passed | green, 2 passed (start 9:05 AM, ahead of now) |
| 1 (01:20) | green: `1:20 AM`, 2 passed | green, 2 passed (start ahead of now) |
| 10 (10:20) | red: `10:20 AM` 2 lines; 1 failed, 1 passed | green, 2 passed |
| 11 (11:43, real clock) | red: `11:43 AM` 2 lines; 1 failed, 1 passed | green, 2 passed |
| 12 (12:20 PM) | red: `12:20 PM` 2 lines; 1 failed, 1 passed | green, 2 passed |
| 23 (23:20) | red: `10:59 PM` (the request pushed back) 2 lines; 1 failed, 1 passed | green, 2 passed |

In every failing base run the 12-hour case failed and the 24-hour one passed. With the fix
the Where cell reads `started today 9:05 AM · claude` (216 px in DejaVu Sans) and
`started today 09:05 · claude`, one line each.

### Tests and checks at the tip (committed test, no probe, this sandbox's Inter font)

- `test_browser_page.py` whole, `-m browser -n 2`, Chromium: 64 passed in 317.5 s.
- The changed test, five repeats under `-n 2`: 2 passed each time (15.0, 14.4, 15.2,
  14.5, 14.7 s).
- `ruff check packages/comms/tests/test_browser_page.py`: all checks passed.
- `moxi-dev check --only names packages/comms`: passed.
- comms' whole suite, `pytest packages/comms -n 2` (browser tests deselected): 9019 passed,
  76 skipped in 955.9 s.
- comms' other browser files, `-m browser -n 2`, Chromium, in two parts: home_desk,
  home_mail, launch_facts, project_facts, project_leads: 32 passed in 88.1 s; roster,
  roster_without_cache, send_block, session_where, words: 39 passed in 149.6 s.
- `moxi-dev check --only lint packages/comms`: sync pass, lint pass, exit 0.
- `moxi-dev check --static`: every step passed for the commit (tags, refs, names, ruff,
  release, pronouns, times, reads, starts); its one failure, machine text, was a sandbox
  path in this report while it was uncommitted, since written out of it.

### What the next slice must know

There is no next slice. The cell itself, which should hold a long start on one line, is a
fix of its own (not in this build).

## Decisions

- The fixed start is 9:05 in the shell's zone. Any time with a one-digit 12-hour hour
  would do; 9 keeps clear of the small hours when a zone with daylight saving moves its
  clock (the test's zone, Asia/Kolkata, has none). Weight: small. Forecloses nothing.
- Before 9:05 the start lies ahead of now rather than moving to another short time: the
  page and the cache clock were read to take it (above), and hours 0 and 1 prove it. A
  start of yesterday would be written with its day, and no short time of today has been
  yet in the first hour. Weight: small. Forecloses nothing.
- Without the commit skill: the commit message follows `git log`'s style (subject
  `comms tests: ...`, a plain body), no trailers, last line `[skip ci]`; CONTRIBUTING.md
  read for the names and comment rules. No `moxi repo rules` line (not here).
- No switch, no deploy step.

## The cloud session

- The notes copy: the `moxi-notes` folder beside the checkout; 848M, 40281 files. Its
  clone time is not known (it was there at the first command). Files read, all in
  `notes/designs/comms-roster-test-starts-at-a-short-time/`: `cloud-prompt-b1.md`,
  `brief-b1-build-1.md`, `base-b1-1.md`, `note-b1.md`, `scope.md`, `lead-notes.md`,
  `round-note.md`, `slices-b1.txt`. Not read: `queue-rsst-b1-vb1.md` (the checker's
  brief). Files I was sent to that were not there: none (`design.md` does not exist in
  this round by design; scope.md is the whole scope; earlier stages' build reports: none,
  this is B1).
- Not done here that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch);
  - Windows (mini-2) and macOS (mac-1) runs, and `moxi remote run`;
  - Firefox and WebKit runs, the render set, and a look at a render picture;
  - the commit skill and `moxi repo rules` (its Commit-Check trailer);
  - the module-shaping skill (not needed: no public surface changed).
- Installed or worked around:
  - uv's native TLS, a `checker` user, uv and the CA bundle copied: about 1 min;
  - tini from apt: about 1 min, in the background;
  - Playwright asks for Chromium 1248, the sandbox has 1243: symlinked under
    the test user's Playwright cache folder: about 1 min;
  - the font for the probe (fontconfig did not reach Chromium, a style tag is refused by
    CSP; a CSS variable set by script works): about 5 min;
  - the clock for the probe (libfaketime; `FAKETIME` is cleared by the test fence, so
    `/etc/ld.so.preload` and `/etc/faketimerc` for each probe run): about 5 min.
- Times (UTC): first command 06:05:15; last push 07:07 (this report). Test and check runs: about 45 of the 62 minutes (probes 8 min, test_browser_page.py whole 5 min, repeats 2 min, comms suite 16 min, other browser files 4 min, static and lint 6 min, the rest setup runs).
- Tokens: taken 07:05 UTC from this session's transcript: input 171, cache read 9,726,943, cache
  creation 117,217, output 35,626, requests 91.

## Hand-in

state: done
owed: Firefox, this one test: `uv run --locked python -m pytest packages/comms/tests/test_browser_page.py -m browser -k test_the_roster_is_one_table --ui-browser firefox`
owed: macOS, this one test in Chromium: `uv run --locked python -m pytest packages/comms/tests/test_browser_page.py -m browser -k test_the_roster_is_one_table`
owed: Windows, this one test in Chromium: `uv run --locked python -m pytest packages/comms/tests/test_browser_page.py -m browser -k test_the_roster_is_one_table`
owed: WebKit, this one test: `uv run --locked python -m pytest packages/comms/tests/test_browser_page.py -m browser -k test_the_roster_is_one_table --ui-browser webkit`
owed: the render set of the comms page: `moxi rounds render` at the tip
owed: the scoped check at the tip: `moxi rounds check moxi/comms-roster-test-starts-at-a-short-time B1 --wait`

The one slice is built and pushed in `0155ebcb7`. The lead queues the finish; the builder
does not run it.
