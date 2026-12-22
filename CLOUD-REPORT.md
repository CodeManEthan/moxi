# Cloud report: done-when lines (rounds)

Start commit: `088fc7e45fea773276b686eaeb8b1e67dbaf3bc9`; build commit
`ab6f6bb8e6e4678211aa5b102497f21c8184e3a6`; branch
`claude/cloud-fd-b6-done-when-field`. One build commit, then this report.

Built: all seven parts (5, 1, 2, 3, 4, 6, 7). Nothing of the brief is left unbuilt.
No new interface number; `module.py`, `api.py` and `step_launch.py` are untouched. No
new config key. The one change outside `packages/rounds` is three `keep` rows in
`packages/moxi-dev/renames.tsv` (below).

## What was built, file by file

`packages/rounds/src/moxi_rounds/`

- `done_when.py` (new): the whole feature's logic. `is_tests` (the tests form: case,
  punctuation and the words the/all/are/green left out, then `tests`, `tests pass` or
  `tests passed`); `owner` (`run` for a `done_run`, `check` for the tests form with no
  touches/systems, else `checker`); the fold checks `tests_problems`, `missing`,
  `keeps_its_line` and `gained`; the report checks `report_unmet` / `retro_unmet`;
  `fields` (what a verdict's event keeps, and a wait as the next free `W<k>`, reusing
  the id of an earlier answer with the same `until`); `gate` (gate 12); the round line
  (`round_line`, `round_waits`, `round_shown`, `shown_line`); `has_step`, `entry`,
  `runs_anywhere` for the `done-when` command step.
- `design_block.py`: stage keys `done_when`, `touches` (fleet|harness|outside),
  `done_run` (non-empty argv), top key `done_when`; a child-round stage refuses all
  three; `empty()` shows them.
- `freezing.py`: the three fields go into `design.frozen`'s declared stage entries,
  the round line into `declared`; `done_when.CHECKS` join the fold's checks; a stage
  recorded without a line that gains one is recorded in `added["done_when"]`.
- `state.py`: `Stage.done_when/touches/done_run` from `stage.declared` and from
  `design.frozen` (both paths); `added["done_when"]` gives a recorded stage the line
  it lacked; `Verdict.done_when`. Old logs read with none.
- `events.py`: `stage.declared` gains `done_when`, `touches`, `done_run`;
  `verdict.recorded` gains `done_when`.
- `report_block.py`: the `[done_when]` table (answer yes|no|wait, ran, saw, until)
  on build and retro reports; refuses a wait without until, until without a wait, and
  `no` on a publishable report; a reread without it is fine.
- `verdicts.py`: build and retro reports checked against the record (required where
  asked, refused as not asked otherwise); answer and wait item recorded.
- `checking.py`: `check()` now runs the stage's `done-when` step right after a
  passing check at the tip (`done_when_after`; the old body is `_check_run`);
  `stage_entry` gives the step's argv from the stage record, placeholders filled as
  any command step's; `command_steps` lists `done-when` where a stage names one.
- `steps.py`: the `done-when` step sits after `check` (or `build`), only for stages
  with `done_run`; settled like any command step.
- `finish_gates.py`: gate 12 `done-when` (`DONE_WHEN`, in `GATES` and `__all__`);
  gate 2 also refuses `decision B<n>.M<k> was rejected and its fix is owed` with the
  fix `fix it, then moxi rounds mark ROUND B<n>.M<k> --done --record SHA`; docstring
  says twelve gates.
- `finishing.py`: gate 12 in `AFTER` (read again after the actions).
- `closing.py`: the close waits on the round line's answer (`_answered`).
- `commission_block.py`: a `done when: ...` line, with the `done_run` argv.
- `cli.py`: `check` prints the `done-when` run (or why it was left for
  `--step done-when`); `fold` prints `added: B1 now has the done-when line ...`.
- `showing.py`: `show` prints `done when: LINE` (with `answered:` or `waits until:`)
  and its data gains `done_when`. **`round_data`/`show --json` grows by one key,
  `done_when`** (null or `{line, answer, until}`).
