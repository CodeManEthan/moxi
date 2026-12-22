# Cloud report: the check after a verdict (launcher)

Start commit: `87d4d69cde5770602a1775846aa4f6ce2ec0c346` (branch
`claude/cloud-fd-b2-check-after-verdict`). Nothing of this stage was there at the start:
`queued_check` read only a `build`-step job's `done` end, once, at interface 4.

## What was built, file by file (packages/launcher)

- `src/moxi_launcher/queued_check.py`: `ROUNDS_INTERFACE` 12. `build_step` renamed
  `read_step`, reading the `build`, `verify-build` (new constant `VERIFY`) and `check`
  steps. One reading calls `check_due` once and decides, in `queue_store.check_decision`:
  the check job (once key `check-queued:ROUND:STAGE:TIP`), the early job (`--early`,
  only after a `build`-step job, on `check-waits-verdict` with `early` true, key
  `early-queued:ROUND:STAGE:TIP`), nothing with one reason, or a failed read (`no-rounds`,
  `rounds-refused`, `no-tip` where the tip's key is needed) that counts a try. Constants
  `READ_EVERY_S = 60`, `READ_TRIES = 10`, `UNREAD`, `NO_TIP`, `QUEUED_AT_TIP`,
  `CHECK_KEY`, `EARLY`, `WAITS_VERDICT`, `NOT_READY`. `JOB_AFTER` and the `--after` test in
  `_arranged` are gone (now `_checking`: an open job with the stage's `check` step).
  `is_tick_check` is true for the check job alone; new `is_early`. Urgent ended job: the
  added job gets `--first` and `urgent`. The failed-run notice names the job for any step
  but `build`. The part-5 notice (`notice:check-moved:ROUND:STAGE:TIP`) and the tenth-try
  notice (`notice:check-unread:SEQ`).
- `src/moxi_launcher/queue_store.py`: `CHECK_OWED_TRIES`, `CHECK_OWED_TRIED_AT`,
  `CHECK_OWED_KEYS`, `CHECK_KEY` (in `__all__`, sorted). `owed_checks` reads any ended job.
  `check_decision` reads any ended job carrying the mark; `decide` may return None (write
  nothing: tried less than 60 s ago, re-tested on the job read in the transaction) or
  `(None, None, ())` (failed read: tries + 1, time stamped, mark kept); a decision event
  with a once key also writes a `check-key` event under it, and a key already kept rolls
  the write back (private `_KeyKept`, read as "nothing written"). A decision clears the
  mark, the count and the time. Docstring sentence and `CHECK_OWED`'s comment updated.
- `src/moxi_launcher/tick.py`: docstring step 2, `after-failed` words, `tick()`'s
  `check_api` (interface 12), `_checks`' docstring; `settle` sets the mark through
  `read_step` and drops the count and time (3 lines became 5).
- `tests/test_queued_check.py`: `CheckDue` at interface 12 (`early` in every answer); a
  stateful stand-in `Stage` (tip, verdict tips, open finding, runs per tip; `check_due` in
  rounds' order; `ran` is what the early or check job's run does), a `World` driver
  (verifications end only through `World.verification_ends`), and the tests below.
- `README.md`: "A round's step" paragraph rewritten (now a short list and two
  paragraphs); step 1 of the tick; the `--after` row. `CHANGELOG.md`: one bullet first
  under "## Unreleased".

## Existing tests changed, and why

- `test_a_job_that_arranges_the_check_already_stands_the_tick_aside`: the `after` case now
  asserts the check job is queued (a job `--after` the build stands nothing aside;
  `job-after-build` is gone). Docstring says so.
- `test_a_build_jobs_other_steps_queue_none`: name and `def` line kept; the step is now
  `land`, since `verify-build` is read.
- `test_without_rounds_a_refusal_or_the_worktree_none_is_queued`: for `no-rounds` and
  `rounds-refused` the mark is now kept with one try and no event (`no-worktree` as before).
- `CheckDue` and the module docstring: interface 12, `early: False` in its answer.

## The ten orders and their tests (all in tests/test_queued_check.py)

| Order | Test |
|---|---|
| 1 early job first, then the verification | `test_order_early_job_ends_first_then_the_verification_queues_one_check` |
| 2 verification ends while the early job waits | `test_order_verification_ends_while_the_early_job_waits_then_its_end_queues_the_check` |
| 3 both ends read in one tick | `test_order_both_ends_read_in_one_tick_queue_one_check` |
| 4 early job fails | `test_order_early_job_fails_then_a_verification_after_the_build_queues_the_check` |
| 5 fix, fix job, second verification | `test_order_something_to_fix_a_fix_and_a_second_verification_queue_one_check_at_the_new_tip` |
| 6 removed or dead (8 cases; "verification dies" is the case with no C at all) | `test_order_a_job_removed_or_dead` |
| 7 the tick's process stops | `test_order_the_ticks_process_stops_and_the_next_tick_goes_on` |
| 8 rounds without interface 12 | `test_order_rounds_without_interface_12_queues_nothing_and_keeps_the_mark` |
| 9 tip moved past the verdict | `test_order_a_check_job_finds_the_tip_moved_past_the_verdict_and_the_lead_is_told_once` |
| 10 rounds raises or reads no tip | `test_order_rounds_raises_or_reads_no_tip_at_the_verifications_end` |

Each asserts the job counts and ends with five quiet ticks (`assert_quiet`).

## Orders of our own

| Order | Test |
|---|---|
| two `build`-step jobs at one tip (one early, one check) | `test_two_build_jobs_ending_at_one_tip_queue_one_early_job_and_one_check` |
| tip moves while the early job is open / while the check job is open | `test_a_tip_that_moves_while_a_queued_job_is_open` |
| verdict waited for, no early parts | `test_the_verdict_waited_for_with_no_early_parts_queues_no_early_job` |
| flow with no `verify-build` | `test_a_flow_with_no_verification_queues_the_check_at_the_builds_end` |
| project that doesn't wait | `test_a_project_that_does_not_wait_for_a_verdict_queues_the_check_at_the_builds_end` |
| no tip read | `test_no_tip_read_queues_nothing_and_keeps_no_key` |
| second verification at a dead check's tip | `test_a_second_verification_at_the_tip_of_a_dead_check_queues_none` |
| check-step job by hand / by a chain, open and ended | `test_a_check_step_job_queued_by_hand_or_a_chain_stands_aside_open_and_is_read_ended`, `test_a_check_step_job_that_ran_the_check_ends_with_none_queued` |
| every interleaving | `test_every_interleaving_of_the_ends_keeps_the_rule` (5 parametrized chunks by first event; 120 orders of early end / verification end / tip move / check end / tick, the ways each ends cycled across orders; after each event: at most one check job per tip, none at a tip with no verdict; then the open jobs end the same ways and a verification counts at the last tip: a check job queued there or a run there, and no ended job still owes a reading) |

Other new tests: the fault inside a reading (before the `check-key` event, before the
decision event); the 60 s pass-over, the stale copy inside `check_decision`, the clock set
back; the tenth try (notice to the lead where the reading named one: `no-tip`; to the
job's notify name where none did: `rounds-refused`); a refused reading cleared by a later
one; `settle` marks from no tries; a failed/removed check job read twice (one key, no
second check job); the part-5 notice for `check-waits-verdict` and `check-not-ready`, once
per tip, none for the early job's end or a removed check job; `--after` the early job held
on fail/removed and its failure notice's held-behind words; urgency (urgent build's early
job, urgent early job's check job, urgent verification's and urgent build's check job;
others not); the jobs' argv, id, folder, notify, chain, step, settings and both events'
details; the failed-run notice naming the check job.

Mutation check (by hand, reverted): with the tip-key test removed, or the open-check-step
test removed, the order and interleaving tests fail (6 and 4 failures).

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12)

- packages/launcher, whole suite, `-n 4`: 10579 passed, 2 skipped, 0 failed, 290.7 s.
- packages/launcher, `-m browser -n 2` (Playwright through a folder of symlinks naming
  build 1248 for the installed 1243): 320 passed, 1064 s.
- tests/test_queued_check.py five times under `-n 2`: 95 passed each time (32.0, 20.7,
  21.7, 21.0, 19.9 s). No test of this file waits on a process or a socket; the tick takes
  the queue's lock without waiting.
- `moxi-dev check --only lint`: launcher clean; fails only on the known deptry `_wmi`
  finding in packages/moxi-dev/tests/test_kit.py.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns,
  machine, times, reads pass), 414 s. A first run flagged one line of the new test
  (`renames`: a string `"folder"`); it now reads `queue.ONE_PER[1]`.

