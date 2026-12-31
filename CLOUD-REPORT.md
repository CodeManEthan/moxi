# B1 build: the calendar names its months in a new year too

Branch `claude/cloud-build-ucm-b1`, base 09bc31e8cc884e8cea63074ce409390ee0b78c7f. One slice, one code commit.

## S1: calendar-model.ts takes each column's month from monthName

Commit: 6a2bc2760 (`usage: the calendar names its months on both sides of a new year`).

What changed:

- `packages/usage/web/src/calendar-model.ts`: a column's head is now
  `monthName(one.days[0].slice(0, 7), clock)` and no longer the first word of
  `dateWord(one.days[0], clock)`. `monthName` is now imported from `days.ts`, which is
  how the heat map names its months. Nothing else in the page changes: the hover words
  of a day, the table and the periods' spans still keep the year for a day of another year.
- `packages/usage/web/test/calendar-model.test.mjs`: one new test at the file's end,
  `the months are named, not dated, on both sides of a new year`. No line already in the file
  changed, and the imports are as they were. The test sets the page's clock inside itself
  (`t.mock.timers.enable({ apis: ["Date"], now })`, then reset) and reads 13 weekly columns
  in three cases:
  - today Dec 27, 2026: columns from Oct 3 to Dec 26. The Dec 26 week ends in 2027 and is named by its first day: `Oct … Nov … Dec`.
  - today Jan 3, 2027: columns from Oct 10 to Jan 2: `Oct … Nov … Dec … Jan`.
  - today Jan 23, 2027: columns from Oct 30 to Jan 22, all weeks of the old year but the last few. The first column (Oct 30) gives way to `Nov`: `null, Nov … Dec … Jan`.
  In each case every head is a three-letter name, never a whole date, and no two kept
  names come closer than `HEAD_COLUMNS`.
  **Red at the base:** with the old calendar-model.ts it fails on the Jan 3 case:
  `a whole date: 2026-10-17`. It is green with the fix.
- `packages/usage/CHANGELOG.md`: one bullet at the top of `## Unreleased`.
- `packages/usage/src/moxi_usage/web/page.js` and `build-stamp.txt`: rebuilt with
  `npm ci --ignore-scripts --no-audit --no-fund` and `npm run build` at the repo root. The
  build left every other package's files as they were. `moxi-dev stamp` passes for all packages.

