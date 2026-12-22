effort: high

# Cloud report: launcher, a build job's run counts by the tree it leaves

Start commit: `5357f704d634fd9916c9cc30d4581cd6af142d40`. Branch:
`claude/cloud-bpu-b22-queue-stop-counts`. One build commit, then this report.

## What was already there

The start commit already read a fix or build job's progress by its commits
(`_spends_context_handoff`, `_self_handoffs`, `COMMITTING_ROLES`). It did not read trees,
did not count a waiter's end with no fired mark as a context end, and had no run bound.
All three were built here. `round_step.is_build_job` was used as it is.

## What was built, file by file (all in packages/launcher)

- `src/moxi_launcher/tick.py`
  - Constants: `TREE_WAIT_S = 2.0` beside `GIT_WAIT_S`; `MARKED_RUNS = (0, 100)`,
    `MARKED_RUNS_DEFAULT = 0` and `MARKED_RUN_BOUND = "marked-run-bound"` after
    `FIX_SESSIONS`. All four, `marked_runs` and `run_trees` are in `__all__`, one per line.
  - `marked_runs(found=None)`: reads `queue.marked_runs` with `_clamp` over (0, 100):
    0 is off, below 0 reads 0, above 100 reads 100, unreadable reads the default.
  - `run_trees(runs)` and `_tree(work_dir, rev)` beside `run_commits`: the last run's
    `end_tree` (`HEAD^{tree}`), `start_tree` (`<head>^{tree}`) and `progress`. Progress is
    an end tree that is none of: this run's start tree, any earlier run's `start_tree` or
    `end_tree`, and the first run's tree read from its `head` when its record holds no
    `start_tree`. A missing `cwd`, no `head`, outside git, or a failed or slow read is
    `progress: false`. Each read is `git rev-parse --verify --quiet <rev>^{tree}` with
    `wait_s=TREE_WAIT_S`; a rev starting with `-` is not read.
  - `_made_progress(record)` beside `_spends_context_handoff`: `progress` where the record
    has it, else a known, non-empty commit list. `_spends_context_handoff` and
    `_self_handoffs` read it, so a run is read one way only.
  - `_settle_context_handoff` takes `stop_idle=` (keyword-only) and records
    `stop_idle: true` on `context_handoff`, beside `notice_at`/`stop_at` when fired. The
    not-spent words for a build job's run say "it left a new tree"; others keep "with N
    commits".
  - `_spend_context_handoff` takes `by_tree=` (keyword-only): a build job's cap failure
    reads "N context ends that left no new tree reached its cap"; every other job keeps
    "verified context hand-offs".
  - Docstrings: the module docstring (outcomes, the fix/build spending paragraph, what a
    run records), `context_handoffs`, and each function changed.
- `src/moxi_launcher/settings.toml`: `[queue.marked_runs]` (int, default 0, group Queue)
  right after `[queue.context_handoffs]`; the doc of `queue.context_handoffs` rewritten.
- `tests/test_queue_stop_counts.py`: new, 28 test functions, 57 cases (below).
- `tests/test_queue_stop_end.py`: one test changed (below).
- `tests/test_settings.py`: `queue.marked_runs` added to the defaults map and to the
  Queue group's list, after `queue.context_handoffs` (two added lines).
- `README.md`: in "The run queue", the three-unasked-hand-offs paragraph (progress, and
  what a build job's progress is), the `queue.context_handoffs` paragraph (the tree
  reading, the recorded keys, the new setting, and that with the bound at 0 a build job
  whose every run leaves a new tree goes on, each run bounded only by its own wall clock),
  the unverified `state: left` sentence, and in "A build job's run past its stop" the
  sentence on what its end spends.
- `CHANGELOG.md`: one bullet, first under `## Unreleased`.

No other file and no other package. No environment variable, no store or schema change,
`module.py` and `store.py` untouched.

## The lines changed in `settle`, one by one

1. After `commits = run_commits(...)`: a comment, `build_job = round_step.is_build_job(job)`,
   and `if run and build_job and not moved: commits = {**commits, **run_trees(runs)}`.
   The trees go into the same mapping, so the existing `run.update(commits)` writes them;
   no line was added there.
2. `left` branch: `if fired:` became `if fired or stop_idle and build_job:`, and the call
   to `_settle_context_handoff` gained `stop_idle=stop_idle and build_job`.
3. `left` branch, unasked hand-off: the condition `not commits.get("commits")` became
   `not _made_progress(commits)`; its comment was reworded; the `hand-off-loop` words now
   say "none leaving a new tree" for a build job (a `none_made` local, two lines) and keep
   "none with a known commit" for every other job.
4. A new `elif` between `base-not-done` and `session-cap`: a build job whose state is
   `continuing` or `waiting` and `0 < marked_runs() <= len(runs)` fails
   `marked-run-bound`, told with the count, the bound, the run's reason and its hand-off
   file when it wrote one; `behind` is set, so jobs bound `--after` it are held. The run's
   `outcome` is left as it was.

