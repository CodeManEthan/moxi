effort: high

# Report: a red job cancelled in its attempt before is rerun alone

Start commit: `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f` (in `origin/ci/queue-28bfe4fa1e45-764`,
below its tip). Branch: `claude/cloud-cjt-b1-cancelled-job-try`. Build commit: one, `rounds: rerun
alone a red job that was cancelled in its attempt before`.

## What was built, file by file

### packages/rounds/src/moxi_rounds/batching.py

New, in new code:

- Constants after `RERUN_CANCELLED`: `UNTRIED_WHY = "untried"`, `UNTRIED_RERUNS_MAX = 2`,
  `UNTRIED_REFUSALS_MAX = 2` (lines 405-411).
- `_Pass.rerun_untried_jobs(runs, rerun, read, *, commit, batch=None, head=None,
  local_red=False) -> bool` (lines 2967-3074), placed right after `rerun_cancelled_jobs`.
  It returns True when the caller is to wait (an ask was made, an ask is waited for, or the
  jobs could not be read), False when the red path goes on as before. One function serves
  both the batch (`red`) and the target's full run (`head_state`). Steps:
  1. False when `ci.local` is red, the read is not red or cancelled, the one rerun reran
     nothing or was refused, no job of the one rerun's `before_jobs` ended `cancelled`, or
     FAILURES is recorded after the one rerun. (Nothing is read from the host in these
     cases, so a run with no cancelled job takes exactly the steps it took.)
  2. Reads `latest_jobs` of the one rerun's runs; a failed read says so and waits.
  3. If an untried rerun was asked: while the asked job's latest attempt still has the
     recorded start time (or is not listed), wait, for `ABSENT_S` after the ask at most;
     then say so and return False (red path).
  4. For each red gating job (completed, conclusion not success/skipped/neutral; gating as
     `QueueCi.failures` picks names): if it has had `UNTRIED_RERUNS_MAX` asks or
     `UNTRIED_REFUSALS_MAX` refusals, or its attempt before did not end `cancelled`, or it
     has no attempt before (not in `before_jobs`, or still the same start time), return
     False. Its attempt before is the attempt the newest accepted ask for it followed
     (recorded `conclusion`), else its `before_jobs` entry.
  5. No red gating job: False. A run going: wait. Else `rerun_job` the first due job, record
     it, say it, return True.