- `waits.py`: docstring for the decision fix and the wait item.

Docs: `README.md` (Stages: keys and owners; Verifying a build: twelve gates, gate 2,
gate 12, `[done_when]`, wait items; Closing: the round line), `CHANGELOG.md` one bullet
first under `## Unreleased`.

Tests: `tests/design_kit.py` (new) adds a round line to a fixture design that plans two
or more builds; `tests/test_done_when.py` (new, 50 tests, 69 cases with parameters);
fixture updates (each stage gets `done_when = "tests"`, stages with `systems` a real
line) in the 30 other test files listed under "Notes for the lead".

## Tests added and what each proves (`tests/test_done_when.py`)

- `test_the_tests_form_is_read_whatever_its_case_punctuation_and_filler`,
  `test_a_line_that_says_more_than_the_tests_pass_is_no_tests_form`: the tests-form
  reading.
- `test_a_stage_that_reaches_outside_is_refused_the_tests_form` (touches and systems ×
  three wordings): refusal names done_when, the key (touches or systems) and done_run.
- `test_a_stage_that_names_neither_touches_nor_systems_may_say_tests`: plain form
  folds, owner is the check.
- `test_a_new_build_stage_with_no_line_is_refused_naming_the_key`.
- `test_a_stage_recorded_before_is_not_asked_for_a_line`,
  `test_a_stage_of_an_earlier_version_is_not_asked_for_one_again`: exemptions.
- `test_a_child_round_takes_none_of_the_three_keys` (×3).
- `test_the_round_line_is_asked_where_the_version_first_plans_two_builds`,
  `test_a_round_of_one_build_or_one_that_adds_no_build_is_not_asked`.
- `test_the_three_fields_survive_the_log_on_both_paths` (frozen block and
  `stage.declared`), `test_a_stage_whose_event_has_none_of_the_fields_reads_as_before`
  (old log).
- `test_a_changed_line_on_a_recorded_stage_is_refused_never_left_unread` (done_when,
  touches, done_run), `test_a_stage_recorded_with_no_line_gains_the_one_a_fold_gives_it`.
- Report table: `test_a_checkers_line_needs_the_table_and_a_report_without_it_is_refused`,
  `test_a_table_no_line_asked_the_checker_for_is_refused_as_not_asked` (no line, tests,
  done_run), `test_a_no_on_a_publishable_report_is_refused`,
  `test_a_wait_needs_its_until_and_only_a_wait_has_one`,
  `test_an_old_report_without_the_table_is_read_again`,
  `test_the_template_shows_the_table_for_a_build_and_a_retro` (`next --schema`).
- done_run (all `sys.executable`): runs after a pass with `{tip}` filled; not after a
  failing check; a `no` (exit 3) leaves check's exit 0; `--if-due` runs it, and after a
  pass already recorded runs it once only; `--step done-when` runs it alone; a moved tip
  needs a new run; a stage without done_run has no step.
