# Build report: stage B1, the three small fixes of usage

Branch `claude/cloud-build-fxus1-b1`, base `838ea22c7fee366de4c830492b9e5a4dda2cfd8b`.
One slice, the whole stage. Two fixes made, one left out.

| fix | result | commit |
| --- | --- | --- |
| usage-limits-line-stamps-the-age-of-a-window-no-longer-reported | made | `42804199c` |
| usage-first-pass-bench-near-its-limit-on-windows | **left out**: what decides it is on mini-2, and the fix it points to is in another package | none |
| usage-no-word-when-a-claude-window-falls-far-before-its-reset | made (the first step answered, then a word of its own) | `539bea54e` |

## Slice 1: B1

### Fix 1: the limits line's age (made, `42804199c`)

`cli.limits_lines` ended an account's line with the oldest `age_s` among its cells. A
window Claude reports no longer (state `reset`, reason `claude_limits.NO_WINDOW`) keeps the
age of the answer that said so, so it aged the whole line.

Built: the age is now the oldest among the cells whose reason is not `NO_WINDOW`. When
every cell of the line is such a window, the line keeps the oldest age among them, so a
line never loses its age. The other vanished kind (`limits.NOT_REPORTED`) already had an
unknown age and was already out of the stamp.

Of the two fixes the text offers I took the first (leave the window out of the stamp). A
per-cell age where ages differ was not built: it changes every line's shape.

Files: `packages/usage/src/moxi_usage/cli.py` (the named one),
`packages/usage/tests/test_claude_limits.py` (the test), `packages/usage/CHANGELOG.md`
(CONTRIBUTING asks an entry of every change).

Tests added, in `test_claude_limits.py`:
- `test_a_window_claude_reports_no_longer_does_not_age_the_line`: one vanished 5h window
  30m30s old and one 7d reading a minute old; the line ends `as of 1m00s ago`. Against the
  code without the fix it fails with `as of 30m30s ago` (seen here).
- `test_a_line_of_only_windows_claude_reports_no_longer_keeps_its_age`.

Both start a stand-in process, so they ran five times under `-n 2`: 5 of 5 passed.

### Fix 2: the first-pass bench on Windows (left out)

Nothing was changed. The text has two branches and asks for mini-2's timed history to
choose between them; there is no mini-2 here, and neither branch ends in a change this
build may make.

What I found:
- **Nothing the test measures changed between the two commits.** Between `7ec2729be9`
  (last pass) and `415d8ce31c` (red at 1.218) there is no change to
  `packages/usage/src/moxi_usage/index.py`, `store.py`, `marks.py` or
  `packages/usage/tests/test_bench.py`. The core's `store.py` changed in a docstring only.
  `readings.py` gained a table and its two functions, which the pass does not call.
  moxi-dev changed once in that span (`0e17f5cf3`, the reader pick), not the gate or the
  gauge. So the branch "find what moved it" has no candidate in the code.
- **Here the ratio is far under.** One run at this branch, 4 cores, nothing else running:
  rebuild 14.0 s, first pass 15.0 s, ratio **1.07**. An earlier build's report in the notes
  copy has 1.03 on the lead's Linux machine. The same notes have it red on a macOS VM at
  1.27 to 1.38 and 1.72 on main, so the ratio is not far under on every machine; I found no
  quiet-run figure for mini-2 in the copy.
- **The gate did measure it.** moxi-dev's idle gate voids a timed test whose whole window
  read at or over the line. This test's window read under it, while 62 others were voided.
  The gate judges the average other work over the window; this test is a ratio of two
  runs of about 10 s each, so other work that falls in one half moves the ratio while the
  average stays under the line. If mini-2's quiet runs are far under 1.2, that is the
  likely fault, and its fix is in the gate (`packages/moxi-dev/src/moxi_dev/testing.py`),
  a file of another package, which the lead's note has me leave out.
- A fix inside `test_bench.py` alone would be to time each side twice and compare the
  faster of each. It keeps the 1.2 bound, costs the test about twice its time, and is not
  a fix the text names, so I did not make it. It is the lead's call.

Owed to decide it: `moxi-dev timed show --machine mini-2 --package usage --days 30`, read
for this test's ratio on runs with nothing voided.

### Fix 3: a word for a large fall (made, `539bea54e`)

The first step, read before any change: **the early-reset note is by design for a fall to
near zero only.** `readings._note_unscheduled_reset` records a reset when the earlier
reading is at 5% or more (`RESET_FROM_PERCENT`) and the later at 1% or less
(`RESET_TO_PERCENT`), seen before the earlier one's reset time; the module doc, the
schema's comment and the README say the same. A fall from 68% to 19% is no reset by that
rule, so the detection was not broken and I did not widen it. Widening it would make the
notices fire, the page say "reset early" and the notices timer force a sign-in read, for
a window that did not reset.