The `context-stop` branch's condition needed no change: it already calls
`_settle_context_handoff` with `commits`, which now carries `progress` for a build job.
The block at the end of `settle` that assembles `changes` was not touched, nor the
`run["end"]` lines, the `stop_end`/`in_hand_in` copy, or the last lines.

## Git calls at a build job's settle

Before (a run in a git folder, not off its branch): `off_branch` 2 (`git_at`) + 1 or 2
ancestor reads; `run_commits` 2 (`git_at`) + 0 to 2 ancestor reads + 0 or 1 `rev-list`;
`uncommitted` 1 where the folder was clean at the first run. 5 to 10 in all.
Now: 2 more (`HEAD^{tree}`, `<head>^{tree}`), and 1 more again (the first run's
`<head>^{tree}`) only for a job whose first run holds no `start_tree` (recorded before
this change, or its read failed). 7 to 13. Each tree read is bounded at 2 s. A job that
is not a build job makes the same calls as before. A run with no `cwd` makes none; a run
with no `head` makes one.

## Tests added (tests/test_queue_stop_counts.py) and what each proves

Real git folders (`core.autocrlf false`, files written as bytes); `commit` from
test_queue_marks makes empty commits, `real` here commits a new file.

- `test_a_build_jobs_runs_that_each_leave_a_new_tree_spend_nothing`: five context
  hand-offs, each with real work, past the cap of 3: `spent` false, `progress` true, the
  trees match git, the job runs on; the words say it left a new tree.
- `test_a_run_that_leaves_no_new_tree_spends_one` (8 cases): an empty commit, an amend
  keeping the tree, a revert to the tree the first run started on, a reset to a tree an
  earlier run left, no commit (on the first run and later), work left uncommitted (first
  run and later) each spend one.
- `test_a_reset_to_the_tree_the_first_run_started_on_is_no_progress`.
- `test_a_run_that_does_nothing_on_a_commit_made_between_two_runs_spends`: another
  session's commit between runs (the launch's recorded `head`) is no progress.
- `test_context_ends_before_the_first_real_commit_fail_the_job_at_the_cap`: three ends
  (one an empty commit) fail `context-handoff-loop`; the words don't say "verified".
- `test_a_build_job_outside_git_spends_and_records_no_tree`,
  `test_a_run_with_no_head_spends_and_records_its_end_tree`,
  `test_a_tree_read_that_fails_or_outlasts_its_bound_spends` (2 cases: a failed read and
  a `TimeoutExpired` stand-in, no real wait; also pins `timeout=2.0`).
- `test_a_context_stop_counts_as_a_left_does`: with a new tree `spent` false, with an
  empty commit spent.
- `test_a_waiters_end_is_a_context_end_and_fails_the_loop_at_the_cap` (fired and not):
  records `stop_idle`, `wrap_asked`; fails `context-handoff-loop`, never `hand-off-loop`.
- `test_a_waiters_end_with_progress_spends_nothing` (fired and not).
- `test_a_waiters_end_whose_hand_off_ends_the_job_spends_nothing` (done, blocked).
- `test_an_unasked_hand_off_that_left_a_new_tree_breaks_the_row`, and
  `test_three_unasked_hand_offs_with_empty_commits_fail_the_hand_off_loop`: the words say
  "none leaving a new tree", not "known commit".
- `test_wall_clock_ends_count_toward_their_own_cap_alone` (4 cases: `in_hand_in`
  true/false x progress or not): `wall-clock-loop` at 3, no `context_handoff`.
- `test_a_build_job_fails_at_its_marked_run_bound_though_every_run_made_progress`: the
  count, the last end, the hand-off path and "Held behind it: 1 job(s), first k."; k is
  held `after-failed j`; the last run keeps outcome `left`.
- `test_any_run_counts_toward_the_marked_run_bound` (wall clock, rate-limited, first
  lost).
- `test_a_run_that_ends_the_job_done_at_the_bound_is_done`, `test_no_bound_at_zero`.
- `test_a_fix_job_with_a_hand_in_root_keeps_its_session_cap` (bound 0 and 11:
  `session-cap` at 10; bound 5: `marked-run-bound` comes first).
- `test_marked_runs_reads_its_default_and_bounds` (8 cases),
  `test_marked_runs_is_a_queue_setting_after_context_handoffs`.
- `test_every_other_job_counts_by_its_commits_and_has_no_bound` (build and fix without a
  `hand_in_root`, merge, check, plain; with the bound at 1): no tree keys, today's
  spending, no bound.
- `test_a_build_or_fix_job_without_its_own_root_loops_by_its_commits`.
- `test_earlier_runs_recorded_without_trees_count_by_their_commits` and
  `test_a_run_after_runs_without_trees_is_compared_with_the_first_runs_start`.
- `test_made_progress_reads_progress_else_commits`.
- `test_the_trees_and_progress_are_on_the_run_and_queue_show_prints_them`.

## Test changed