Tests and checks (all on Linux, at the commit's tree):

- `npm test` in packages/usage/web: 487 tests, 486 passed, 1 failed. The failure is
  `a reset between a day's noon and its evening leaves the day in the period it closes`
  (calendar-model.test.mjs, test 2). It expects `Dec 1 to Dec 7` in Asia/Tokyo, where
  2027 has already begun at the real time of the run, so it reads `2026-12-01 to 2026-12-07`.
  **It is red at the base as well** (seen at the base before any change). It depends on the
  real clock, and the other open build that gives that file's tests a clock covers it. Per
  the note, I changed no line of it.
- Chromium, `-m browser -n 2`, packages/usage/tests/test_browser_overview.py and
  test_browser_windows.py whole: **44 passed** in 202 s.
- Probe, not committed: a pytest plugin in the scratch folder moved `time.time`,
  `time.time_ns` and every Playwright context's clock (`context.clock.install`) to
  Jan 2, 2027, 12:00 UTC. With it, `test_the_calendars_month_names_and_the_pace_charts_end_labels_stay_clear`
  ran at both widths:
  - **at the base: 2 failed.** The heads were 54.45 px and 56.25 px wide with 32 px between their starts (x 79/111 at 390 px, 135/167 at 1280 px).
  - **with the fix: 2 passed.**
- `moxi-dev check --static`: exit 0. tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass, in 241.6 s.
- `moxi-dev check --only lint packages/usage`: sync pass, lint pass (deptry: no issues).
- `moxi-dev check --only names packages/usage`: exit 0. No Python was touched, so ruff had nothing new to check.

What the next slice must know: there is no next slice.

## Decisions

- **Commit message shape (light, forecloses nothing):** the commit's subject and its first
  paragraph lack the blank line between them, so `git log --oneline` shows the paragraph as
  the subject. It is pushed and may not be amended here. The lead may reword it at landing
  if the repo's history needs it.
- **No year beside a month's name (none):** the note settles this. While today is in the new
  year, no two columns twelve months apart can be in the calendar at the same time.
- **The Jan 2027 probe uses an offset clock that keeps running (light, forecloses nothing):**
  it is not a frozen clock. `datetime.now` was not moved. The test still saw the new year,
  because the page's clock and `time.time` were moved together.
- **No render test added:** the stage changes usage's page only through its built bundle.
  test_browser_overview.py is left alone by scope.md, and a render test of the Overview with
  data already exists there. I added none.
- No switch and no deploy step.

## The cloud session

- **The notes copy:** at /home/user/moxi-notes, beside the moxi checkout. It is 839M in size
  and holds 39,922 files. Its .git was written at 17:59:40 UTC, 6 s before my first command,
  so I can't tell how long the clone took.
  - **Files I read:** cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, slices-b1.txt, lead-notes.md, round-note.md.
  - **Named but not there:**
    - probe-usage.log (named in scope.md). I could do without it: I re-made the probe.
    - b1-build.md (named in the brief as the report). No earlier report existed; this file stands for it.
    - design.md (the cloud prompt says the round has none).
    - The commit and module-shaping skills (named in the brief). Not here.
- **What this session could not do that a builder on the lead's computer does:**
  - **Rounds commands:** none run (claim, next, check, merge-target, finish, switch).
  - **Test machines:** no Windows (mini-2) or macOS (mac-1) runs, and no Firefox or WebKit runs.
  - **Render set:** no render set, and no look at a render test's picture.
  - **Commit step:** `moxi repo rules` and its Commit-Check trailer were not run. Commits carry no trailers and end with `[skip ci]`.
  - **Skills:** none here. I followed CONTRIBUTING.md instead: the changelog bullet goes at the top of Unreleased, and no version was changed. No public surface was added or moved, so module shaping didn't apply.
  - **Background runs:** the harness moved two runs past 120 s into the background (the browser run and `check --static`). I waited on both before going on.
- **What I installed or worked around:**
  - uv native-tls, the checker user, uv and the CA bundle copied, safe.directory, and tini from apt: about 1 min.
  - `git fetch origin refs/heads/ci/main` didn't bring the base commit; fetching it by SHA did: under 1 min.
  - Playwright wants chromium revision 1248 and 1243 is the one installed: symlinks under /home/checker/.cache/ms-playwright, under 1 min.
  - `uv sync`: about 1 min.
  - `moxi-dev check --only lint usage` refuses a bare name; it takes the path packages/usage. Seconds.
- **Times (UTC):** first command 17:59:46, last push after 18:17. Test and check runs took
  about 9 of the roughly 18 minutes: node tests about 0.5 min, browser tests 3.4 min,
  probes 0.5 min, check --static 4.0 min, lint and names about 0.5 min.
- **Token count, taken at 18:16:36 UTC** from /root/.claude/projects/-home-user/19827be2-b74e-5c52-9276-c5d605d47c00.jsonl:

  | Measure | Count |
  |---|---|
  | input_tokens | 77 |
  | cache_read_input_tokens | 3,111,534 |
  | cache_creation_input_tokens | 66,414 |
  | output_tokens | 16,348 |
  | requests | 41 |

  The report itself was written after the count was taken.

## Hand-in

state: done
left: none
owed:
- Windows: `uv run --locked python -m pytest packages/usage/tests/test_browser_overview.py packages/usage/tests/test_browser_windows.py -m browser -n 2`, and `npm test` in packages/usage/web (mini-2)
- macOS: the same two commands (mac-1)
- Firefox and WebKit: the same browser tests with `--browser firefox` and `--browser webkit`
- the render set at the tip: `moxi rounds render` for this round
- the scoped check at the tip: `moxi rounds check moxi/usage-calendar-names-months-in-a-new-year B1 --wait`

The fix, its model test, the changelog line and the rebuilt page are all in 6a2bc2760.
The new test was red against the base and is green with the fix. The browser run with the
clock at Jan 2, 2027 was red at the base and is green with the fix. One web test that reads
the real clock (Tokyo, test 2 of calendar-model.test.mjs) is red at the base as well and
here. The other open build that gives that file's tests a clock is the one that mends it.