Built instead, the word of its own:
- `limits.Row` carries `fall` (a `limits.Fall`: both readings' times and percents and the
  reset time passed over), for a Claude row only. Two consecutive readings of the row's
  period make one when the later is `FALL_POINTS` (20) or more under the earlier, above
  `RESET_TO_PERCENT`, and seen before the earlier one's reset time. The newest one wins.
- It is told only once the row itself shows the lower reading (for up to 15 minutes the
  row keeps the higher of two close readings, by the existing pick), and not at all when
  a reading of the 15 minutes after it is back within 20 points of the earlier percent:
  that is one session lagging another's reports, not a fall.
- `limits.fall_words` gives the line, printed under the account's line after any early
  reset: `7d fell to 19% used at today 7:01 PM, 68% used before, ahead of its reset at Thu
  Dec 31 7:21 PM`. The times go through `moxi.times`, as the early reset's do.
- `--json` gives it as `fall` on the row, in the shape of `unscheduled_reset`.
- Nothing is written to the store: the fall is read from the stored readings on each
  call. No schema step, no notice, nothing on the page.

Files: `packages/usage/src/moxi_usage/limits.py` and `readings.py` (the named ones;
`readings.py` has only a sentence in its module doc), `packages/usage/src/moxi_usage/cli.py`
(not named for this fix: the line is printed there, three lines),
`packages/usage/tests/test_unscheduled_resets.py`, `packages/usage/README.md` (one
paragraph, since the README states the reset rule this sits beside),
`packages/usage/CHANGELOG.md`.

Tests added, in `test_unscheduled_resets.py`: the fall told on the line and in the JSON;
not told while the row still shows the higher reading; no fall for 19 points, for a fall
to 1% (recorded as a reset, as before) and for a lagging session whose reports come back;
a fall kept when the window climbs back later; no fall for a Codex window. All 7 fail
against the code without the fix (seen here). None waits on time, a process or a socket.

### Tests and checks

Every run as the test user, one at a time, at most `-n 2`.

| run | result | time |
| --- | --- | --- |
| usage, whole suite (`packages/usage/tests`, default tiers), at `539bea54e`'s tree | 3279 passed, 5 skipped | 74 s |
| the same, once before a rename of two local names (run again because code changed) | 3279 passed, 5 skipped | 86 s |
| `test_bench.py -m slow -k first_pass_after_the_upgrade` | 1 passed, ratio 1.07 | 93 s |
| `test_bench.py -m slow -k limits_with_no_pull` (the row code changed) | 1 passed, 9.3 ms against 100 | 48 s |
| the two new stand-in tests, five times | 2 passed, each time | 16 s in all |
| `moxi-dev check --only names packages/usage`, before each commit | exit 0, both times | 82 s, 80 s |
| `ruff check` on the touched files, before each commit | All checks passed | 2 s |
| `moxi-dev check --static` | exit 0 | about 2 min |
| `moxi-dev check --only lint` | **exit 1**: usage passes; moxi-dev fails | about 2 min |

The lint failure is `packages/moxi-dev/tests/test_kit.py:960: DEP001 '_wmi' imported but
missing from the dependency definitions`. I did not touch that file or that package, so it
is as it is at the base; I did not run lint at the base to see it. `_wmi` is a module of
Python on Windows, so this is likely this place's Linux and not a fault of the tree. Not
mended: it is outside the stage.

Not run: usage's browser tier (no page file changed) and the rest of the slow tier.

Changed test files, for the lead's Windows and macOS runs:
- `packages/usage/tests/test_claude_limits.py`
- `packages/usage/tests/test_unscheduled_resets.py`

Owed on mini-2 and on mac-1, from the repository's root:
`uv run --locked python -m pytest packages/usage/tests/test_claude_limits.py packages/usage/tests/test_unscheduled_resets.py -q -n 2`

### What a next slice must know

There is none: this is the stage's one slice.

## Decisions

