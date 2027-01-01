# B1 build report: a Windows job's end waits until its processes are gone

Branch `claude/cloud-build-wje-b1`, base 601cb5061fb12a533e06b38cbb5101e5c1046ca4. Built in a
Linux cloud sandbox with no Windows or macOS machine: every Windows run is owed below.

## S1: the core's Windows job ends its processes and waits until they are gone

Commits 4f2f5a441 (the slice) and 317754bdd (a fix of the slice found while reading it again
against the Windows documentation, before S2: a `JobObjectBasicProcessIdList` answer that
succeeds with fewer ids than the job holds is read again with more room, as well as one that
fails with ERROR_MORE_DATA).

What it built, in packages/moxi:

- `_win.Job.end(timeout_s, exit_code=1) -> JobEnd`. It reads the job's process id list
  (`Job.pids()`, `JobObjectBasicProcessIdList`), opens a wait handle on each pid
  (`wait_handle`, then `IsProcessInJob`, so a pid given again to a process outside the job
  counts as gone), reads the list again until it shows nothing not seen, within the bound,
  terminates the job, reads the list once more, and waits on every handle within what is
  left of the bound. A pid gone before it is opened counts as gone; one that may not be
  opened is in `JobEnd.unopened`, not taken for gone; a list that can't be read is
  `JobEnd.error`, and what was found by then is still terminated and waited for; a failed
  terminate raises `OSError`; a wait that fails names its process in `left`. Every handle is
  closed in a `finally`. `JobEnd` is a tuple `(left, unopened, error)` with a `gone` property.
  A closed job ends nothing.
- The decisions live in `_win._end_listed(calls, timeout_s, exit_code)`; the Windows calls
  in `_win._JobCalls`. Off Windows the stand-in tests drive `_end_listed` itself.
- `proc._await_job_empty` is replaced by `proc._end_job_and_wait(job, grace_s)`, which calls
  `job.end(grace_s)` and logs today's warnings: "could not read how many processes a run's
  job still holds: %s" for a list that can't be read, "a run's job still holds %d running
  process(es) %.1f s after it was terminated" with the count of those not gone, and a new
  one for processes this account may not open. `_end_run` (end_leftovers: normal end,
  timeout, an exception) calls it in place of `terminate()` plus the old wait.
  `_JOB_POLL_S` is gone. The bounds are today's (`grace_s`, `KILL_GRACE` when None).
- `_pty._end_job` (a terminal run on Windows) ends the job through
  `proc._end_job_and_wait` when `end_leftovers`, and only terminates it otherwise, as today.
  Its normal path used to terminate the job first without a wait and wait only in the
  `finally`, which then found nothing to hold; it now ends and waits once on the normal path
  and the `finally` ends only when the normal path did not.
- `Job.running()` stays; its docstring says it is the job's `ActiveProcesses` and says
  nothing of the end after a terminate. The module and class docstrings name `end` and
  `pids`; `run`'s docstring says the wait is on a handle per process.
- The one changelog sentence, at the end of the 0.1.17 bullet on detached console programs.
- `.refs-allow` gains `JobObjectBasicProcessIdList` for `_win.py`.

Tests (packages/moxi/tests):

- New file test_win_job_end.py, every system, stand-in calls: 16 tests, red without the code
  (no `_end_listed`) and green with it: held before the terminate and waited after; an
  empty job; a process that joins while the list is read; one listed only after the
  terminate; a list that keeps growing read only within the bound; processes not gone at
  the bound named, each wait within it; a bound already passed still looks once; a pid gone
  before it is opened; one that may not be opened; a list that can't be read; one that
  fails after a first read; a failed terminate with every handle closed; a failed wait; an
  interrupt while waiting with every handle closed; the exit code; a closed job.