`tests/test_queue_stop_end.py`: `test_an_unfired_stop_end_counts_toward_the_hand_off_loop`
became `test_an_unfired_stop_end_spends_context_hand_offs`. A waiter's end with no fired
mark now counts as a context end, as asked: each run records `wrap_asked` and
`context_handoff == {"stop_idle": True}`, and the job fails `context-handoff-loop` at the
third, not `hand-off-loop`. `test_a_stop_end_spends_context_hand_offs_as_today` passes
unchanged (its folder is outside git, so no progress). No test in test_tick.py or
test_queue_marks.py changed: their jobs carry no `hand_in_root`.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- tests/test_queue_stop_counts.py, test_queue_stop_end.py, test_queue_marks.py,
  test_settings.py, test_tick.py: 534 passed, 0 failed (30 s, -n 4).
- Whole packages/launcher suite: 10619 passed, 2 skipped, 0 failed, 1 warning (an
  existing `test_relaunch.py::test_env` return warning); 286 s, -n 4.
- Browser tests (`-m browser`): 320 passed, 0 failed; 699 s, -n 4. Playwright wanted
  Chromium build 1248 and 1243 is installed; a folder of symlinks named for 1248 given as
  `PLAYWRIGHT_BROWSERS_PATH` let them start. Two fake-harness processes
  (`claude plugin list --json` from a slot test's fake harness) were left running after
  that run; they were ended by pid. They are not from this change's tests.
- The new file five times under -n 2 (its tests start short-lived processes through the
  neighbours' `end_row`): 57 passed each time; 21 s, 10 s, 11 s, 9 s, 10 s.
- `uv run --locked moxi-dev check --static`: exit 0 on the final tree (tags, refs, names,
  ruff, renames, release, pronouns, machine, times, reads pass; 392 s). A first run found
  one `times` hit in tick.py (`f"{words}{made} ..."` read as a stamp); the line was
  rewritten and the check passes.
- `uv run --locked moxi-dev check --only lint`: exit 1, only on the known deptry finding
  `DEP001 '_wmi'` in packages/moxi-dev/tests/test_kit.py (not this change); launcher's
  lint, contracts and deptry pass.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 5357f704d634fd9916c9cc30d4581cd6af142d40 .`
over both commits and the tree: exit 0, no findings; its only output was uv building the
workspace and uv's deprecation warnings about its TLS setting. A read of `git diff 5357f704..HEAD` for home paths, machine or user
names, tokens and keys found none. Neither commit message carries a session line.

## Readings, as decisions

1. The first run's tree is read at the settle from the `head` the launch recorded, not
   at the launch: the same tree, nothing changes at the launch, and a job already running
   when this lands is read right. Minor; forecloses nothing.
2. Progress compares with the trees runs started on as well as those they left, so a run
   that does nothing on someone else's commit between two runs is no progress. Minor.
3. The commit reading stays for a build or fix job with no `hand_in_root`; a run is read
   one way only (`progress` where the record has it, else commits). Minor.
4. A waiter's end spends `queue.context_handoffs` without a fired mark (it records
   `stop_idle`). Minor; it is the change asked for.
5. A rate-limited, lost or cut-off run counts toward `queue.marked_runs`, as toward the
   fix job's 10. Minor.

None of the readings turned out wrong against the code.

Further decisions made here:

- A failed read of the first run's tree from its `head` (when its record has no
  `start_tree`) counts as no progress, the same as any tree that can't be read, rather
  than adding nothing to the comparison. Minor; it only acts on jobs whose first run
  predates this change, or whose first read failed.
- The trees are merged into the mapping `settle` already holds from `run_commits` and
  passes to the counts, so `run.update(commits)` writes them; no new parameter on
  `settle`.
- `queue.marked_runs` is read only when a build job's run would continue it or leave it
  waiting, so other settles read no extra setting.
- `context_handoffs()`'s docstring now says it counts a build job's waiter end too; its
  setting label ("End a job after verified context hand-offs") was left as it was, to
  change no line the design didn't name.

## Where the design and today's code differed

- The design names `_spends_context_handoff`, `_settle_context_handoff` and
  `_self_handoffs`; `_spend_context_handoff` also had to change (keyword `by_tree`) for
  the cap-failure words.
- A `hand_in_root` is refused at `queue add` for a job whose brief does not name build or
  fix, so "a merge or check job, and a plain job" without new behaviour can only be tested
  without a `hand_in_root`; they are.
- The words a waiter's end with progress is told join the existing
  `_stop_idle_words` text ("...it continues, from the hand-off the queue wrote for it")
  with "; it left a new tree: context_handoffs not spent, N used, M left."

Nothing in the design failed to fit.

## Deploy steps for the lead

None: no store migration, no config to set. `queue.marked_runs` defaults to 0 (off).

## Owed by the lead, on Windows and macOS

tests/test_queue_stop_counts.py, tests/test_queue_stop_end.py, tests/test_queue_marks.py,
tests/test_tick.py, tests/test_settings.py. Also owed: a live queued build job on Claude
that ends for context once with a real commit and once without (not run here: no live
queue or real harness).

## Before the local checks

- git here is 2.43; the tree reads use only `rev-parse --verify --quiet <rev>^{tree}`.
- `fired or stop_idle and build_job` in `settle` relies on `and` binding tighter than
  `or` (ruff accepts it).
- This session's preferences named a startup tool that is not among this session's tools;
  it was not called.