## A run as far as the sandbox goes

Fresh temporary HOME, MOXI_HOME and XDG folders, no harness started:
- only `XDG_STATE_HOME` set: `launcher.db` at `$XDG_STATE_HOME/moxi/launcher/launcher.db`;
- `MOXI_HOME` set: `$MOXI_HOME/state/launcher/launcher.db`;
- `modules.load("rounds", interface=12).ok` is True in this checkout (rounds offers 1-9,
  11, 12), and `queued_check.rounds_api()` returns the API;
- `moxi launcher queue tick` in that home: "the queue is off (queue.enabled): nothing
  launched", exit 0.

## Reasons, events and who is told

| Reason (on `check-not-queued`) | From | Told |
|---|---|---|
| `build-ended`, `check-passed-at-tip`, `check-in-line`, `check-step-owned` | rounds | nobody |
| `check-failed-at-tip` | rounds | the lead once per tip (`check-failed-at-tip` event + notice) |
| `check-waits-verdict`, `check-not-ready` | rounds | the lead once per tip when a non-early check-step job ended `done` (`notice:check-moved:...`) |
| `job-checks-stage`, `check-queued-at-tip`, `no-worktree` | queue | nobody |
| `no-rounds`, `rounds-refused`, `no-tip` | queue, failed read | nobody until the tenth try; then the lead the reading named, else the job's notify name (`notice:check-unread:SEQ`) |

