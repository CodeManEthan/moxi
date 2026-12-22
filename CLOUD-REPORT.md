effort: medium

# Report: a big run's jobs and failed logs read in smaller asks

Start commit: 521877ea56c48fec7ef0985555e4f3dfd814d24e. Branch: claude/cloud-brr-b1-big-run-reads.
The start commit had none of this: `PAGE_SIZE` was 100 with no retry, and both
`QueueCi.failures` and system_check's `_log_failed` read `gh run view RUN --log-failed`.

## What was built, file by file

- `tools/ci/every_part.py`: `PAGE_SIZE` 50, with a comment on why not 100. `tried(page)`
  wraps the page read: a failure of HTTP 500–599, `OSError` (connection refused/reset,
  `URLError`, time-out), `http.client.HTTPException` (`IncompleteRead`, a dropped
  answer) or `ValueError` (an answer that isn't JSON) is asked for again. Any other
  HTTP status (4xx) is raised at once. Named constants: `TRIES = 3`,
  `REQUEST_TIMEOUT_S = 30`, `FIRST_PAUSE_S = 5`, doubling (5 s, then 10 s). Each failed
  try prints one line: `every part: page N of the run's jobs failed (...); asking again in S s`.
  The last failure still prints `every part: can't read the run's jobs (...)` and
  exits 1. `main` now also catches `http.client.HTTPException`: an `IncompleteRead`
  isn't an `OSError`, so before this a cut-short answer ended in a traceback. The pause
  is the module attribute `pause` (`time.sleep`), which tests replace.
  **Worst case:** one page with every try timing out takes 3 × 30 + 5 + 10 = 105 s. A
  run of up to 100 jobs (two pages), both at their worst, takes 210 s (3.5 min). The
  job's limit is `timeout-minutes: 10`. A test pins two worst-case pages to at most half
  that limit.
- `packages/rounds/src/moxi_rounds/failures.py`: added `failed_of(jobs, names)`, which
  returns the failed job mappings themselves; `failed_jobs` is now its names. Added
  `tests_of_job_log(text)`: the `FAILED <path>::<test>` lines of one raw job log, from
  any step and after the time stamp, colour codes left out. The module docstring was
  updated to match.
- `packages/rounds/src/moxi_rounds/queue_ci.py`: the one shared function is
  `failed_tests(found, run, jobs, *, cwd, timeout_s, clock=time.monotonic)`. It reads
  each failed job's log by its `databaseId` through `ci.PICK_LOG` and
  `ci.gh_api_argv(…, gh_repo slug)`, so a host in the slug becomes `--hostname`. Logs
  are read one after another under one deadline for the whole run. When that deadline
  is spent, or a read runs out, it raises `RanOut`. Tests are filed under each job's
  name, and jobs that share a name share one entry. A 404 (`HTTP 404` in gh's output)
  for a `startup_failure` job counts as failed with no test named. Any other failure is
  `ci.ReadFailed(argv, "exited N: <gh's last line>", said=<whole output>)`, so
  `is_server_error` works as before. If any failed job lacks a `databaseId`, the run is
  read once by `LOG_FAILED` (`gh run view RUN --log-failed --repo …`) as today, under
  the same bound. `QueueCi.failures` uses it with `failed_of(jobs, names)`. The module
  docstring was updated.
- `packages/rounds/src/moxi_rounds/system_check.py`: `_log_failed` is replaced by
  `_failed_tests`, which calls `queue_ci.failed_tests` for the failed jobs of the red
  systems only. Each run's logs are read in one call, and a job held by two systems is
  read once. The reference run's logs are read for the compared systems' failed jobs
  only. `_failures` takes the tests mapping. The docstring was updated.
- `packages/rounds/src/moxi_rounds/ci.py`: `PICK_LOG`'s comment now also names its
  second reader. Its name is kept (see decisions).
- `packages/rounds/README.md`: the target-systems paragraph near line 762 now describes
  the read. `packages/rounds/CHANGELOG.md` has one bullet at the top of Unreleased.

## Tests added and what each proves

packages/moxi-dev/tests/test_ci_every_part.py. The stand-in of GitHub now takes
`faults` (an HTTP status, or `drop` for half an answer and a closed connection), reads
`per_page`, and records the pauses without sleeping (the `github` context manager).
- `test_the_program_asks_for_50_jobs_a_page_and_reads_90_in_two_pages`: asks for
  `per_page=50`, reads 90 jobs in pages 1 and 2, and makes no pause.
- `test_a_server_error_or_a_dropped_answer_is_asked_for_again[502|drop]`: a 502, or a
  connection dropped mid-answer, then an answer, passes after three requests. The test
  checks one pause of `FIRST_PAUSE_S` and the one stderr line.
- `test_a_server_error_at_every_try_fails_after_the_tries_with_today_s_text`: exactly
  `TRIES` requests are made, with pauses 5 and 10. The last line is
  `every part: can't read the run's jobs (HTTP Error 502: Bad Gateway)` and the exit is 1.
- `test_a_client_error_fails_after_one_request[404|401]`: one request, no pause, exit 1.
- `test_a_time_out_and_an_answer_that_is_not_json_are_asked_for_again`: both are asked
  again, with the pauses the constants give.
- `test_every_try_timing_out_stays_well_inside_the_job_s_limit`: reads
  `timeout-minutes` from both workflows' `browser-every-part` job.

packages/rounds/tests/test_failures.py. A gh stand-in on PATH serves the jobs page, the
job logs by id (404 for unknown ids) and `--log-failed`, and records every call.
- `test_two_failed_jobs_and_a_green_one_read_exactly_the_two_logs_by_id`: exactly two
  `gh api --allow-escape-sequences repos/owner/name/actions/jobs/{11,12}/logs` calls
  are made, with no `--log-failed`. Each failure is filed under its own job, through
  colour codes, a time stamp before `FAILED`, other steps' lines and a repeated line.
- `test_the_logs_are_read_from_the_settings_host`: `git.example/owner/name` becomes
  `--hostname git.example` and `repos/owner/name/...`.
- `test_a_run_with_a_failed_job_without_an_id_reads_the_run_s_failed_log`: a job with
  no id makes the run use `gh run view 7 --log-failed --repo owner/name` only.
- `test_two_failed_jobs_of_one_name_read_as_the_run_s_failed_log_reads_them`: gives the
  same failures as `of_run` over today's `tests_of_log` of the same lines.
- `test_a_log_that_names_no_test_gives_the_job_alone`.
- `test_a_server_error_on_one_log_is_a_failed_read_that_names_it`: a `ReadFailed`, not
  `RanOut`, with `is_server_error` true, naming job 12's argv.
- `test_a_log_the_host_lacks_is_no_test_named_only_for_a_startup_failure[startup_failure|failure]`:
  the first gives the job alone; the second gives `ReadFailed`
  `exited 1: gh: Not Found (HTTP 404)` that is not a server error.
- `test_a_log_that_gives_no_answer_runs_out`: `RanOut` (a `ReadFailed`).
- `test_a_run_s_logs_share_one_bound`: with a stand-in clock (each read takes 40 s of a
  100 s bound), the reads get 100, 60 and 20 s. The fourth log is never started and
  raises `RanOut`. No real wait.

packages/rounds/tests/test_system_check.py. The `Fake` gh gained an `api …/logs` branch
(404 when it has no log) and `job_log()`.
- `test_only_the_red_system_s_failed_jobs_logs_are_read_by_their_ids`: macos is read
  while windows also has a failed job. Only job 51 (macos, failed) and reference job
  302 (macos, failed) are read, with no `--log-failed`, and the own failure is right.
- `test_a_red_system_s_job_whose_log_the_host_lacks_is_a_failed_read`: a `failure` job
  with no log gives `ReadFailed` naming the job's argv.

## Existing tests changed (only where the read they stand in for changed)

- `packages/rounds/tests/test_queue_carry.py::test_a_rerun_a_failure_log_and_a_removal_take_the_bound_they_are_given`:
  its stand-in replaced `failing.failed_jobs`, and `QueueCi.failures` now calls
  `failing.failed_of`. The stand-in now replaces `failed_of`. Its jobs have no id, so it
  still tests `--log-failed` and the same bounds.
- `packages/moxi-dev/tests/test_ci_every_part.py::test_every_page_of_the_list_is_read`:
  the expected page numbers are now computed from `PAGE_SIZE` (230 jobs is 5 pages at
  50). `test_the_program_reads_the_run_s_latest_jobs_with_its_token` was moved onto the
  shared `github` stand-in; what it asserts is unchanged.
- Unchanged and still true: test_failures.py's `--log-failed` stand-ins, all of
  test_system_check.py's `fake.log` tests, and test_queue_batch.py's `RanOut` and
  `ReadFailed` stand-ins. Their jobs carry no `id`/`databaseId`, so they still exercise
  the `--log-failed` path.

## Suites run (as an ordinary user, umask 022, UV_PYTHON=3.12, Python 3.12.3)

- packages/moxi-dev, whole: 2777 passed, 17 skipped, 0 failed, 139 s (-n 4).
- packages/rounds, whole: 9361 passed, 68 failed, 5 skipped, 816 s (-n 4). All 68
  failures are in tests/test_rule.py (`moxi rounds: error: unrecognized arguments: Q1`,
  an argparse parse of the rule verb). The same 68 fail at the start commit with this
  change stashed (68 failed, 99 passed), so they belong to this sandbox's Python 3.12.3
  argparse or predate the change. No file this build touches is involved.
- Five runs under -n 2 of the tests that use a socket, a process or a clock:
  - test_ci_every_part.py: 23 passed each time, in 2.78, 3.08, 21.52, 2.94 and 2.90 s.
    Six more runs with `--durations` took 2.65–2.85 s, with the slowest test at 0.51 s
    (the stand-in server's shutdown poll). The single 21.5 s run did not reproduce; I
    put it down to load in the sandbox.
  - rounds' new log tests (test_failures.py and test_system_check.py, `-k`): 33 passed
    each time, in 3.0–3.9 s.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads all pass). I ran it before the commit, then
  again on the committed tree; the second run's result is under "Scan and checks" below.
- `uv run --locked moxi-dev check --only lint`: exit 1. Its only finding is the known
  deptry `_wmi` DEP001 in packages/moxi-dev/tests/test_kit.py:936, which is not from
  this build. Every other lint step of every package passes.

## Decisions (where the design was open)

- Following the given readings: `ACTIVE_RUNS` and `RUNNERS` (100 a page) stay. They page
  runs and runners, not jobs (checked in queue_ci.py). `gh run list … --limit 100` stays
  (`ci.STATUS`). Logs are read one after another. There is no new setting, interface
  number, store number or version. None of these turned out wrong against the code.
- `failed_tests` lives in `queue_ci`, minor. `RanOut`, `_said`, `LOG_FAILED` and
  `gh_repo` are there, and system_check already imported from queue_ci. It forecloses
  nothing.
- New public names, minor: `queue_ci.failed_tests`, `failures.failed_of` and
  `failures.tests_of_job_log`. Each was added to its module's `__all__` in sorted
  place. No test pins these `__all__` lists.
- `PICK_LOG` keeps its name, minor. It is still the command that prints a job's log by
  id, and it is still read for the pick job, so the name isn't false; the comment now
  names the second reader. A rename would need `renames.tsv` and every reader, which
  isn't worth it for an urgent fix.
- A failed log read's `why` is now `exited N: <gh's last line>`, minor. Before, queue_ci
  gave `exited N`; system_check already gave the tail. `said` still holds the whole
  output, so `is_server_error` is unchanged. Nothing in the code matches on `why`.
- system_check, minor: a log read that runs out now raises `RanOut` (a `ci.ReadFailed`)
  saying it gave no answer, where before it was a plain `ReadFailed` saying "ran past
  its limit". `ci.status_timeout_s` now bounds each run's failed logs together, where
  before it bounded each `--log-failed` command alone.
- A 404 is detected by `HTTP 404` in gh's output (gh prints `gh: Not Found (HTTP 404)`),
  minor.
- Two failed jobs of one name give the same result as today: their tests are merged
  under the name, and `of_run` repeats them for each job of that name. There is a test
  of this.
- A whole job log versus the failed step's alone: I looked for a step that can print
  `FAILED <path>::<test>` in a job that then fails for another reason. ci.yml's header
  says no job carries `continue-on-error`, and grep finds none in ci.yml, queue.yml or
  check.yml. The steps after each test step are `if: failure()` uploads only. In this
  repository a `FAILED` line always comes from the step that fails, so both reads name
  the same tests. In another project, a passing step that prints `FAILED` (a rerun
  plugin, `continue-on-error`) would now have those tests named too. That only applies
  to jobs that failed anyway, and it forecloses nothing.

## Deploy steps

None: no config, setting, store or migration.

## For the lead before the local checks

- The test_rule.py failures above are this sandbox's: they fail at the start commit too.
- The lint step's only failure is the known `_wmi` deptry finding.
- The build commit's message ends with `[skip ci]`, as asked.

## Scan and checks

- `moxi-dev check --static` on the committed build (5b1057dfd): exit 0, every step pass,
  396.6 s.
- `uv run --locked moxi publishing scan --ci --rev HEAD --from 521877ea56c48fec7ef0985555e4f3dfd814d24e .`
  over both commits and the tree: exit 0, no output (no finding). It was run again after
  this section was added: exit 0.
- My own read of `git diff 521877ea5..HEAD`: no home path, machine name, user name,
  token or key (the only `token` is the stand-in's literal `a-token`).