Existing functions changed (line numbers are the new file's):

- Module docstring: **Read** lines 69-70 (one sentence extended: the second red takes the
  focused-retest path "once no red job is owed its try"); **Red** lines 188-192 (the rule in
  one sentence, inserted before "Still red, its failures are listed").
- `red`: 3 lines added at 2244-2246, the call right after `rerun_over` says True and before
  FAILURES.
- `rerun_over`: docstring lines 2834-2835 and 2 lines added at 2842-2843: an untried rerun
  recorded after the one rerun counts as read past. Reason: the untried record clears the
  read's cancel records (see the trap below), and one of `rerun_over`'s reasons is a cancel
  recorded done; without this line a batch could wait up to `ABSENT_S` after its ask.
- `read_head`: docstring lines 3116-3117 (the full run is also read past each job owed its
  try).
- `head_state`: line 3151 `rerun = _newest(runs, RERUN)` became `_newest(runs, RERUN,
  why=None)`, so the head's one rerun (recorded with no `why`) is still found when an untried
  record follows it; 2 lines added at 3174-3175, the call right after `rerun_over` and
  before `main_read(RED)`.

Nothing moved, renamed, reordered or reformatted. `read_cancel_records`,
`guard_read_cancel`, `cancel_running_read`, `advance`, `rerun_cancelled_jobs`, the move,
`queue_ci.py`, `failures.py` and `queue_file.py` are untouched.

### packages/rounds/tests/test_queue_batch.py

A section "a job that has not had its try" (helpers `attempt`, `untried_red`,
`untried_reruns`, `kinds_of`) and 11 tests; no existing test changed.

### packages/rounds/tests/test_queue_main.py

`settings` and `attempt` added to the imports (the import lines re-wrapped), helpers
`untried_head` and `head_reds`, and 2 tests; no existing test changed.

### packages/rounds/README.md, CHANGELOG.md

"A red candidate": the rule in two sentences. The target's full run paragraph ("Each pass
the lander also reads the full run at the target's head"): one clause. CHANGELOG: one
bullet at the top of Unreleased.

## Tests added, and what each proves

In test_queue_batch.py (a batch of two unless said; first attempt `linux` failed, `macos`
cancelled before it ran; one rerun asked; the rerun read going):

| test | proves | at the start commit |
|---|---|---|
| `test_a_job_cancelled_before_its_try_is_rerun_alone_and_the_batch_lands` | the case seen: `linux` green and `macos` red after the rerun: one `rerun_job` of `macos`, no FAILURES, no halving; an ask not yet visible is waited for and not repeated; green after it lands both; the record's fields and the lander's line | fails |
| `test_red_again_after_the_untried_jobs_rerun_takes_the_red_path` | red again after the extra run: FAILURES, halved, nothing more run | fails (asserts the extra run) |
| `test_a_job_cancelled_again_and_again_is_rerun_twice_then_takes_the_red_path` | cancelled, cancelled, extra 1, cancelled, extra 2, cancelled: the red path, `2 of 2` said | fails |
| `test_a_job_that_failed_twice_beside_one_cancelled_first_reruns_nothing_more` | `linux` failed twice beside `macos` cancelled first: no extra run | passes |
| `test_a_job_that_failed_after_its_cancel_is_rerun_once_and_ends_failed_again` | cancelled, failed, extra 1, cancelled: had its two tries | fails (asserts the extra run) |
| `test_a_lander_restarted_after_the_ask_reads_it_and_asks_nothing_again` | a new lander (a new `FakeCi`, same log) between the ask and its attempt showing asks nothing; lands when green | fails |
| `test_an_untried_jobs_rerun_is_asked_after_the_cancel_and_never_cancelled` | one member; gates `linux`, `macos`; an ungated job going at the second red is cancelled first; the extra run is asked only after the cancel is recorded done; while it goes (read pending) no cancel is asked, at the cancel's recorded bound and past it, and no read is marked cancelling; lands when green | fails |
| `test_a_log_with_no_untried_rerun_takes_the_steps_it_took` | a one rerun with no job list (as an older lander may have): no job read for this rule, no extra run, the one rerun the only rerun record, FAILURES, halved | passes |
| `test_an_untried_rerun_record_leaves_the_older_readings_as_they_were` | `queue_file.fold` keeps the record in `runs`/`head_runs`; `_newest(..., why=RED_WHY)` still finds the one rerun; the head's `why=None` reading finds its one rerun; `candidate_runs`, `mains`, `paused` and `queue_view.lines` are the same with and without it. Written with the stored words, so it runs on the start commit too | passes |
| `test_a_refused_untried_rerun_is_asked_again_once_then_takes_the_red_path` | a refusal is recorded with the host's words, said, asked again on the next pass; after the second, the red path; three passes at one clock reading | fails |
| `test_an_untried_rerun_that_never_shows_takes_the_red_path_after_absent_s` | an accepted ask whose attempt never shows: waiting at `ABSENT_S - 1` after it, the red path at `ABSENT_S`, said once | fails |

In test_queue_main.py (the target's full run, through `_Pass.head_state`):

| test | proves | at the start commit |
|---|---|---|
| `test_the_targets_untried_job_is_rerun_alone_and_its_green_read_stands` | one extra run, waited for, not repeated, then green recorded; no red | fails |
| `test_the_targets_untried_job_red_again_is_read_red_once` | red after the extra run: red recorded once, read again from the record | fails |

The design's list: the case (1), red again (2), cancelled again and again (3), restart (5),
the target's run (6), the cancel trap (7) all fail before the change, each on the missing
extra run (not on a missing name). Failed twice (4) and the older-log tests (8) pass before
it, as they should. The refusal and never-seen tests (9) fail before it (no ask is made).
No test sleeps; every wait is the test's clock.

## Suites run (as an ordinary user, umask 022, Python 3.12)

| run | result | wall |
|---|---|---|
| packages/rounds whole suite at the start commit (baseline, -n 4) | 68 failed, 8610 passed, 5 skipped | 747 s |
| packages/rounds whole suite with the change (-n 4) | 68 failed, 8623 passed, 5 skipped | 620 s |
| test_queue_batch.py + test_queue_main.py with the change (-n 3) | 198 passed | 171 s |
| the 13 new tests at the start commit (test files copied in) | 10 failed, 3 passed | 9 s |

The 68 failures are all in tests/test_rule.py, the same ids at the start commit and with the
change (diffed): `moxi rounds: error: unrecognized arguments: narrow:Q1=B2,B1`, the
sandbox's argparse refusing a positional after options. Not this build's.

Five times under -n 2, the 13 new tests (before the final commit):
13 passed in 9.48 s, 8.95 s, 52.98 s, 8.41 s, 9.63 s (the 53 s run overlapped other work on
the machine). An earlier five on the first form of the tests: 13 passed each, 13-17 s.

Static: `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
release, pronouns, machine, times, reads pass). `uv run --locked moxi-dev check --only lint`:
exit 1 only for the known deptry `_wmi` finding in packages/moxi-dev/tests/test_kit.py;
rounds' lint passes. No `renames.tsv` row was needed.

## The new record, and the lander's line

```json
{"event": "run", "batch": "d45bece3e77c-1", "kind": "rerun", "why": "untried",
 "state": "asked", "runs": ["101"], "run": "101", "job": "4", "name": "tests (2)",
 "started_at": "2026-12-22T10:04:11Z", "conclusion": "failure", "at_s": 1766397900.0,
 "code": 0, "said": ""}
```

(`queue_file.append` adds its own stamp.) For the target the record has `"head": "<sha>"`
and no `batch`. `run`, `job`, `name` are the attempt the ask follows, `started_at` and
`conclusion` that attempt's; `runs` lists the run so ci_times' cache of the run goes stale
as for any rerun. A refused ask is the same with `"state": "refused"` and the host's `code`
and `said`.

Lines:

```
lander of proj-a: batch d45bece3e77c-1: rerunning job tests (2) by job, 1 of 2: it ended cancelled in its attempt before, so it has not had its try
lander of proj-a: batch d45bece3e77c-1: rerun of untried job tests (2) failed: <the host's words>
lander of proj-a: batch d45bece3e77c-1: the rerun of untried job tests (2) showed no new attempt in 600 s: the run is read red
lander of proj-a: the target at 1a2b3c4d5e6f: rerunning job tests (2) by job, 1 of 2: ...
```

## The trap: why the record is a `rerun` with a `why` of its own (decision, major)

`read_cancel_records` forgets a read's CANCEL records at any `run` event of kind `rerun`
for the same batch or head. Recording the ask as kind `rerun`, `why` `untried`, ends the
lander's cancel of ungated work for that run, so the job's new attempt is neither held by
`guard_read_cancel` as one being cancelled nor cancelled by `cancel_running_read`, before or
after the cancel's recorded bound, and those three functions stay untouched. The cost, each
paid here:

- every `_newest(..., RERUN)` that gives no `why` must still find the one rerun: the only
  one is in `head_state`, now `why=None` (the head's one rerun has no `why`); the batch's
  readers already ask `why=RED_WHY`;
- `rerun_over` read a cancel recorded done as one sign the one rerun was read past; after
  the ask clears it, the ask itself counts (two lines);
- ci_times reads `runs` of `rerun` events to mark a run's cached timings stale: listing the
  rerun run there is right, since its jobs changed.

A separate kind would have needed `read_cancel_records` changed, which another build owns.

## Readings the rule left open

A. Which jobs count (minor). The names `QueueCi.failures` uses: every job named in
   `read.workflows` when each workflow is read by its jobs, else every job of the runs.
   Inlined in `rerun_untried_jobs` (no new module-level function, to keep away from the
   function another build adds after `_read_differs`). A red job that gates nothing neither
   asks nor stops; in the cancel-trap test the ungated job ends cancelled by the lander and
   is passed over.
B. Cancelled is the conclusion `cancelled` alone (minor). Red is a completed job whose
   conclusion is not `success`, `skipped` or `neutral`; so `timed_out`, `failure`,
   `startup_failure`, `action_required` and the rest failed. A skipped job is not red here,
   even a named gate that `ci.reading` reads red when skipped: such a job neither asks nor
   stops an extra run, and the run stays red after the extra runs, so it ends on the red
   path. Forecloses nothing.
C. As specified: an ask's record keeps the conclusion of the attempt it follows, and the
   next decision for that job reads that conclusion as "its attempt before". Cancelled,
   cancelled, extra 1, cancelled, extra 2, then the red path; cancelled, failed, extra 1,
   anything red: the red path.
D. One at a time, only while `read.going` is empty; the whole check (every red gating job
   due) is made again on every pass before each ask, so once a job has had its tries and is
   red, nothing more is asked. The first due job in the host's job order is asked first.
E. `local_red` (the `ci.local` reading after its own rerun) is passed in from `red`: red
   means no extra run.
F. FAILURES recorded after the one rerun means the red path, and so does a one rerun that
   was refused (`code` not 0) or reran nothing. Also: a one rerun with no `before_jobs`, or
   none cancelled there, reads nothing and runs nothing.
G. A refusal is a record (`state` refused, host's `said`), said, not counted, and asked
   again on the next pass; at the job's second refusal the red path. An accepted ask whose
   new attempt (a start time unlike the recorded one) does not show in `ABSENT_S` after the
   ask: said once, red path (FAILURES is then recorded in the same pass, which keeps it
   there; the target records its red). A failed read of the jobs is said and waited out,
   as `rerun_cancelled_jobs` does; the rule sets no bound on reads that keep failing,
   the same as that function.
H. A job red after the rerun with no cancelled attempt before it (its first attempt
   skipped because a job it needs was cancelled, or a summary job that failed because of
   that job) stops the extra run, by the letter of the rule; no guess at `needs` was built.
   What a project with such a job sees: the batch takes the red path as it did before this
   change (rerun once, list failures, rank or halve): no worse than today, no better. To do
   better the lander would need the job graph: the jobs read gives none, so it would take
   reading `needs:` from the workflow file at the candidate, or a project setting naming
   which jobs follow which (`ci` could list them as it lists `stands_for`). Note GitHub's
   job rerun also reruns the job's dependents, so once the gate is known the summary job
   would be retried with it.

Other decisions:

- An ask whose job is no longer listed in the latest attempt counts as not yet shown, so it
  ends on the red path after `ABSENT_S` (minor).
- A job whose latest attempt has the same start time as its `before_jobs` entry has not
  been rerun at all and is read as having no attempt before (red path). A cancelled job
  carried by the failed-jobs rerun is retried by `rerun_cancelled_jobs` first, which still
  runs before the read's word is looked at; its job-specific rerun is that job's second
  attempt, so a red result there gets the rule (minor).
- Older landers: the batch's readers (`_newest(..., why=RED_WHY)`) pass the record over. An
  older lander reading the target's full run would take an untried record as its one rerun
  (its readers give no `why`): it has `runs` and `code` 0 and no `before_jobs`, so that
  lander waits for a pending read after it, or `ABSENT_S`, then reads green or red as
  before. It does not fail. Only a downgrade in the middle of an extra run meets this.

## For the merge with the builds that touch the same functions

- The build that changes `read_cancel_records`, `guard_read_cancel`,
  `cancel_running_read`: no shared lines. It must keep `read_cancel_records` forgetting
  a read's cancels at a `rerun` record of any `why` (in particular `why` `untried`); if it
  narrows that to the one rerun, the extra run's attempt is held and cancelled again, and
  `test_an_untried_jobs_rerun_is_asked_after_the_cancel_and_never_cancelled` fails. If it
  makes `rerun_over`'s done-cancel sign stricter, keep the two added `rerun_over` lines.
  Its new function after `_read_differs` does not meet this build (nothing added there).
- The held-group build: shared regions are the module docstring's **Read** (69-70) and
  **Red** (188-192) paragraphs, and `head_state` at its rerun line (3151, `why=None`) and
  after `rerun_over` (3174-3175). Keep both sides: `head_state` must find its one rerun
  with `why=None`, and the untried call stays right after `rerun_over` says True and before
  the RED `main_read`. `advance` is not changed here.
- The local-check build: if it moves or wraps the `rerun_over` check in `red`, keep the
  untried call right after it and before FAILURES, and keep passing `local_red` (a red
  `ci.local` after its own rerun means no extra run).

## Deploy steps

None: no setting, no config key, no store migration. The new record is appended to the
queue log like any `run` event; logs without it read as before.

## Owed (not runnable here)

- tests/test_queue_batch.py and tests/test_queue_main.py on Windows and macOS (nothing in
  the new tests depends on Linux: no paths, no processes, no sleeps).
- A real queue and a real GitHub run of the case.

## Sandbox notes for the lead

- 68 tests/test_rule.py failures, same ids as at the start commit (argparse in this
  sandbox).
- `moxi-dev check --only lint`: the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py.
- uv warns that `native-tls` is deprecated; harmless.

## Scan

See the final message for the scan's exit code (run after this report was committed).