- Gate 12: nothing declared passes; tests form passes (gate 3's); done_run unrun holds
  naming code and `--step done-when`; checker answered passes, answered at an older tip
  holds naming the checker and `moxi rounds verdict`; no report holds; wait passes;
  verify-build skipped asks nothing.
- Wait: `B1.W2` next to the report's own `W1`; finish passes, the item holds the close,
  `mark ... --done` ends it; a re-check restating the same `until` adds none.
- Round line: close waits until yes or wait (and `show` keeps the until); no line, retro
  skipped, or no retro step: no wait; a retro report of a round with no line is
  refused the table.
- Gate 2: a rejected decision holds finish naming the mark; `moxi rounds next` shows
  the finish waiting with the command; a rejection made during finish's actions is
  caught by the reread after them; marked done, taken back, replaced by acceptance:
  no hold; ruled after landing: the build stays finished and the item holds the close.
- `test_design_kit_adds_the_round_line_only_where_two_builds_are_planned`.

Also: `tests/test_queue_batch.py::test_a_member_that_gained_a_finding_or_a_question_is_dropped_at_the_landing`
gains a `rejected-decision` case: the lander's reread drops the member with
`gate 2: decision B1.M1 was rejected and its fix is owed`.

Updated pins: gates 1–12 (`test_private_files.py`), empty design and report blocks and
their key/table layout (`test_design_block.py`, `test_report_block.py`), the commission
block lines (`test_commission_block.py`), `show --json` keys (`test_show.py`), fold's
declared/added records (`test_fold.py`, `test_stages.py`), a problem's line number
(`test_system_check.py`), the scripted round's retro (`test_scripted_round.py`).

## Suites run (all with umask 022, from `packages/rounds` for its tests)

| Run | Result | Wall time |
|---|---|---|
| whole `packages/rounds` suite, `-n 8` | 8282 passed, 68 failed, 5 skipped | 531 s |
| `pytest -m browser`, `-n 4` (PLAYWRIGHT_BROWSERS_PATH to a folder of symlinks naming the installed chromium 1243 as the pinned 1248) | 139 passed | 236 s |
| `tests/test_done_when.py` alone | 69 passed | 19 s |
| `uv run --locked moxi-dev check --static` (repo root), on the build commit | exit 0, every step pass | 307 s |
| `uv run --locked moxi-dev check --only lint` (repo root) | exit 1: only moxi-dev's known `_wmi` DEP001 in `tests/test_kit.py`; rounds' lint passes | 37 s |

The 68 failures are all `tests/test_rule.py` and are not mine: the same 68 fail at the
start commit with nothing changed (checked with the change stashed). Cause: this
environment's argparse refuses the positional ITEM after the options the test helper
puts first (`moxi rounds: error: unrecognized arguments: Q1`).

Timing-sensitive touched tests, 5× under `-n 2` (`test_need_reads.py`, which times a
read; `test_page_gather.py`; the new lander case in `test_queue_batch.py`): 43 passed
each run, 11.3–11.7 s each. No new test of mine depends on time.

Failures met and fixed on the way: the fixtures lacked done-when lines and round lines
(~550 failures in the first run, fixed by the fixture updates); a few pins shifted by a
line; a browser fixture's design needed the round line.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 088fc7e45fea773276b686eaeb8b1e67dbaf3bc9 .`
on the build commit: exit 0, no output (no hits). On the two commits with this report,
the first run exited 3 with one hit in this report, the demo's `next` header line
(`round-pointer`); that line is now described instead of quoted, and the scan run again
before the push (see the final message). My own read of the diff found no home path, machine
name, user name, token or key.

## The real thing, in a scratch home

HOME, MOXI_HOME and every XDG folder in a fresh `/var/tmp/dw-demo.*` folder, a fresh
git repo as `proj-a`, the venv's `moxi`. The folders were removed by name afterwards.

```text
== 1. fold refuses a new build stage with no done_when
$ moxi rounds fold proj-a/plan --as scout
moxi rounds fold: /var/tmp/dw-demo.YVGfRQ/notes/rounds/plan/design.md can't be read as a design's data block:
  - line 7: the build stage B1 is new to the round and has no `done_when`: every build stage says what can be run or seen once it does what it is for
    fix: add done_when = "<what is run or seen, in one line>", or done_when = "tests" where the tests passing is all it shows
exit 3

== 2. next shows finish waiting for a rejected decision's fix
$ moxi rounds next proj-a/fixes
(the header line: the round, its fix flow, B1, step finish, by builder)
then:  moxi rounds finish proj-a/fixes B1, or moxi rounds finish in the build's worktree
waits: decision B1.M1 was rejected and its fix is owed
  fix: fix it, then moxi rounds mark proj-a/fixes B1.M1 --done --record SHA
warning: B1 declares no slices, and its one slice has no sized brief: size the brief before a worker gets it
  fix: moxi rounds mark proj-a/fixes B1 --brief FILE
exit 0

$ moxi rounds finish proj-a/fixes B1 --as coder
moxi rounds finish: refused, with nothing written:
  - decision B1.M1 was rejected and its fix is owed
    run: fix it, then moxi rounds mark proj-a/fixes B1.M1 --done --record SHA
exit 3
```

## Decisions

1. **A changed line on a recorded stage is refused** (done_when, touches or done_run),
   as systems and render_pages are; the fix is a new stage id. A stage recorded with no
   line (commissioned, or from an old log) may gain one at a later fold, recorded in
   the freezing's `added` and printed. Major: it forecloses editing a line in place.
2. **The round line is asked** only where the version first declares a build stage and
   the plan (recorded, not left, plus new) then has two or more. Minor.
3. **Owner order**: `done_run` makes the owner code even when the wording is the tests
   form. Minor.
4. **Gate 12 never makes a landable build unlandable**: the tests form passes (gate 3
   holds it); a checker's line passes where `verify-build` is absent or skipped for the
   stage; no line passes. Major-ish: a skipped verify-build leaves a checker's line
   unanswered by design.
5. **A flow with its own `done-when` command step** keeps it; a stage with `done_run`
   runs its own argv under that name, other stages the flow's argv. Minor.
6. **done-when after CI, a cloud session or a lane** runs here once the pass is read;
   where it cannot run here (worktree elsewhere or not clean) `check` prints that it is
   left for `--step done-when`, and gate 12 holds until it runs. Minor.
7. **Gate 12 is in `finishing.AFTER`**, not `UNDER_LOCK`; not in batching's
   `NOT_REREAD`, so the lander reads it. Minor.
8. **Round line `wait`** meets the close; its `until` is shown with the round in `show`
   (`done when: ... waits until: ...`) and in `show --json`. It does not become a
   waiting item. Minor.
9. **No retro step, or retro skipped**: the close does not wait on the line (nobody
   answers it). Before a retro report is recorded, the retro step itself is what waits.
   Minor.
10. **The empty build and retro blocks always print `[done_when]`**, its comment saying
    to leave it out unless the line is asked; so an empty retro block now also needs the
    answer filled. Minor.
11. **A build report's `no` is refused only on a publishable verdict**; a `fold-first`
    report may say no, and gate 12 then holds. Minor.

## Deploy steps

None beyond the usual release of the rounds package. Existing rounds keep working: old
logs read with no lines, stages on record are exempt, and gate 12 passes for a stage
with no line. Designs folded from now on need `done_when` on each new build stage, and
a top `done_when` when the round grows to two builds; leads and design agents should be
told before the release (skill/brief text was not in scope here).

## Notes for the lead

- `show --json` / `round_data` gains `done_when`.
- Windows and macOS runs are owed by you. Touched test files: `design_kit.py`,
  `page_kit.py`, `test_board.py`, `test_brake.py`, `test_brief.py`,
  `test_browser_page.py`, `test_checklist_marks.py`, `test_checklist_told.py`,
  `test_closing.py`, `test_commission.py`, `test_commission_block.py`,
  `test_design_block.py`, `test_done_when.py`, `test_fold.py`, `test_need_reads.py`,
  `test_next.py`, `test_on_hold.py`, `test_page_gather.py`, `test_private_files.py`,
  `test_queue_batch.py`, `test_report_block.py`, `test_restamp.py`,
  `test_scripted_round.py`, `test_search_gate.py`, `test_self_start.py`,
  `test_show.py`, `test_stages.py`, `test_step_launch.py`, `test_steps.py`,
  `test_system_check.py`, `test_trace.py`, `test_verdict.py`.
- `packages/moxi-dev/renames.tsv` gains three `keep` rows for `stage.round` /
  `have.round` in `done_when.py`, which the renames step read as leftovers of the old
  `round` rename.
- `tests/test_rule.py`'s 68 failures here come from this environment's Python argparse
  and fail the same at the start commit.
- Many fixture lines in the touched tests run past 92 columns, as many already did; the
  repo's ruff selection does not check length.