- test_proc_run_end.py: the stand-in job of the older rows now drives `_end_listed` and
  lists nothing once terminated, so code that terminates before it lists waits on nothing
  and is red. Rows, all red at the base and green at the tip (the base run with the new
  tests: 24 failed of these, the 16 above included):
  test_on_windows_the_end_waits_for_each_process_the_terminated_job_held,
  test_on_windows_an_empty_job_is_waited_on_not_at_all,
  test_on_windows_processes_not_gone_at_the_grace_are_logged_with_their_count,
  test_on_windows_a_list_that_cannot_be_read_is_logged_and_not_waited_on,
  test_on_windows_a_process_that_may_not_be_opened_is_logged,
  test_on_windows_a_terminal_end_waits_for_each_process_the_job_held,
  test_on_windows_a_terminal_end_waits_once_for_a_process_that_stays,
  test_on_windows_an_interrupt_in_a_terminal_end_wait_is_raised_without_another.
  test_on_windows_a_terminal_end_without_end_leftovers_waits_on_nothing is green at both.
- Real Windows processes, marked `WINDOWS` as the file marks its own (skipped here):
  test_on_windows_end_leftovers_returns_only_once_the_leftover_is_gone (a wait handle on the
  leftover taken in `on_start`, looked at with a 0 ms wait the moment `run` returns),
  test_on_windows_a_leftover_not_gone_within_the_grace_is_logged (the bound: grace 0 and a
  600 MiB leftover; still running at the return means the warning names it),
  test_on_windows_a_process_started_as_the_run_ends_is_gone_when_it_returns (the late
  joiner: a first process that starts children without pause until the deadline; each pid
  it wrote that started before the return is gone), and
  test_on_windows_a_run_that_leaves_nothing_waits_on_nothing, which replaces
  test_on_windows_a_run_that_leaves_nothing_looks_at_its_job_once (it counted
  `Job.running` reads, which the end no longer makes).
- test_win.py, marked `WINDOWS`: test_pids_lists_the_processes_the_job_holds,
  test_end_returns_once_every_process_of_the_job_is_gone (handles on child and grandchild
  signalled at once, exit code 7), test_end_on_an_empty_job_returns_gone.

Runs (Linux, -n 2): the touched files, 78 passed, 46 skipped; the moxi suite whole at the
slice, 12 failed, 8213 passed, 220 skipped. The 12 are red at the base in the same detached
run (test_install_person.py, 10, and test_terminal_walk.py, 2: 12 failed, 471 passed at the
base); they need a person at a terminal, which this sandbox's detached run does not give,
and are not this build's. Names, refs, ruff, pronouns, machine, times and starts steps
clean on both packages.

What S2 must know: `Job.end` is duck-typed by turns (`end` and `terminate` on the
lifeline); `JobEnd` is `left`, `unopened`, `error`.

## S2: turns' `_end_job` uses the core's way

Commit fa8f5a64d.

- `opencode_server._end_job` calls `job.end(GONE_WAIT)` in place of terminate and polling
  `running()`. A list error (`JobEnd.error`, or `OSError`/`ValueError` raised) logs
  today's "could not read whether the last opencode server (pid %s) and what it started
  are gone: %s"; processes left or unopened log today's "... was not gone within %gs; the
  next one starts all the same". The job is closed in the `finally` on every path, then
  `proc` is waited for within what is left of `GONE_WAIT`, as before. `_is_job` looks for
  `end` and `terminate`. `_GONE_POLL_S` is gone. Without `wait`, and on Linux and macOS
  (a watchdog, not a job), nothing changes. The module docstring says the new wait.
- turns' changelog is left as the scope says.

Tests (packages/turns/tests/test_opencode_server.py):

- The stand-in `_Job` answers `end` (a namespace with `left`, `unopened`, `error`, as the
  core's `JobEnd`; turns' contract test refuses an import of `moxi._win` in its tests).
  test_a_job_whose_processes_are_gone_ends_the_wait_and_is_closed,
  test_a_job_whose_processes_are_not_gone_at_the_bound_is_logged_and_closed,
  test_a_process_of_the_job_that_may_not_be_opened_counts_as_not_gone,
  test_a_job_that_cant_be_asked_is_closed_all_the_same[raised] and [said]: 5 red at the
  base, green at the tip. They replace
  test_a_job_that_never_empties_ends_the_wait_at_the_bound_and_is_closed and the older
  form of test_a_job_that_cant_be_asked_is_closed_all_the_same.
