# Cloud report: where a finding goes, and the fix step

Start commit: `ab6f6bb8e6e4678211aa5b102497f21c8184e3a6`. Work is on
`claude/cloud-fd-b5-finding-goes-fix-step`: one build commit, then this report.

## What was built, file by file

All of it is in `packages/rounds`, plus one `keep` row in `packages/moxi-dev/renames.tsv`.

- `report_block.py`: the words `fix`, `design`, `question`, `later`, and `lead` (the
  reread's word, which a report may not write). Build reports get their own finding
  table (`BUILD_FINDING`), and the step finding table gets `goes`. The shared `FINDING`
  table is unchanged: there `goes` is refused as "a key of a finding of a build or step
  report only". `read()` checks `goes` (`_goes_problems`) once the keys are right, and
  `Finding.goes` is set by `_goes_of`: None for a finding that is not open, and `lead`
  for an open one a reread finds untagged. The empty block shows the key, its four
  words and "on an open finding only". `_done_when_problems` is not touched.
- `verdicts.py`: the verdict event keeps `goes` on each open finding that has it.
- `findings.py`: `Finding.goes` (`lead` for an open finding whose event has none, None
  for one that is not open) and `data()["goes"]`. The newest report decides, and a
  lead's mark of a finding as fixed or no-action takes its `goes` away. `LATER` is
  exported.
- `flows.py`: `fix` joins `STEPS` (stage scope, right after `verify-build`) and
  `UNLISTED_STEPS`. Other additions: `FIX`; `is_user_step` (a `fix` entry with `does`
  is the user's own); `has("fix")` is true only where `verify-build` is listed;
  `entry_of("fix")` defaults to `by = "builder"` and the build entry's model; the
  config check refuses a flow that lists `fix` without `verify-build`. The docstring
  says "twelve steps".
- `fix_step.py` (new): reads the newest verdict of a build and splits its open
  findings by `goes`. It also builds the `then` line: the report's path made absolute
  and quoted for the platform (PowerShell single quotes on Windows, `shlex.quote`
  elsewhere).
- `steps.py`: the `fix` row (not-due, ready, waiting, done, skipped) and the
  `verify-build` wait of kind `fix` (`OWES_FIX`). Also the codes `FIX_UNSETTLED`
  (`unsettled`), `FIX_LATER_ONLY` (`later-only`) and `FIX_NOTHING_OPEN`
  (`nothing-open`), and `row_of` sending a user's own `fix` to the user-step rows
  first. `WAIT_KINDS`, `_ordered` and `_has` are not touched; `_UNLISTED` gains one
  entry.
- `next_step.py`: `fix` lines (`then` is the brief command, or `sizing.mark_line` for
  a sliced stage). `group()` reads a user's own `fix` as the user's. `groups()` adds a
  stage's fix group while it is ready or waiting, and the render criteria ask for
  `goes`.
- `step_launch.py`: only `work_of` changes. A built-in `fix` runs as `work` `build` in
  the build's worktree. The role comes from the flow's own entry, else `builder`,
  through the existing `step_workers.role_of`/`entry_of` path.
- `briefing.py`, `cli.py`: `--goes fix` for `--role fix`, the "left for later" and
  "not yours" lines, `FIX_GOES_STOP_LINE`, and the refusals below. Without `--goes`
  every brief is byte for byte what it was.
- `showing.py`: `show` and `show --json` list a build's findings left for later
  (`"later"` in the build row, "left for later:" in text).
- `board.py`: the finding data given to the page leaves `goes` out. Columns, the page
  data shape and the built script are unchanged.
- `notices.py`: `_seen_inputs` gets a `fix` row; a user's own `fix` keeps its own
  reading.
- `repairs.py` (not in the brief's file list, and needed): a reread compares the items
  on record with the block's. A record written before `goes` existed has no `goes`, and
  the block now reads one (`lead`, or the word written), so every reread of an old
  report was refused as "changes an item on record". A missing `goes` on record is now
  read as something the block may add, and a recorded `goes` still may not change. A
  finding on record stays as recorded (the lead's), and new findings come in with their
  word.
- Docs: README (command table, "Flows and steps", "Briefs", "Verifying a build", the
  show listing, the step and render report keys), module docstrings, SKILL.md (3 lines
  on choosing the word, kept under the skill's word cap), CHANGELOG (one bullet, first
  under Unreleased, with the upgrade clause).

## Tests added and what they prove

`tests/test_fix_step.py` (new, 45 tests, 100+ cases with parameters):

- the report block: an open finding of a build, step or render report must say where
  it goes (finding id, line and the four words in the refusal); each word is read;
  another word and `lead` are refused; `later` is refused on blocker and major and
  taken on minor and note; `goes` is refused on fixed and no-action findings and in a
  design report; a reread reads it as `lead`; the empty blocks show it, and a design
  block does not.
- the record: the verdict event keeps it; the newest report decides; an old log reads
  open findings as the lead's; a lead's mark takes it away.
- step states: not-due with no build or no verdict; ready; waiting on the lead for
  unsettled, later-only and nothing-open, each with its own code; done once the tip
  moves, and owed again by a second report at the new tip; done on publishable at any
  tip; done on a finished build; a re-commissioned stage reads only its new build;
  done where verify-build is skipped; `skip:fix:B<n>` leaves verify-build waiting for
  nothing on its account; no fix step without verify-build; git not read; a build
  that can't be read.
- verify-build: waits with kind `fix` while fix is owed, and is ready once the tip
  moves; finish follows a publishable verdict in all three built-in flows; the close
  waits on no fix once the build is finished.
- next, in a project whose notes folder has a space in its name: fix ready with its
  group and brief command (text and JSON); the printed command is run as printed and
  writes the brief. A question finding sends fix and verify-build to the lead. A new
  report at the same head is recorded and decides, and `brief --role check` can still
  be written. A commit moves the tip. A sliced stage prints the sizing mark.
- launch: `queue_work` gives a queued fix while ready, `mark --step fix --queued` and
  `--worker` are taken, and `step_launch` launches it in the worktree; a flow that
  lists `fix` gives its own fixer and tier.
- show lists findings left for later (text and JSON).
- brief: `--goes fix` lists only the fix findings, with the later and "not yours"
  lines; without `--goes` the brief is what it was; the split brief; the refusals.
- a user's own step called `fix` keeps its row, lines and work and passes the config
  check; a flow that lists `fix` without `verify-build` is refused.

Also added: `test_board.py::test_the_fix_step_has_no_column_and_its_worker_record_breaks_nothing`,
`test_repairs.py` (a reread of an untagged report reads the findings as the lead's; a
reread keeps a finding's word as recorded and refuses one that changes it), and
`test_skill.py` (the skill tells a checker how to choose the word).

Pinned tests and fixtures updated for `goes` or the new step: test_board, test_briefing,
test_finish_gates, test_fixes, test_flows, test_queue_batch, test_render_rule,
test_rendering, test_repairs, test_report_block, test_scripted_round, test_show,
test_skill, test_step_reports, test_steps, test_verdict.

Owed on Windows and macOS (run here on Linux only): test_fix_step.py (above all the
quoted-command test, whose Windows quoting is PowerShell's) and every file above.

## Suites run

| run | result | wall time |
|---|---|---|
| rounds, whole suite, start commit (baseline) | 68 failed, 8282 passed, 8 skipped | 583.6 s |
| rounds, whole suite, this work | 68 failed, 8375 passed, 5 skipped | 587.3 s |
| rounds, `-m browser` | 139 passed | 242.6 s |
| `moxi-dev check --static` | exit 0 (all steps pass) | 339.3 s |
| `moxi-dev check --only lint` | exit 1: only deptry's `_wmi` in packages/moxi-dev/tests/test_kit.py | 43 s |
| affected files after the last edits | 381 passed | 16.3 s |

The 68 failures are all in `test_rule.py`, and the same 68 names fail at the start
commit. Skips: 8 at the start commit and 5 here. The skips are environment checks
(platform, symlinks, write permission, the launcher's interface). The baseline ran from
a separate worktree, and I did not find which three differ. The browser tests needed
Playwright's wanted Chromium build, given as a folder of symlinks in
`PLAYWRIGHT_BROWSERS_PATH`.

No timing test was added, so there were no 5x runs.

## Failures and causes

The first full run had 65 new failures. All were pinned step lists, the step count,
fixtures with open build or step findings and no `goes`, and one real defect: the
reread refusal above, now fixed in `repairs.py`. The static check found finding ids
written literally in the new tests and docs (the tag check; the tests now build them),
a `"set"` the rename check reads as an old name (a `keep` row), and a hash after "at"
that the time check reads as a stamp (now "the report that read <head>").

## Scan

`moxi publishing scan --ci --rev HEAD --from ab6f6bb8e6e4678211aa5b102497f21c8184e3a6 .`
on the build commit: exit 0, nothing found. I also read my own diff for home paths,
machine names, user names, tokens and keys, and found none.

## The real thing, in a scratch home

HOME, MOXI_HOME and every XDG folder were in a fresh temp folder. A `fix` round with
one commit on its build. The check report sends B1 back: L1 major goes fix, L2 minor
goes fix, L3 minor goes later. The header lines that name the round are left out, and
the scratch folder is shown as `<scratch>`.

```
$ moxi rounds next demo/fixing
claim: moxi rounds claim demo/fixing B1 --role checker, first
reads: the diff 625dfee..work
write: a report in <scratch>/notes/rounds/fixing with the block from: moxi rounds next --schema build
then:  moxi rounds verdict demo/fixing <your report>
briefs: moxi rounds brief demo/fixing B1 --role check [--report FILE]
briefs: moxi rounds brief demo/fixing B1 --role fix --report FILE [--slices FILE]
owes:  the newest report of B1, at b340d29, is fold-first: a re-check is owed
waits: the report that read b340d29 sent B1 back, and its fix is owed before a re-check: no re-check is asked for at the tip it judged
  fix: moxi rounds next demo/fixing

then:  moxi rounds brief demo/fixing B1 --role fix --report <scratch>/notes/rounds/fixing/check-b1.md --goes fix
waits: nothing
  fix: moxi rounds mark demo/fixing B1 --brief FILE

$ moxi rounds brief demo/fixing B1 --role fix --report <scratch>/notes/rounds/fixing/check-b1.md --goes fix
<scratch>/notes/rounds/fixing/brief-b1-fix-1.md

The brief's Findings part:
## Findings

The open findings the checker sent to a fixer, from <scratch>/notes/rounds/fixing/check-b1.md:

1. L1 (major): the index is read before its lock is taken
2. L2 (minor): a name is unclear

left for later by the checker: L3; do not fix them

$ moxi rounds verdict demo/fixing check-b1-again.md   (the same report, L2 now goes design)
recorded

$ moxi rounds next demo/fixing
(the verify-build group as before, waiting with the same wait of kind fix)

then:  moxi rounds brief demo/fixing B1 --role fix --report <scratch>/notes/rounds/fixing/check-b1-again.md --goes fix
waits: the report that read b340d29 sent B1 back with findings the lead settles before the fix: L2 (design); the fixer's one brief waits until the whole report is settled
  fix: moxi rounds next demo/fixing

$ moxi rounds next demo/fixing --json   (step, stage, state, waits)
verify-build B1 waiting ['the report that read b340d29 sent B1 back, and its fix is owed before a re-check: no re-check is asked for at the tip it judged']
fix B1 waiting ["the report that read b340d29 sent B1 back with findings the lead settles before the fix: L2 (design); the fixer's one brief waits until the whole report is settled"]
```

## Decisions

| decision | weight | forecloses |
|---|---|---|
| A reread compares `goes` only where the record has one: an older record's finding stays the lead's, and new findings bring their word (`repairs.py`, outside the listed files) | major | no |
| The fix step's waits use the codes `unsettled`, `later-only`, `nothing-open`; verify-build's uses kind `fix` | minor | no |
| `later` alone (no `fix` finding) waits on the lead rather than reading done, as the brief's "waiting code `later-only`" asks | minor | no |
| A waiting fix group still prints its brief command under `then`, as every waiting group prints its own; the wait says the brief waits until the report is settled | minor | no |
| The fix wait names a report by the head it read ("the report that read <head>") so the time check doesn't read it as a stamp | minor | no |
| The report path in `then` is made absolute (from `~` or the round folder) and quoted: PowerShell single quotes on Windows, POSIX `shlex.quote` elsewhere | minor | no |
| The new tests build finding ids from `L[n]` so the tag check passes without new `.residue-allow` rows (outside the package) | minor | no |

## Refusals added

| where | words | fix |
|---|---|---|
| verdict, open finding of a build or step report without `goes` | the open finding L<n> says nowhere it goes | add goes = one of fix, design, question, later: fix for a fixer, design for a change to the design, question for the operator, later for after the build |
| `goes` on a fixed or no-action finding | the finding L<n> is <state> and gives `goes`, which only an open finding has | take goes out |
| `later` on an open blocker or major | the open <severity> L<n> goes later: an open <severity> keeps the build from publishable, so one left for later would hold it for ever | give it goes = one of fix, design, question, or lower its severity where it is minor |
| another word, or `lead` | the word check's usual refusal, naming the four words | |
| `goes` in a design report | `goes` is not a key of this `[[finding]]`: `goes` is a key of a finding of a build or step report only | |
| config: a flow listing `fix` and no `verify-build` | has `fix` and no `verify-build`: the fix step fixes what a verification of the build sent back | add a `verify-build` step, or remove `fix` |
| brief: `--goes` for another role | --goes is given for a <role>, and only a fix takes it | leave --goes off |
| brief: `--goes` with another word | --goes is '<word>', and it takes the one word fix: the findings the checker sent to a fixer | give --goes fix, or leave it off |
| brief: report with no open `fix` finding | the report <file> lists no open finding with goes = "fix", and --goes fix writes the findings the checker sent to a fixer | all untagged: leave --goes off: the report's findings say nowhere they go, and the brief then holds every open one; else `moxi rounds next ROUND` |
| brief: `--slices` line naming another open finding | line <n> of <file> names L<n>, which goes <word>, not fix | name only the findings that go fix: <ids> |

The config refusal of `fix` without `verify-build` was not asked for in so many words.
It follows from "a flow without verify-build has no fix step": without it, a listed
`fix` would silently do nothing. Weigh whether it ships.

## Readers of groups, with two groups of one stage

- `board.py` (`_next`, around line 1300) matches a cell to a group with `any(...)` over
  step and stage, so the fix group and the verify-build group of one stage each find
  their own cell. The board has no `fix` column, so the fix group shows on no cell.
  A `step.worker` record of `fix` breaks nothing (tested).
- `notices.py` keys an obligation by round, stage and step, so the two groups are two
  distinct obligations. `_seen_inputs` has a `fix` row.
- `step_launch.queue_work` maps each group by (step, stage), so a queued fix is given
  by its own group (tested).
- `cli.py` (around line 3177, `_start_landers`) reads only the `queue` key of finish
  groups, so it is unaffected.
- Confirmed and not changed: a ready verify-build behind an unsettled check has no
  group today. `groups()` gives a stage only its first unsettled step.

## The readings, as followed

- fix reads `done` on a publishable verdict at any tip; `done` where verify-build is
  skipped; a flow without verify-build has no fix step (`flows.has`).
- fold-first with no open finding waits on the lead with its own code
  (`nothing-open`). Codes and kinds are constants in steps.py; `WAIT_KINDS` and the
  JSON shape of waits are unchanged.
- A new report at the same head is recorded and decides, and `brief --role check` can
  still be written (tested).
- `next` gives a stage a fix group beside its first step's group while fix is ready
  or waiting.
- A flow may list `fix` (by, model, reads), and it stands where listed. A user's own
  step called `fix` (with `does`) keeps its row, lines, column and work, and that flow
  has no built-in fix. `flows.is_user_step` decides this before any table is read by
  name. The built-in flow named `fix` is unchanged.
- With no `fix` entry: by `builder`, at the build entry's model (`flows.entry_of`).
- `skip:fix:B<n>` works, and verify-build then waits for nothing on its account.
- The board gets no column. The page data and the built script are unchanged, and
  `goes` is left out of the finding data the page gets.
- timing.py and numbers.py are unchanged. timing has no row for `fix`, so it gives no
  times. numbers (`step_time_s`) now counts time under `fix B<n>` while the step is
  ready or waiting, as read from the log alone (I read this from the code; no test
  pins it).
- CHANGELOG: one clause says an old fold-first verdict's findings are untagged, so fix
  and the re-check wait on the lead until a commit or a new report.
- The printed report path works from any folder and is quoted for the platform.
- A sliced stage's `then` prints `sizing.mark_line`.
- `--goes` takes only `fix` and only with `--role fix`. With `--slices` it splits the
  smaller list. A report with no open `fix` finding is refused (untagged: leave
  `--goes` off). The "not yours" line appears only when such findings exist. The fix
  brief's stop line is true with `--goes` and unchanged without.
- Render reports' findings carry the word, and `next`'s judge criteria ask for it.

## Deploy steps

None beyond upgrading the rounds package. The data block gains a key and no event type
or config key is added. Checkers need the updated skill, which ships in the package.

## What the lead must know

- After upgrade, a fold-first verdict recorded before this has untagged findings. Its
  fix step and its re-check wait on the lead until a commit or a new report.
- A reread of an old report no longer fails on `goes`, and keeps the old findings the
  lead's.
- The work's branch is the one the brief names. The session's own instructions named a
  branch with a suffix, and I followed the brief.

## Anything that did not fit

- The skipped count differs from the baseline (8 to 5). Not traced.
- `moxi-dev check --only lint` exits 1 on the known `_wmi` finding alone.
- This report quotes the real run's finding ids as printed, so the tag check of
  `moxi-dev check --static` flags this file, and only this file. Drop it before a merge.
