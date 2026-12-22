effort: high

# Cloud report: `next` reads the launcher's queue

- Start commit: 28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f
- Branch: claude/cloud-fd-b8-next-reads-queue
- Build commit: 03089c02ffd64430ac360168fcc9abcfeef35d62 (one commit, `[skip ci]` last line)
- Report commit: the commit after it, `cloud report [skip ci]`

## What was built, file by file

- `packages/rounds/src/moxi_rounds/queue_read.py` (new). The one caller in rounds of the
  launcher's `stage_jobs`. `read(ended_since, *, launches=False)` asks
  `modules.available("launcher")` first, then `modules.load("launcher", interface=7)`, and
  returns a `Read` whose `how` is `not-installed`, `unreadable` (busy, raising, too new, or
  older than interface 7, with `detail`) or `read`. `running()` is asked only with
  `launches=True` (the notice pass). It holds the tie rule (`tied`: recorded round/stage,
  else the job's folder is the work's place; a round's own step ties by round and step with
  no stage), `same_place` (core path rule, symlinks resolved, case folded where the file
  system folds it), `field`, `is_open`, `ended_after` and `entry`
  (`{"job","state","step","ended"}`). `UnfencedTest` still passes through.
- `notice_timer.py`. `_same_place`, `_field` and `_ENDED_JOB` moved out; `_read_launcher`,
  `_open_job` and `_job_of` stay as thin wrappers over `queue_read`, with the same results
  and the same `RoundsError` words. Two call sites use `queue_read.field` and
  `queue_read.same_place`. `_tell_free`, `_scan` and the other named functions are untouched.
  Docstring paragraph on the reader.
- `next_step.py`. `read` puts `jobs` on each group of a stage with an open build and adds
  `queue_unread` only when a read was wanted and failed. `_queue_jobs` makes one read per
  `next`, from the oldest open build's commission time. `_fix_waits` turns an open `fix` job
  into a wait of `verify-build`. `_recheck_groups` adds a `verify-build` group while the
  check waits and the re-check reads ready. Text: `queue: job X running`,
  `queue: job Y failed at <time>`, and `queue: not read (<reason>)` before the warnings.
  `next_line(name, stage=None)` plus `_chosen`, `_finished_line`, `_one_line`.
- `step_launch.py`. `queue_work` reads the queue at most once for all rounds, lazily at the
  first round with queued steps, and passes that read to `next_step.read`.
- `api.py`. Interface 13 `next_line`, docstring, `__all__`.
- `module.py`. `INTERFACES` 1–9, 11, 12, 13 (10 still left out); docstring; the launcher's
  OPTIONAL text names `moxi rounds next`.
- `README.md`. Commands `next` row, a paragraph under the `moxi rounds next` example, one
  clause in the notices part, interface 13 in "The read API".
- `CHANGELOG.md`. One bullet, first under "## Unreleased".
- `pyproject.toml`. The launcher extra's comment (words only).
- `packages/moxi-dev/renames.tsv`. Three `keep` rows (`round` as a string lookup in
  `queue_read.py`, `test_queue_read.py`, `test_step_launch.py`).
- Tests: `test_queue_read.py` (new), `test_next.py`, `test_step_launch.py`, `test_module.py`,
  `test_api.py`, and `test_stall_scan.py` (patch points only: five `notice_timer.modules`
  became `queue_read.modules`, one `notice_timer.accounts` became `queue_read.accounts`;
  no assertion changed).

## Tests added and what each proves

