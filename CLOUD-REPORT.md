# B1 build: web tests that word a date set their own clock

No change under packages/*/web/src. Tests alone; nothing a page or a command shows changes.

## S1: every web test (node) red at Jan 2, 2027, 12:00 UTC sets its own clock

Commit: 0c30d6a98 "web tests: a test that words a date sets its own clock" (pushed 15:48 UTC).

### What was built

Each of the 38 red tests now takes the test context and its first line is
`t.mock.timers.enable({ apis: ["Date"], now: DATE_NOW })` (node:test's own mock, put back when the test ends).
Each file that holds one gets one constant `DATE_NOW`, set in the open above its first such test with a two-line
comment, at a moment of the days the file's own data speaks of (its TODAY, NOW or the route's `today`, at noon UTC
unless the file's NOW is another hour). No test was skipped, loosened or moved to dates counted from today. No
`now` argument was added to any helper. The list was exactly red-in-2027.md's: no new red test turned up in the
ten files that could not run where the list was made.

### Changed tests (file:line at the base), the clock each was red at, and its clock now

- `packages/comms/web/test/today-model.test.mjs:112` "a day added sits under its own label, and Before moves down carrying the next earlier": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-12T12:00:00Z
- `packages/comms/web/test/today-model.test.mjs:97` "Today with Earlier today's count and cursor; no Today with no message today": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-12T12:00:00Z
- `packages/comms/web/test/words.test.mjs:28` "day words: today, yesterday, weekday, date; back to with its weekday": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-12T12:00:00Z
- `packages/connector/web/test/acts.test.mjs:359` "Revoke's confirm names the sign-in, and how a sign-in or a key comes back": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-10T15:00:00Z
- `packages/connector/web/test/words.test.mjs:42` "a sign-in is named by its label, else its app or key and the date it was made": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-10T15:00:00Z
- `packages/repo/web/test/history-model.test.mjs:43` "a full day has separate lower bounds, and names the day the list filled": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-18T12:00:00Z
- `packages/rounds/web/test/model.test.mjs:200` "a closed round's words: when it closed, and how when it wasn't a close": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-21T12:00:00Z
- `packages/rounds/web/test/round-pin-model.test.mjs:133` "the finder offers the open rounds in the board's order, then the closed ones, newest first": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-12-26T10:00:00Z
- `packages/rounds/web/test/round-pin-model.test.mjs:147` "the finder names a closed round with its project when its label matches another option's": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-12-26T10:00:00Z
- `packages/rounds/web/test/round-pin-model.test.mjs:97` "a closed round is greyed and says closed as the Rounds page does, a dropped one how it ended": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-12-26T10:00:00Z
- `packages/usage/web/test/calendar-model.test.mjs:134` "the table lists every day to today, oldest first, with its window and cost": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/calendar-model.test.mjs:33` "a day falls in the period that holds its local noon": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/calendar-model.test.mjs:45` "a reset between a day's noon and its evening leaves the day in the period it closes": red at the real time (from Dec 31, 2026, 15:00 UTC), Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/calendar-model.test.mjs:68` "a column a period, the oldest left, a row a day named by its weekday, empty past today": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/calendar-model.test.mjs:90` "a cost not whole is worded at least, and one with no price says so": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/calendar-model.test.mjs:98` "a month is named over the column where it changes, and the open column is marked": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/chart-model.test.mjs:100` "a bar a month only for all time and a range over 92 days": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/chart-model.test.mjs:233` "the chart at 584 px: a column a day, today's value beside its bar, four labels": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/chart-model.test.mjs:248` "a narrow chart names fewer days, never two within 56 px": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/chart-model.test.mjs:257` "a short range names every day, and a lone bar has its value at its right": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/chart-model.test.mjs:269` "a period that is not whole has a dashed outline, tall enough to see with no bar": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/chart-model.test.mjs:288` "beside the label column the first day's name is centred under its bar as the others are": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/chart-model.test.mjs:33` "by cost: the dearest day in words, and how many days had no sessions": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/cost-model.test.mjs:106` "a range's days, its words, and by month only past 92 days": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/days.test.mjs:65` "a day against today, and a date alone": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/filter-model.test.mjs:132` "the two days open on the range in force and make a range only in order": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/prices-model.test.mjs:108` "where a rate came from": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-20T12:00:00Z
- `packages/usage/web/test/prices-model.test.mjs:47` "the Models heading and the unpriced line's total name the range": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-20T12:00:00Z
- `packages/usage/web/test/prices-model.test.mjs:66` "a span of days": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-20T12:00:00Z
- `packages/usage/web/test/prices-model.test.mjs:72` "the unpriced line names the model, its tokens, its days and the range's total": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-20T12:00:00Z
- `packages/usage/web/test/projects-model.test.mjs:32` "This window with no window open is the last 30 days": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-20T12:00:00Z
- `packages/usage/web/test/sessions-tab-model.test.mjs:67` "ranges, filters and orders in the sentence's words": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/terms-model.test.mjs:145` "the table's date is the link, with its year when another, and Open with none": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/terms-model.test.mjs:159` "opened prices has the table once read, the unpriced models and the drawn paragraph": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-08T12:00:00Z
- `packages/usage/web/test/windows-model.test.mjs:173` "the open period's inspector: its percent, like-with-like comparisons, models and dearest sessions": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/windows-model.test.mjs:198` "a closed period's inspector compares whole weeks and lists its sessions from the sessions read": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/windows-model.test.mjs:69` "a bar is labelled by its first day and where it ends": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z
- `packages/usage/web/test/windows-model.test.mjs:98` "the bars run oldest left, stacked by harness, the window's own first": red at Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC; clock now 2026-11-16T12:00:00Z

### Runs (red-in-2027.sh from the repository's root, Node v22.24.0, after npm ci --ignore-scripts at the root)

pass/fail per package at the real time, Dec 31, 2026, 12:00 UTC, Jan 1, 2027, 00:30 UTC and Jan 2, 2027, 12:00 UTC.
Before = base 09bc31e8c; after = 0c30d6a98 (run twice after: once before the commit, once as the last proof).

| package | before: now | before: Dec 31 12:00 | before: Jan 1 00:30 | before: Jan 2 12:00 | after: all four |
|---|---|---|---|---|---|
| cache | 106/0 | 106/0 | 106/0 | 106/0 | 106/0 |
| comms | 255/0 | 255/0 | 252/3 | 252/3 | 255/0 |
| connector | 101/0 | 101/0 | 99/2 | 99/2 | 101/0 |
| launcher | 730/0 | 730/0 | 730/0 | 730/0 | 730/0 |
| loadout | 212/0 | 212/0 | 212/0 | 212/0 | 212/0 |
| projects | 246/0 | 246/0 | 246/0 | 246/0 | 246/0 |
| repo | 125/0 | 125/0 | 124/1 | 124/1 | 125/0 |
| rounds | 253/0 | 253/0 | 249/4 | 249/4 | 253/0 |
| services | 144/0 | 144/0 | 144/0 | 144/0 | 144/0 |
| sessions | 425/0 | 425/0 | 425/0 | 425/0 | 425/0 |
| statusline | 43/0 | 43/0 | 43/0 | 43/0 | 43/0 |
| turns | 116/0 | 116/0 | 116/0 | 116/0 | 116/0 |
| ui | 641/0 | 641/0 | 641/0 | 641/0 | 641/0 |
| usage | 485/1 | 486/0 | 458/28 | 458/28 | 486/0 |

"now" was 15:38 to 15:49 UTC on Dec 31, 2026: 2027 in Tokyo, so usage's one red at the real time is the
calendar-model test red since 15:00 UTC. Totals at base, Jan 2 12:00: 38 red; after: 0 red at every clock (56 of 56 runs).

The first run, before npm ci, had launcher 1, ui 4 and usage 5 more red at every clock: the ten files of the
note that need a web folder's packages (launcher prompt; ui colours, passkey, theme, worker; usage bundle,
compare-model, past-look, session-tab-model, subagents). With the packages installed all ten pass at every clock, so
none of them was red for any other reason, and none words a 2026 date against the clock.

That a clock set in the test wins over the preload is shown by the runs themselves: under the preload at 2027 the 38
tests are red at the base and green after.

### Checks

- `moxi-dev check --static` (with a local main set to the base, removed after): exit 0; tags, refs, names, ruff,
  release, pronouns, machine, times, reads, starts pass; it picked no package (test .mjs alone), so web, lint and
  suites were not run by it. 203 s.
- `moxi-dev check --only lint packages/usage packages/rounds packages/comms packages/connector packages/repo`:
  sync pass, lint pass, exit 0 (17 s).
- `moxi-dev check --only names`: exit 0.
- No Python suite and no browser suite, as the lead's note says. No changelog line: no check asked for one.

### What a next slice must know

None follows in B1. B2 (Python and browser tests) is separate; nothing here touches it.

## Decisions

- Per-test clock rather than one file-level clock: a file-level `mock.timers` would freeze Date for every test in
  the file, timed ones too; only the tests that word a date get it. Weight: small. Forecloses nothing.
- The moment chosen per file is the file's own "today" at noon UTC (connector at its NOW, 15:00 UTC; rounds'
  round-pin at its route's read_at, 10:00 UTC), so a zone the test reads in (Tokyo, Auckland) stays in 2026.
  Weight: small. Forecloses nothing.
- The constant is named DATE_NOW, because comms' today-model.test.mjs already has a CLOCK. Weight: none.

## The cloud session

- The notes copy: /home/user/moxi-notes, 837M, 39770 files (git ls-files, the same by find); its clone was made
  before this session's first command, so its time can't be told. Files read: the round folder's cloud-prompt-b1.md,
  brief-b1-build-1.md, base-b1-1.md, note-b1.md, red-in-2027.md, red-in-2027.sh, lead-notes.md, round-note.md,
  slices-b1.txt. Not read: scope.md (its text is quoted whole in base-b1-1.md), queue-twd-b1-vb1.md (a checker's
  brief). Files I was sent to that were not there: none (design.md is absent by design; scope.md stands for it).
- Not done here that a builder on the lead's computer does: the moxi rounds commands (claim, next, check,
  merge-target, finish, switch); runs on mini-2 and mac-1; the commit skill's step with moxi repo rules and its
  Commit-Check trailer (committed with [skip ci] and no trailers instead); the module-shaping and commit skills
  (CONTRIBUTING.md stands for them; nothing here adds public surface or names anything new outside a test).
- Installed or worked around: npm ci --ignore-scripts at the root for the web folders' packages (about 30 s);
  /etc/uv/uv.toml native-tls = true (seconds; uv calls it deprecated, it works); a local main ref at the base for
  --static, deleted after (seconds). The checker user, tini and Playwright were not set up: no pytest and no browser
  run was called for. moxi-dev ran as root with HOME, MOXI_HOME, XDG and MOXI_ANCHOR_HOME under /home/checker/scratch.
- Times (UTC): first command 15:37:27; code push 15:48:03; last push: the push of this report, just after 15:50.
  Test and check runs: about 7 of the 13 minutes (four script runs of about 50 s, the 203 s static check, lint 17 s,
  names, the per-file mapping).
- Tokens, taken at 15:49:55 UTC from /root/.claude/projects/-home-user/<session>.jsonl, once per message id:
  input 59, cache read 2,170,825, cache creation 65,243, output 11,600, requests 31.
- The probe files (year-shim.mjs, year-out.txt, logs) are in /home/checker/scratch and are lost with the container;
  the counts above are what they held.

## Hand-in

state: done
left: none
owed: the Windows web tests at the four clocks on mini-2: from the repository's root in Git Bash, npm ci --ignore-scripts, then bash notes/designs/tests-word-dates-by-their-own-clock/red-in-2027.sh (the script in the round's folder)
owed: the macOS web tests at the four clocks on mac-1: npm ci --ignore-scripts && bash <round folder>/red-in-2027.sh from the repository's root
owed: moxi rounds check moxi/tests-word-dates-by-their-own-clock B1 --wait at the tip, by the lead or the queue

S1 is built in 0c30d6a98 and pushed on claude/cloud-build-twd-b1. The tests set Date with node:test's own
mock alone, so they don't depend on the platform; the Windows and macOS runs are still owed because they can't be
made here. The brief says the builder finishes: this hands in, and the lead queues the finish. No deploy step,
no switch.