Events on the ended job: `check-queued` (`{round, stage, tip, job}`, plus `early: true`
for the early job), or `check-not-queued` (`{round, stage, tip, reason, detail[, run]}`),
both under `check-after:SEQ`; `check-key` (`{round, stage, tip, job}`) under the tip's
key; `check-failed-at-tip`; `notice`. A failed read writes no event.

## Decisions (the brief's readings, and what was found)

1. `is_tick_check` is true for the check job alone (argv without `--early`); the early
   job holds jobs `--after` it like any job, and its failure notice says "Held behind it".
   Minor; matches the code.
2. Not due: rounds' own reason is written, also where the early job is not queued because
   a check-step job is open or its key is kept. Due: open check-step job, no tip, key,
   worktree, in that order; the same order for the early job. Minor.
3. `no-tip` is a failed read only for the check job, the early job and the part-5 notice.
   Minor.
4. The early job's `check-queued` carries `early: true`; its id is `<slug>-<stage>-early-<n>`
   through `queue.pulled_id`. Minor.
5. The part-5 notice is only for a `done` end of a non-early check-step job (an agent
   check-step job counts as not early). TIP in its text is shown as 12 characters, as the
   failed-run notice does; the once key holds the whole tip. Minor.
6. The failed-run notice keeps "its build ended" for a `build`-step job and names the job
   for any other, also at the check job's own end beside its failure notice. Minor.
7. `check_owed_tries` / `check_owed_tried_at` are not in `queue.NOT_COPIED` (queue.py
   untouched); `settle` drops both where it sets the mark. Minor.
8. A last-try time later than the reading's time is read and counts a try. Minor.
9. A tip's key lives as long as the ended job whose event holds it: the sweep of old jobs
   (`queue.keep_days`) takes it with the job. Left as is. Minor; after the sweep a later
   end at that tip could queue a check job there again (only once its old jobs are past
   `keep_days`).
10. `build_step` renamed `read_step` (queued_check.py and one line of tick.py).
11. Found: `check_decision` writes the decision event under `CHECK_AFTER`, so a second
    reading of the same ended job writes no second decision event (seen in the test of a
    check job read twice). The extra `follow` line for a failed read names the reason.