1. **Fix 2 left out.** Weight: minor. Forecloses nothing; the fix goes back to wait
   (`moxi rounds fix back moxi usage-first-pass-bench-near-its-limit-on-windows --reason
   ...`, the lead's to run). The findings above say where it likely ends.
2. **A fall gets its own word and is not recorded as a reset.** Weight: medium. It leaves
   the reset rule, the notices and the page as they were. Forecloses nothing: a notice kind
   or a page line for a fall can be added on top of `Row.fall`.
3. **`FALL_POINTS` is 20, a constant, not a setting.** Weight: minor. My reading of
   "large": well over the few points by which sessions lag each other, well under the 49
   that was seen. A setting was not added (the lead's note leaves a new setting out).
4. **The fall is on the row in `--json` as `fall`.** Weight: minor. A new key in the row's
   JSON, which the text does not name; the row's dict is how the line's other facts are
   given, and a fact on the line that the JSON lacks seemed worse. If the lead wants the
   line only, it is one line of `Row.as_dict` and one assertion.
5. **Only Claude windows tell a fall**, as the text says. Codex rows never do.
6. **Fix 1 leaves out `NO_WINDOW` cells only**, and a line of only such cells keeps its
   age. Weight: minor.
7. **Without the skills** (the commit step, module-shaping): commit messages follow the
   log's form, a subject with the package and a plain body, with no trailers and no
   Commit-Check line; `[skip ci]` is each one's last line. The new public names
   (`Fall`, `FALL_POINTS`, `fall_words`, the row's `fall`) follow CONTRIBUTING's naming
   rules; they are in `limits.__all__`, which is not a marked sorted list, beside `Row`.
   They are not added to `moxi_usage.api`: no second package needs them.

Switches: none. No setting was added and nothing needs a step after landing.
Deploy steps for the lead: none.

## The cloud session

**The notes copy.** At `/home/user/moxi-notes`, beside the moxi checkout: 715M, 34,125
files outside `.git`. How long its clone took I can't tell: it was there when the session
started. Read in the round's folder `notes/designs/fixes-usage-1`: `cloud-prompt-b1.md`,
`brief-b1-build-1.md`, `base-b1-1.md`, `small-fixes.md` (the same text as the base brief's
copy), `lead-notes.md`, `round-note.md`, `slices-b1.txt`, and the head of
`queue-fxus1-b1-vb1.md` (the checker's brief, not mine). For fix 2's history, parts of
`notes/designs/listed-fixes-usage/b1-build.md` and `note-b1.md`,
`timed-tests/refresh-2026-11-15.md`, `timed-windows-fixes/live-s8.md`,
`ci-fixes/lead-notes.md` and `fewer-install-questions/b1-build.md`.

Sent to and not there:
- The three messages the fixes cite (`comms:4611686018427466754`, `...466962`,
  `...467927`, named in `small-fixes.md` under `see:`). Not in the copy. I went on without
  them: each fix's text holds the case.
- A frozen design and earlier stages' build reports (named in the repo's lines for
  build). The round has none; it is a fix round with one stage.
- mini-2's timed history (named in fix 2's text). Not a file; not reachable. Fix 2 could
  not go on without it.

**What this session could not do.**
- The rounds commands (claim, next, check, merge-target, finish, switch): none run; no
  switch to record.
- The test machines: no Windows and no macOS run; the command owed is above.
- The commit step: no `moxi repo rules`, so no Commit-Check line.
- Skills: none of the brief's was here; decision 7 says what I did without them.
- The base: `refs/heads/ci/queue-838ea22c7fee-1087` is no longer on the remote. The base
  commit came with the one `git fetch --unshallow origin` the prompt allows.

**Installed or worked around.**
- uv's `native-tls`, the `checker` user, uv and the CA bundle copied, tini from apt: 8 s.
- The first `uv run` built the workspace's packages: about 10 s. A second build of them
  for the checks, which ran with a home in the scratch folder: about 60 s.
- The first names check (before the first commit) ran with `HOME=/home/checker` and no
  MOXI or XDG folders set; every later check ran with HOME, MOXI_HOME, the XDG folders and
  MOXI_ANCHOR_HOME inside `/home/checker/scratch`. `/home/checker` is this sandbox's test
  user and holds no live state.
- The static and lint checks ran detached with a log, as the prompt allows; the whole
  suite's first run too. Nothing of mine is still running.

**Times (UTC, 2026-12-29).** First command 02:11:00. Tests and checks took about 15 of
the session's minutes. The last push is this report's; its time is in the final message.

**Tokens**, taken at 02:32:27Z from this session's transcript, each message id once:
input 102, cache read 6,115,959, cache creation 140,913, output 36,556, in 54 requests.
The report and its push came after.

## Hand-in

state: done
left: usage-first-pass-bench-near-its-limit-on-windows is not made: it needs mini-2's timed history, read with `moxi-dev timed show --machine mini-2 --package usage --days 30`, and its likely fix is in moxi-dev's gate
left: no Windows run was seen fail or pass here; `uv run --locked python -m pytest packages/usage/tests/test_claude_limits.py packages/usage/tests/test_unscheduled_resets.py -q -n 2` on mini-2 proves the two changed test files there
owed: the same command on mac-1; the lead's `moxi rounds fix back` for the fix left out; the cloud check of the tip

The stage's one slice is built in two commits, `42804199c` (fix 1) and `539bea54e`
(fix 3), both pushed to `claude/cloud-build-fxus1-b1`. Nothing is in the tree
uncommitted but this report, which is the last commit. The builder does not finish: the
lead queues the check and the finish.