- `_HeldEnd` (test_a_stop_that_waits_returns_once_a_slow_end_is_done) holds `end` back too,
  so on Windows the slow end is still slow.
- New, Windows only (skipif os.name != "nt", as the file's own Windows split):
  test_on_windows_a_stop_that_waits_returns_with_the_server_already_gone. It takes a
  SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION handle on the server (ctypes, in the
  test: OpenProcess(DWORD, BOOL, DWORD) -> HANDLE, WaitForSingleObject(HANDLE, DWORD) ->
  DWORD, CloseHandle once), kills the wrapper so only the job ends the server, stops with
  wait, and looks with a 0 ms wait. Red at the base on a quick idle Windows machine, by
  the measured gap.
- The older test_a_wrapper_killed_alone_leaves_a_server_its_stop_still_ends is unchanged.

Runs: a first whole turns suite with the S2 tests as first written, 2 failed, 8261 passed,
46 skipped: test_contract.py::test_the_repo_keeps_the_module_contract and
test_page.py::test_turns_works_without_the_ui refused the tests' import of `moxi._win`
(turns' tests may not import a private core name); the stand-ins and the Windows test were
rewritten without it before the commit. Then test_opencode_server.py, test_contract.py,
test_page.py and test_opencode_host.py together: 390 passed, 1 skipped.

## S3: the three test faults, a commit each

- 8b6a5281e, test_units_launchd.py (launchd-linger-test-waits-less-than-its-looks-on-a-slow-mac):
  the `mac` fixture no longer cuts `UNLOADED_WAIT_S`; a fixture `never_goes` cuts it to
  `NEVER_GOES_WAIT_S` (0.3 s) and is taken by the four tests whose label never goes and
  whose lines name 0.3 s. No test reached the 5 s bound here (the slowest call 0.91 s).
  By reading, not reproduced, as the entry says.
- bdceb5141, fake_launchctl.py (fake-launchctl-read-has-no-retry-on-windows): both reads of
  the state file (`SharedLaunchctl.read` and the bootstrap's look at `hold`) go through
  `files.windows_retry`. Its writes already went through `files.update`.
  test_units_launchd.py and test_units_load_again.py: 170 passed, 8 skipped.
- 2af732e84, test_opencode_host.py (opencode-host-test-kills-a-server-not-yet-made): the
  kill waits on a gate that says when the first session was asked for, in place of a 1 s
  timer; the thread is joined. Five runs under -n 2: 5 passed.

None needed shipped code.

## Decisions the scope did not make

1. `Job.end` reads the list once more after the terminate (light: a process started
   between the last read and the terminate is waited for too; forecloses nothing).
2. A pid opened is checked with `IsProcessInJob`; one that is no longer in the job counts as
   gone (light: guards a pid given again; forecloses nothing).
3. A wait that fails names its process in `left` and the first error in `error` (light).
4. A process that may not be opened: the core logs a new warning line for it; turns logs
   its "was not gone" line (light; the scope asked that it be said, not which words).
5. The terminal run's normal path now ends and waits once, and its `finally` ends only
   when that did not happen: needed, as the old first terminate left the `finally`'s wait
   nothing to hold (light).
6. `proc._await_job_empty` is renamed `_end_job_and_wait`, as it now terminates as well
   (private; light).
7. The real Windows test of the bound cannot make a process that outlives a terminate, so it
   proves "gone or named in the warning" with grace 0 and a 600 MiB leftover; the bound's
   own decision is proved by the stand-in rows (medium: on Windows it is red at the base only
   when the leftover is still running at the return, which the measurement makes likely).
8. The new real tests of `Job.end` and `Job.pids` in test_win.py are red at the base by the
   method's absence, not by the gap; the gap's red tests are the proc and turns ones.
9. The core's floor: turns asks for `moxi>=0.1.17,<0.2`. 0.1.17 is dated but untagged and
   this build adds `Job.end` to it, so the floor holds if 0.1.17 is released from a tree
   with this build; a 0.1.17 cut without it would not have what S2 uses. No floor changed.
10. small-fixes.md holds a fourth entry, invocations-life-test-sleeps-inside-a-fifth-of-a-second,
    added by the lead and marked "not on the small-fix list". The scope's point 5 and the
    brief's S3 name three: it is not built, and is under left.

Other places in the two packages that take `Job.running()` reading 0 for "gone": none. The
only readers were `proc._await_job_empty` and `opencode_server._end_job`, both built here.
`proc._end_timed_out`, `_end_left` and `_kill_now` terminate a job without claiming a wait,
and the memory limit's thread terminates the job on its message; none of them waits.

No switch, no setting, no deploy step.

## Runs at the tip (2af732e84)

- packages/moxi whole, -n 2: 12 failed, 8213 passed, 220 skipped. The same 12 as at the
  base, red there too (test_install_person.py, 10; test_terminal_walk.py, 2).
- packages/turns whole, -n 2: 8262 passed, 46 skipped.
- `moxi-dev check --static`: exit 0 (refs, names, ruff, release, pronouns, machine, times,
  reads, starts pass). `moxi-dev check --only lint packages/moxi packages/turns`: exit 0.
- Five times each under -n 2: test_win_job_end.py with test_proc_run_end.py, 55 passed,
  10 skipped each time; test_opencode_server.py, 18 passed, 1 skipped each time;
  the changed test of test_opencode_host.py, 5 passed.
- No browser test run: no page is touched.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the checkout; 842M, 40039 files; its clone
  time can't be told (it was there at the first command). Read: cloud-prompt-b1.md,
  brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, gap-probe.py,
  gap-probe-output.md, small-fixes.md, lead-notes.md, round-note.md, slices-b1.txt. Not
  read: queue-wje-b1-vb1.md (the verifier's). Sent to and not there: none needed; the scope
  names designs/opencode-stop-waits-windows/b1-runs/gap-probe-mini2.log, whose output is
  in gap-probe-output.md here.
- Not done here that the lead's computer does: the moxi rounds commands (claim, next,
  check, merge-target, finish); the Windows and macOS machines; the commit step's moxi repo
  rules and its Commit-Check trailer; the commit and module-shaping skills (CONTRIBUTING.md
  read in their place: names with units, keyword bools, docstrings that say what the code
  does now, `.refs-allow` for an outside name).
- Installed or worked around: uv's native TLS, the checker user, uv on PATH, the CA bundle,
  tini (about 1 min together); `uv run` re-syncs the workspace each call (a few seconds);
  a long run goes detached past the 10-minute foreground limit. A first baseline was taken
  while the tree was being edited: its turns half was stopped and not used; base reds were
  read again by stashing the sources.
- Times (UTC): first command 22:56:20; last push at the report's push, about 00:17. Test and check runs: about
  65 of the 81 minutes, most of it with other work beside it.
- Tokens, taken 00:15:22 UTC from this session's transcript, once per message id: input
  232, cache read 20,179,182, cache creation 197,181, output 73,730; 122 requests.

## Hand-in

state: done
left: the fourth entry of small-fixes.md, invocations-life-test-sleeps-inside-a-fifth-of-a-second (packages/turns/tests/test_invocations.py), which the scope's three do not name
owed:
- Windows, the new tests against today's code. From the tip, take the sources back to the base and keep the tests: `git checkout 601cb5061fb12a533e06b38cbb5101e5c1046ca4 -- packages/moxi/src/moxi/_win.py packages/moxi/src/moxi/proc.py packages/moxi/src/moxi/_pty.py packages/turns/src/moxi_turns/opencode_server.py`, then `uv run --locked python -m pytest packages/moxi/tests/test_proc_run_end.py packages/moxi/tests/test_win.py packages/moxi/tests/test_win_job_end.py -n 2 -q -p no:cacheprovider` and `uv run --locked python -m pytest packages/turns/tests/test_opencode_server.py -n 2 -q -p no:cacheprovider`. Must be red: test_proc_run_end.py::test_on_windows_end_leftovers_returns_only_once_the_leftover_is_gone, ::test_on_windows_a_leftover_not_gone_within_the_grace_is_logged, ::test_on_windows_a_process_started_as_the_run_ends_is_gone_when_it_returns (red by the gap, the last two as the measurement makes likely), ::test_on_windows_a_run_that_leaves_nothing_waits_on_nothing, the eight stand-in rows named under S1, every test of test_win_job_end.py, test_win.py::test_pids_lists_the_processes_the_job_holds, ::test_end_returns_once_every_process_of_the_job_is_gone, ::test_end_on_an_empty_job_returns_gone (by the method's absence), test_opencode_server.py::test_on_windows_a_stop_that_waits_returns_with_the_server_already_gone (by the gap) and its five stand-in rows named under S2. Then `git checkout HEAD -- packages/moxi/src packages/turns/src`.
- Windows, the same two commands at the tip: all green.
- Windows, ten times in a row at the tip, one package per run: `for ($i = 1; $i -le 10; $i++) { uv run --locked python -m pytest packages/turns/tests/test_opencode_server.py -n 2 -q -p no:cacheprovider; if ($LASTEXITCODE) { "turns run $i red"; break } }` and `for ($i = 1; $i -le 10; $i++) { uv run --locked python -m pytest packages/moxi/tests/test_win.py packages/moxi/tests/test_win_job_end.py packages/moxi/tests/test_proc_run_end.py packages/moxi/tests/test_proc.py packages/moxi/tests/test_proc_terminal.py packages/moxi/tests/test_proc_detached_windows.py -n 2 -q -p no:cacheprovider; if ($LASTEXITCODE) { "moxi run $i red"; break } }`
- Windows, the same two runs once each under 12 busy loops: `$py = uv run --locked python -c "import sys; print(sys.executable)"; $busy = 1..12 | ForEach-Object { Start-Process -PassThru -NoNewWindow $py -ArgumentList '-c', 'while True: pass' }; try { uv run --locked python -m pytest packages/turns/tests/test_opencode_server.py -n 2 -q -p no:cacheprovider; uv run --locked python -m pytest packages/moxi/tests/test_win.py packages/moxi/tests/test_win_job_end.py packages/moxi/tests/test_proc_run_end.py packages/moxi/tests/test_proc.py packages/moxi/tests/test_proc_terminal.py packages/moxi/tests/test_proc_detached_windows.py -n 2 -q -p no:cacheprovider } finally { $busy | Stop-Process -Force }`
- Windows, five times under -n 2 the new tests that wait on a process: `uv run --locked python -m pytest packages/moxi/tests/test_proc_run_end.py packages/moxi/tests/test_win.py -k "end_leftovers_returns_only_once or not_gone_within_the_grace or started_as_the_run_ends or leaves_nothing_waits or pids_lists or end_returns_once or end_on_an_empty" -n 2 -q -p no:cacheprovider` and `uv run --locked python -m pytest packages/turns/tests/test_opencode_server.py -k "already_gone or slow_end" -n 2 -q -p no:cacheprovider`
- macOS: `uv run --locked python -m pytest packages/moxi/tests/test_units_launchd.py -n 2 -q -p no:cacheprovider`, five times
- the scoped check of the tip (`moxi rounds check` from the lead's computer) and the round's own records: no rounds command was run here

The build is done and pushed; every Windows proof of it is owed, because this sandbox has no
Windows machine. The decisions that matter are 7 to 10 above: the floor holds only if 0.1.17
goes out with this build, and the fourth small fix is left.