12. The once-key insert of `check-key` failing (it can't, the key is read in the same
    transaction) rolls the whole write back and leaves the job for the next tick; such a
    job would then be read at every tick (the try count is not raised, as the brief says
    "leave the job"). Minor.
13. A job carrying `CHECK_OWED` but no readable round step (can't be made through the
    queue) is read with an empty round, and rounds' refusal makes it a failed read, given
    up at the tenth try. Minor.

No restriction or lost capability beyond the brief. No read-API interface, store schema
step, setting or environment variable added. Nothing foreclosed.

## Deploy steps for the lead

None: no config, setting or store migration. Jobs that ended `done` under the older code
and still carry `check_owed` are read by the new code as before.

## Owed by the lead on Windows and macOS

tests/test_queued_check.py first, then tests/test_tick.py, tests/test_queue_store.py,
tests/test_command_queue.py, tests/test_round_step.py and tests/test_queue.py. Nothing in
the new tests depends on Linux (no paths but `tmp_path`, no processes, no sleeps).

## Three runs with agents (not run here)

Set up a scratch home at this commit (bash shown; on Windows use the same variables in
PowerShell):

```
export HOME=$(mktemp -d) MOXI_HOME=$HOME/.moxi XDG_STATE_HOME=$HOME/state \
  XDG_CONFIG_HOME=$HOME/config XDG_DATA_HOME=$HOME/data XDG_CACHE_HOME=$HOME/cache
# a small project with a git repo, registered with projects, whose rounds check table
# sets wait_for_verdict = true and names one early part:
#   [check]  wait_for_verdict = true   precheck_before_verdict = ["<one cheap part>"]
# open a round with one stage B1 and commission it (moxi rounds ...), then:
moxi config set launcher queue.notify_default you
```

Each job below is an agent job whose brief runs one command and stops; step the queue by
hand with `moxi launcher queue tick`, and read a job with
`moxi launcher queue show JOB --json`.

1. Early job first. `moxi launcher queue add --round <project>/<slug> --stage B1 --step build --brief
   commit-a-line.md` (brief: commit one line on the stage branch and stop). Tick until it
   ends `done`, tick once: its `check-queued` names the early job, whose argv ends
   `--if-due --early`. Tick until the early job ends; its `check-not-queued` reads
   `check-waits-verdict`; five more ticks add nothing (`queue list`). Queue `--step
   verify-build` with a brief that records a publishable verdict; when it ends, tick: its
   `check-queued` names the check job; tick until it passes; its own
   `check-not-queued` reads `check-passed-at-tip`. Yes if exactly one job ran `--if-due`
   without `--early` for that tip.
2. Something to fix. As 1 to the early job's end; a verification that records something
   to fix: its event reads `check-not-ready`; a `--step build` fix job that commits: its
   event reads `check-not-ready`; a second verification that records a publishable verdict
   at the new tip: its `check-queued` names a check job at the new tip, and none was queued
   at the old one. Yes if exactly one check job exists for that build.
3. The verification ends while the early job waits. Hold the early job
   (`moxi launcher queue hold JOB`) right after it is queued; run a publishable
   verification; tick: its event reads `job-checks-stage`; release the early job, tick
   until it ends; its `check-queued` names the check job. Yes if exactly one check job.

## Scan

`moxi publishing scan --ci --rev HEAD --from 87d4d69cde5770602a1775846aa4f6ce2ec0c346 .`:
exit 0, no hits (it prints nothing but uv's build lines when clean). A first run over an
earlier draft of this report hit `round-pointer` on the round argument of a command, written as a bare project and
slug pair; the
command now reads `--round <project>/<slug>`. My own read of `git diff` found no home
path, machine name, user name, token or key.

## Before the local checks

- Other open builds touch the same spots of tick.py (`settle` near the mark) and
  test_queued_check.py (imports): this build changes the `settle` lines that set the mark
  (3 lines to 5) and adds `itertools` and `SimpleNamespace` imports.
- Verifications in the new tests end only through `World.verification_ends`.