`tests/test_queue_read.py`
- `test_a_launcher_that_is_not_installed_is_never_loaded_and_says_so`: `available` says no → no `load`, how `not-installed`, reason "the launcher is not installed".
- `test_a_launcher_older_than_interface_7_can_t_be_read_and_says_why` (parametrized): a refused load is `unreadable`, with the loader's reason or "it is older than interface 7".
- `test_a_busy_too_new_or_raising_store_can_t_be_read_and_says_why`: Busy, StoreTooNew-like and other errors from `stage_jobs` are `unreadable` with their words.
- `test_a_read_that_works_gives_the_jobs_once_and_the_launches_only_when_asked`: one `stage_jobs` call, `running()` only with `launches=True`.
- `test_the_notice_pass_reads_through_it_in_its_own_words`: `notice_timer._read_launcher` gives empty for not installed and raises the old `RoundsError` words for unreadable.
- `test_a_job_is_tied_by_the_round_and_stage_it_records`: other round/other stage not tied; recorded stage wins over folder.
- `test_a_job_that_records_no_round_is_tied_by_its_work_place`.
- `test_a_place_reached_through_a_symlink_is_the_same_place` (skipped where symlinks can't be made).
- `test_a_place_spelled_in_another_case_is_the_same_where_case_folds` (case folding forced on through the core's flag).
- `test_a_round_s_own_step_ties_a_job_of_its_round_and_step_with_no_stage`.
- `test_open_ended_and_failed_after_a_time`: `is_open`, `ended_after`, `entry`, `field`.
- `test_only_this_module_of_the_package_asks_the_launcher_for_its_jobs`: no other source file in rounds calls `stage_jobs(`.

`tests/test_next.py`
- `test_an_open_job_of_the_step_is_listed_and_is_no_wait_of_it`: running, waiting and held jobs of the step are listed; the step stays ready; text lines.
- `test_a_job_that_failed_since_the_commission_is_listed_with_its_time_and_older_ones_not`: failed since commission listed with time; older, done, other step, other stage, other round and bare-folder-elsewhere jobs not.
- `test_an_open_fix_job_holds_back_the_re_check_until_it_ends`: before and after the fix commit; ready again once the job is done.
- `test_a_ready_re_check_has_its_group_while_the_check_waits_on_the_findings`: second group appears; with check ready only check is given.
- `test_a_queue_that_can_t_be_read_is_one_line_and_changes_nothing_else`: absent/old/busy → one line, exit code and every other key equal.
- `test_one_read_of_the_queue_asks_from_the_oldest_open_build_s_commission`: three open builds, one read, from the oldest commission.
- `test_a_round_with_no_open_build_asks_the_queue_nothing`.
- `test_next_with_queue_jobs_writes_nothing`: log and files unchanged.
- `next_line`: `test_a_step_an_open_job_carries_needs_nobody`, `test_a_step_nothing_carries_needs_the_lead_and_says_a_job_that_failed`, `test_an_unread_queue_needs_the_lead_and_is_said_at_the_end`, `test_a_re_check_held_back_by_a_fix_job_is_said_with_its_wait`, `test_a_question_that_holds_the_stage_needs_the_operator`, `test_a_reason_with_line_breaks_is_one_line`, `test_a_round_s_own_step_leaves_the_stage_out_and_ties_its_job`, `test_a_finished_stage_needs_nobody_unless_a_switch_of_its_own_is_due` (lead switch, then operator switch), `test_a_closed_round_and_a_stage_out_of_the_plan_need_the_lead`, `test_next_line_refuses_what_check_due_refuses`.

`tests/test_step_launch.py`
- `test_rounds_announces_interface_13_with_next_line_beside_12_but_not_10`.
- `test_queue_work_reads_the_queue_once_for_every_round_and_not_at_all_with_none_queued`.
- `test_queue_work_still_gives_a_step_whose_own_job_is_open`.
- `test_a_queued_re_check_is_given_after_a_fix_commit_and_not_while_a_fix_job_is_open` (and again once the fix job failed).
- `test_queue_work_with_a_queue_that_can_t_be_read_answers_as_without_one`.

Changed: `test_module.py` (13 offered, 14 not), `test_api.py` (`__all__`, interface 13).

## Suites (Linux, Python 3.12, `-n 4`)

| run | passed | failed | skipped | errors | wall |
|---|---|---|---|---|---|
| touched files (queue_read, next, step_launch, stall_scan, notice_timer, notice_owed, module, api, board) | 496 | 0 | 0 | 0 | 23.0 s |
| next + step_launch + queue_read with `modules.available` saying no for the launcher | 167 | 0 | 0 | 0 | — |
| whole `packages/rounds` | 8485 | 68 | 6 | 5 | 689.8 s |
| the five erroring files again, alone | 140 | 0 | 0 | 0 | 18.4 s |
| `test_rule.py` at the start commit | 99 | 68 | 0 | 0 | 11.8 s |

- With the launcher reported absent, nothing differed: the same 167 passed.
- The 68 `test_rule.py` failures are the same 68 at the start commit (`assert 2 == 0` / `2 == 3` from the command's usage exit); not from this change.
- The 5 collection errors (`test_connector_answer`, `test_connector_open_questions`, `test_connector_rounds`, `test_switch_surfaces`, `test_times`: "moxi-connector is not installed") came from running `moxi-dev check --only lint` at the same time, whose sync changed the shared venv during the suite. Alone they pass (140).
- Timing tests 5× under `-n 2`: none added waits on time, a process or a socket, so none run.

## Checks

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads pass). A first run failed names (three test names said "folder") and renames (three string lookups of `round`); fixed by renaming the tests and adding keep rows.
- `uv run --locked moxi-dev check --only lint`: exit 1, `lint fail (moxi-dev)`: `packages/moxi-dev/tests/test_kit.py:868:12: DEP001 '_wmi' imported but missing from the dependency definitions`. That file is unchanged from the start commit; not in my files. rounds: 3 contracts kept, no dependency issues.
- The renames row for the old `recorded_round = _field(job, "round")` line in `notice_timer.py` is left in place (that line is gone; the check passes with it; reorder nothing).

## Scan

See the final message of the session for the exit code; the scan runs after this report is committed (`moxi publishing scan --ci --rev HEAD --from 28bfe4fa…`). My own diff was read for home paths, machine names, user names, tokens and keys.

## Readings A–N

- A (minor): `driver` is always `false`; no event types or placeholders added.
- B (minor): `_read_launcher(ended_since)`, `_job_of(job, piece)`, `_open_job(job)` kept as thin wrappers; `running()` asked only for the pass. Findings: tests patched `notice_timer.modules`/`accounts`; those patch points moved to `queue_read` (six lines in `test_stall_scan.py`).
- C (minor): `jobs` only on groups of stages with an open build (empty list when read and none); `queue_unread` only when a read was wanted and failed; no open build → the launcher is not asked. test_next's exact data comparison unchanged and passing.
- D (minor): a job tied by folder only records no step, so it is not listed in `jobs` (it still holds a step for the notice pass).
- E (major): an open `fix` job makes `verify-build` `waiting`, with a wait `{"reason": "job X fixes B2 (running): no re-check starts while a fixer works", "fix": "moxi launcher queue show X"}` and an internal cause entry; made where `next` assembles groups, not in `steps.py`; `steps.WAIT_KINDS` left as is. Finding: the wait's kind "queue" is not visible in the JSON (waits carry reason and fix only), so no new kind constant was added.
- F (major): the `verify-build` group is added while check waits, also when the only wait is the fix job. When check is ready no group is added: `next` then hides a ready re-check (for example a first pass with no report yet) behind the ready check.
- G (minor): `queue_work` reads at most once for all rounds, not at all with nothing queued; no queued `verify-build` while a fix job is open; an unreadable queue answers as today. Finding on `round_pull.pull`: the tick holds its file lock and its own autocommit connection on a WAL store, with no transaction open while `queue_work` runs. The read-only connection (query_only, 1 s busy timeout) neither blocks nor is blocked by WAL writers; only a checkpoint with RESTART/TRUNCATE or a rollback-journal store could make it wait, at most 1 s, and then it reads as busy and `queue_work` answers as without a queue.
- H (minor): `groups_of` makes no second read (it takes the read made by `read`). The board's `groups` value is unchanged: the second group is added in `_groups`, on the read path, not in `groups`.
- I (minor): `_chosen(made)`: first ready group, else the first with an open job in `jobs`, else the first.
- J (minor): stage `None` → the round's own steps; jobs tie by round and step with no stage; the stage is left out of the line. `next` shows jobs for stages only (own groups get jobs only through `next_line`).
- K (minor): a finished stage with a due switch needs the switch's owner (`switches.owed_by`: operator, else lead) and names it; else `next: B3 finished`, step `None`, needs `none`. Closed round and left plan → lead. Finding: a stage id not in the plan at all says `is not in the plan` (my wording).
- L (minor): operator when `notices.operator_wait` says so or the group's `by` is the operator.
- M (minor): one line: breaks and runs of spaces folded; an unread queue is said last.
- N (minor): bad arguments, an unknown round and an unreadable log raise as `check_due` does (BadArgument, NoRound, Unreadable).

## Design misfits

- With an open fix job, `next_line` for the stage chooses `verify-build` (waiting) and needs `lead`: the fix job's step is `fix`, not the stage's next step, so "an open queue job carries the step" does not hold.
- `next_line` does not look at switch groups of stages that are not finished.
- The "queue" kind of the fix wait lives in words only.

## Example: a group's `jobs` (live run)

```json
{
  "step": "check",
  "stage": "B1",
  "state": "ready",
  "waits": [],
  "jobs": [
    {"job": "tidy-check", "state": "held", "step": "check", "ended": null}
  ]
}
```

A failed job reads `{"job": "tidy-check", "state": "failed", "step": "check", "ended": "<event stamp>"}` and its text line is `queue: job tidy-check failed at <time>`.

## Example: `next_line` (live run)

```python
{'line': 'next: B1 check ready: job tidy-check held', 'step': 'check',
 'state': 'ready', 'needs': 'none', 'driver': False}
```

## What the fix-step build must do at merge

- Its `fix` group goes after the stage's first group in `groups`; the re-check group from this build is inserted after the stage's last group in `_groups`, so the order is check, fix, verify-build.
- `_chosen` is the reading-I function: extend it there (a ready fix step is chosen before a waiting re-check), not with a second chooser.
- `next_step.FIX = "fix"` is the step name this build reads off jobs; replace it with their steps constant.
- `_job_steps` gives `verify-build` the `fix` jobs; their fix group should get jobs of step `fix` through the same `_queue_jobs`.

## Deploy steps

- Update the `moxi-rounds` package; no store, settings or schema change. The launcher at interface 7 is read as before; nothing to migrate.

## Notes for the lead

- `moxi-dev check --only lint` fails on `_wmi` in moxi-dev's own tests at the start commit already.
- Running lint (which syncs) in parallel with a suite run changes the shared venv mid-run.

## Owed by the lead on Windows and macOS

Run these test files there:
1. `packages/rounds/tests/test_queue_read.py` (symlink and case-folding ties matter most there)
2. `packages/rounds/tests/test_next.py`
3. `packages/rounds/tests/test_step_launch.py`
4. `packages/rounds/tests/test_stall_scan.py`
5. `packages/rounds/tests/test_module.py`
6. `packages/rounds/tests/test_api.py`

Two live steps:
1. `moxi rounds next` for a round with a queued job of a stage with an open build shows `queue: job <id> <state>` under that stage's group.
2. With the launcher's store out of reach, `moxi rounds next` shows `queue: not read (<reason>)` and exits as before.

## Live run (scratch home, made-up project `alpha`, round `alpha/tidy`)

```
queued tidy-check (work check, harness claude); 0 ahead of it
held tidy-check: held for a look
== moxi rounds next alpha/tidy
(header line: the round, flow fix, stage B1, step check)
then:  moxi rounds check alpha/tidy B1, or moxi rounds check in the build's worktree
briefs: moxi rounds brief alpha/tidy B1 --role check
queue: job tidy-check held
waits: nothing
== with the launch store unreadable: moxi rounds next alpha/tidy
(header line: the round, flow fix, stage B1, step check)
then:  moxi rounds check alpha/tidy B1, or moxi rounds check in the build's worktree
briefs: moxi rounds brief alpha/tidy B1 --role check
waits: nothing
queue: not read (the launcher can't be read: unable to open database file)
exit 0
== next_line
{'line': "next: B1 check ready: queue not read (the launcher can't be read: unable to open database file)",
 'step': 'check', 'state': 'ready', 'needs': 'lead', 'driver': False}
```

(Each `next` also printed a warning that B1's one slice has no sized brief; the live round was made without one.)

## Timing

Store seeded with 2000 ended and 150 open jobs plus the live job (2151 rows read).
`moxi rounds next alpha/tidy`, five runs each, wall/cpu seconds:

| | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|
| start commit | 0.413/0.414 | 0.497/0.496 | 0.335/0.333 | 0.359/0.352 | 0.377/0.369 |
| this build | 0.596/0.596 | 0.459/0.456 | 0.497/0.490 | 0.605/0.593 | 0.530/0.527 |

Split, in fresh processes: loading the launcher's API 0.164, 0.165, 0.148, 0.177, 0.151 s; the `stage_jobs` read 0.007, 0.007, 0.007, 0.009, 0.007 s. The median difference (about 0.15 s) is the API load; the read is about 7 ms.
