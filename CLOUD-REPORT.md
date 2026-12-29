# B1 build of the small fixes: five fixes of moxi and launcher

The build's branch is `claude/cloud-build-fxm1-b1`. It starts at the base 5de951b9426803350347e05169db523fd9cf1114 and has one commit for each fix that was made, and then this report. Every commit message ends in `[skip ci]`.

There was no earlier slice on the branch: `git log --stat 5de951b..HEAD` was empty when the build started, and the round folder held no b1-build.md.

## B1: the five fixes of small-fixes.md

| fix | result | commit |
|---|---|---|
| script-text-pipe-has-no-test | made | 970720a645a3617b0084ddc425f64258e4feeecf |
| launcher-home-browser-tests-off-linux | made, with two skips kept on Windows (below) | 7e12cac75a811e0bae52e6a8c3fb6c03b5c8077b |
| launcher-home-options-two-red-on-windows | left out: the cause can't be found here | none |
| proc-journal-read-takes-the-grace-after-an-end | made; files beyond those named are listed below | 5ab9c9099263c262eaddcc72adb3faa0191140ce |
| moxi-schtasks-live-read-does-not-say-disabled-on-githubs-windows | left out: the log names the read that failed, but not why | none |

### script-text-pipe-has-no-test: made (970720a645)

- **What it does:** `packages/moxi/tests/test_terminal_walk.py` gets `test_a_named_pipe_with_no_writer_gives_no_text_at_once`. It makes a FIFO with `os.mkfifo` and runs `script_text` on it in a daemon thread, which it joins with a 5 s limit.
  - If the thread is still running after that, the test opens the pipe write-only and non-blocking, so the waiting read ends, then fails. A red test therefore never hangs.
  - The test is skipped on Windows, which has no named pipe file.
- **Red without the fix:** with the `os.path.isfile` check taken out of `_view.py`, the test failed in 10.2 s. The check is back in place and `_view.py` is not changed by the commit.
- **Tests:**
  - The new test run five times at -n 2: 5 of 5 passed.
  - test_terminal_walk.py whole: 434 passed.
  - `moxi-dev check --only names` on moxi passed, `--only lint` on moxi passed, and ruff passed.
- **Changed test file for the runs on Windows and macOS:** packages/moxi/tests/test_terminal_walk.py.

### launcher-home-browser-tests-off-linux: made (7e12cac75a)

- **The Linux-only skip is gone from all ten files.** The eight files whose reason was "projects' picker" lose both the skip and their now-unused `import sys`.
- **Two skips stay, on Windows only. Both reasons come from reading code, not from a run on Windows:**
  - `test_browser_home_where.py::test_scratch_picked_on_the_line_is_the_launchs_one_place_and_a_dir_turns_it_off` has the reason "the scratch folder is /tmp/scratch-<uid> where there is a uid".
    - The test's fixture `scratch_made` calls `os.getuid()`, which Windows lacks, and the test asserts the folder `/tmp/scratch-<uid>/<name>`.
    - On Windows, `compose.common.scratch_root()` gives `scratch-<user>` under `TEMP` instead.
    - A Windows version of this case would be a new test. That is beyond this fix, so it is not written.
  - `test_browser_home_beside_usage.py`, whole file, has the reason "a launch's process is read through the process table". The file says it runs the way `test_browser_home_running.py` does, and that file already skips on Windows alone with this same reason. macOS now runs it.
- **The place menu's paths:** three asserts in `test_browser_home_where.py` checked a folder by the end of a POSIX path (`endswith("/topics/gardening")`, `/inbox/...`).
  - They now compare the path's last two parts (`Path(x).parts[-2:]`). That holds for both kinds of separator.
  - No assert is looser than before: each one names the same two folders.
- **Tests in Chromium, here, one file a run at -n 2: 135 passed, none skipped, none failed.**
  - sheet 31, agent_names 8, preset_names 15, recents 12, name 9, fill 12, title 9, presets 15, where 22, beside_usage 2.
  - These ran while fix 4's core edits were in the tree but not yet committed. Those edits only add to `memory_kills`, which no Home test reaches.
- **Checks:** `moxi-dev check --only names` and `--only machine` on launcher passed; ruff passed.
- **Not run here: each file on macOS and on Windows.** This is what the fix asks for. It is owed, with the commands listed under Hand-in.
- **Changed test files for the runs on Windows and macOS:** the ten files the fix names.

### launcher-home-options-two-red-on-windows: left out

- The fix asks to find out on Windows whether the page or the test is at fault, before changing either. This place has no Windows machine.
- The log it names (`~/notes/home/moxi/reports/launcher-home-options-windows-2026-12-27.log`) is not in the notes copy.
- **One lead from reading, not proved:**
  - `test_a_value_that_can_do_harm_is_on_after_turn_on_and_launches_with_its_flag_once` adds the extra folder `/srv/proj-a` and then waits for `.said [data-line=started]`.
  - On Windows that path is not absolute. If the launch refuses or drops it there, the started line would never show.
  - That needs the Windows log or a run to confirm.
- `test_on_a_narrow_page_the_panel_lies_over_the_page` compares exact bounding boxes at 400 by 800. I found nothing in it that points to Windows.
- Nothing is changed. It goes back to wait with: `moxi rounds fix back moxi launcher-home-options-two-red-on-windows --reason "no Windows run or log in the build's place; the page or the test is still to be told apart on Windows"`.

### proc-journal-read-takes-the-grace-after-an-end: made (5ab9c90992)

- **The reader's file is `packages/moxi/src/moxi/_kills.py`.** It is exposed as `moxi.proc.memory_kills`.
- **The core change:**
  - `memory_kills` gets a keyword `ended_at`. Given an end, it puts `--until=@<end + grace>` on the kernel read and `--since=@<since> --until=@<end + grace>` on the user-journal read.
  - It keeps kills stamped between the start and the end of the grace. A kill stamped after the end is kept only where it is the ended process's own: `pid`, with `task_memcg` the scope itself.
  - It reads again every `retry_s`, the unit's oomd line included. It stops when that kill or the oomd line shows, or when the grace is over. The wait is capped at `min(wait_s, end + grace - now)`.
  - Without `ended_at`, the function behaves exactly as before.
  - The figure is the new `MEMORY_END_GRACE_S = 5.0` in `_kills`, named in `proc`'s lazy table and its `__all__`.
  - `KillLog` gets `now` (default `time.time`), the time of day an end is held to, so that tests can set it. `clock` stays monotonic, for the wait.
- **Launcher and slots:**
  - `jobcap.memory_records` and slots' `memory_end_words` hand the end to the core and drop their own `MEMORY_END_GRACE_S`, their journal wrapper and their retry loop.
  - Each still gives its own journal budget: the grace plus its read limit, when it waits.
  - Slots' `max(until, ended.at + 0.999999)` for tmux's whole-second end is removed. With a 5 s grace it never changed the result.
- **Files beyond the two the fix names, and why:**
  - `packages/launcher/src/moxi_launcher/jobcap.py`: the launcher's grace and loop live here, not in `waiter.py`. `waiter.py` only calls `jobcap.memory_records` and is unchanged.
  - The core: `_kills.py` and `proc.py`, as the fix says, plus `README.md` (the reader's paragraph) and `CHANGELOG.md`.
  - The tests:
    - `moxi/tests/test_kills.py`: the new tests.
    - `moxi/tests/test_proc_run_end.py`: it pins `proc.__all__`.
    - `launcher/tests/test_job_cap.py` and `slots/tests/test_runs.py`: these used to patch `jobcap.time.time` and `runs.time.time`. They now set `KillLog.now`. Their cases and figures are unchanged.
- **New core tests in test_kills.py. They need `ended_at`, so they fail against the core without the fix:**
  - A record within the grace counts only for the ended process. Six cases: its own record 1 s after the end, its own past the grace, another process after the end, its pid in a child cgroup, another process before the end, and one before the start. Each case also checks the exact journal arguments.
  - The wait lasts no longer than the grace: ended 4 s ago waits 1 s, just now waits 5 s, 6 s ago does not wait, and a 2 s `wait_s` caps the wait.
  - The wait ends at the process's record or the unit's oomd line.
  - A log that can't be read, or is absent, is not waited for.
  - The names test checks `proc.MEMORY_END_GRACE_S`.
  - All of these use a fake clock, so none waits on real time and none needed the five repeats.
- **Tests before the commit:**
  - test_kills, test_proc_run_end and test_proc_cap: 139 passed, 8 skipped.
  - slots test_runs and test_windows_worker: 168 passed.
  - launcher test_job_cap: 108 passed.
- **Checks:** ruff passed. `moxi-dev check --only names`, `--only refs` and `--only lint` on moxi, launcher and slots all passed (lint: sync pass, lint pass, exit 0).
- **A step for the release (a switch the lead records):** the launcher and slots now call `memory_kills(ended_at=...)` and read `proc.MEMORY_END_GRACE_S`, so they need a core that has them.
  - CONTRIBUTING leaves the floor of `moxi>=` to the release. So `moxi publishing bump` must raise both packages' floor on `moxi` to the core version that ships this.
  - Until then, an install of a new launcher or slots beside an older core would fail at the first end of a capped run.
  - Command: `moxi rounds switch moxi/fixes-moxi-1 --what "launcher and slots need the core with memory_kills(ended_at=) and proc.MEMORY_END_GRACE_S" --how "the release raises both packages' moxi floor to the core version that ships it" --needs lead --stage B1`
- **Changed test files for the runs on Windows and macOS:**
  - packages/moxi/tests/test_kills.py
  - packages/moxi/tests/test_proc_run_end.py
  - packages/launcher/tests/test_job_cap.py
  - packages/slots/tests/test_runs.py

### moxi-schtasks-live-read-does-not-say-disabled-on-githubs-windows: left out

- **Read through `gh api`:** both job logs.
  - Batch 1082: run 52371961550, job 162023396922.
  - Batch 990: run 52001983739, job 160804015931, every-os (windows-latest, moxi).
- **What they show:**
  - **Batch 1082:**
    - The red is the first `read_timer` call (test line 2473), right after both tasks registered.
    - `/query` listed the task ("listed"), so the test did not read before the task was there.
    - Each of the three tries failed the same way: the PowerShell task read (`Get-ScheduledTask` over every task on the machine, then `Get-ScheduledTaskInfo` on the matches) "failed: timed out after 30 s". So the read gave no answer, three times running, about 90 s in all. Its own error was not swallowed: it is the detail.
    - The whole job: 1 failed, 7692 passed, 558 s at the job's worker count.
  - **Batch 990** is from before the three tries. It failed on `next_run` None with `enabled=None`, which is the same sign, but its log doesn't give the read's reason.
- **Why it is left out:** the logs show which read gave no answer, but not why.
  - Two causes are possible: the script lists every scheduled task on the runner before it filters (the units code would be at fault, mended by asking `Get-ScheduledTask -TaskPath -TaskName` for each ref), or the runner was loaded at that moment.
  - Telling them apart needs a timing of the two reads on a GitHub Windows runner. That can't be made here.
  - The fix rules out a longer limit or a retry of the test, and a guess at the cause is not to be built.
- **To prove it on Windows:** time the current read and a targeted read side by side on windows-latest. For example, run the `tasks` script with `Measure-Command` over `Get-ScheduledTask` and over `Get-ScheduledTask -TaskPath '\MoxiTest\' -TaskName <name>`.
- Goes back to wait with: `moxi rounds fix back moxi moxi-schtasks-live-read-does-not-say-disabled-on-githubs-windows --reason "the logs show the PowerShell task read timing out at 30 s three times with the task listed; whether the read over every task or the runner's load is the cause needs a timing on windows-latest"`.

## Whole suites and checks before hand-in

Run here at the tip 5ab9c90992, one pytest run at a time, at -n 2, in Chromium for the browser tests. The runs were started detached because a foreground command here ends after about 2 minutes, not 10. Each one went through `timeout -s INT -k 30`.

**The whole suites:**

- **moxi: 8111 passed, 205 skipped, 12 failed (274 s).** The same 12 are red at the base 5de951b. I ran test_install_person.py and test_terminal_walk.py whole, checked out at the base: the same 12 failed, 471 passed.
  - They are ten cases of test_install_person.py (`test_replace_and_units_only_ask_nobody_under_an_agent`, the seven of `test_a_shell_line_never_leaves_a_person_s_yes_on_a_timer`, `test_an_install_whose_python_goes_while_it_runs_asks_its_person[removed]` and `test_units_only_asks_before_a_changed_timer_runs_and_keeps_the_yes`) and test_terminal_walk.py's `test_live_a_run_whose_starter_ended_is_not_a_persons[shared]` and `[own]`.
  - They are reds of this place: they look for a person at a terminal, and this container has none.
- **slots: 902 passed.**
- **launcher: 14823 passed, 14 skipped (622 s).**
- **launcher's browser tests, all 38 files:** the 28 not run for fix 2, in four parts of 7 files, passed 132, 142, 93 and 54, which is 421. Fix 2's 10 files passed 135. That makes 556, with none failed.
  - moxi and slots have no browser tests.
- **The five repeats:** fix 1's pipe test, 5 of 5 passed. Fix 2's three changed place-menu cases (topic, kept inbox, new inbox), which wait on a launch's process: 5 of 5 runs, 3 passed in each.

**The checks:**

- `uv run --locked moxi-dev check --static` at 5ab9c90992 exited 0: tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass.
- `moxi-dev check --only lint` on moxi, launcher and slots: sync pass, lint pass, exit 0.

**Not made here:**

- The scoped check (`moxi rounds check`) and the queue's CI were not run here. The lead or the queue runs them.
- No Firefox, WebKit or picture set. The build changes no page files (`web/`, `page.py`, `pagehandlers.py`), so it owes no new render test.

## Decisions the design left open

- **`KillLog.now`.** This is a new field on a public core dataclass. The core needs the time of day to hold an end to, and the tests need to set it.
  - Weight: minor.
  - It forecloses nothing, since it defaults to `time.time`.
- **`proc.MEMORY_END_GRACE_S` is public,** so that the two packages can size their own journal budget from it.
  - The alternative was for the core to own the budget too. That would move each package's journal call into the core, which is beyond this fix.
  - Weight: minor. It forecloses nothing.
- **Two Windows skips kept** in the Home files (scratch, beside usage), each with a reason read from code.
  - Weight: minor.
  - It forecloses nothing: a Windows run with them lifted shows whether `beside_usage` really needs its skip.
- **Two fixes left out** (options on Windows, schtasks read), each for a cause that can't be found here.
  - Weight: they need the lead's runs.
  - The rounds commands that send them back are given above.

## The cloud session

**The notes copy:**

- It was at `/home/user/moxi-notes`, beside the moxi checkout: 740M on disk, 35530 files.
- How long its clone took can't be told from here: it was in place when the session started.
- **Files of it I read:**
  - in `notes/designs/fixes-moxi-1/`: cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, small-fixes.md, lead-notes.md, round-note.md, slices-b1.txt and queue-fxm1-b1-vb1.md;
  - `notes/designs/resource-guard/lead-notes.md`, lines 255 to 330 (#b3-fix-scope and the entries around it);
  - `notes/designs/agent-setup-cost/lead-notes.md`, lines 571 to 600 (#b10-sheet-skip to #b10-win).
- **Files I was sent to that are not in the copy:**
  - `design.md` (or `versions/design-v*.md`) of the round folder. The base brief says to read the frozen design. A fix round has none, and small-fixes.md is the scope, so I could go on without it.
  - `b1-build.md` in the round folder: the brief's report. It did not exist yet, so no earlier slice was recorded. This file stands in for it.
  - `~/notes/home/moxi/reports/launcher-home-options-windows-2026-12-27.log`, named by the fix launcher-home-options-two-red-on-windows. I could not go on without it, so that fix is left out.
  - The comms message `3d4009e0@2026-12-27T21:55Z`: there are no comms in the copy. agent-setup-cost's lead notes cover the same runs, so I could go on.
  - `b1-check-5.md` of fewer-install-questions is in the copy. I did not need it.
- The GitHub job log for the schtasks fix was not in the copy. I read it through `gh api`, and found the batch 990 log the same way.

**What this session could not do that a builder on the lead's computer does:**

- The rounds commands (claim, next, check, merge-target, finish, switch): there is no round store here. The one switch is written in fix 4's section.
- The test machines: no Windows run and no macOS run. Each is listed as owed below.
- The commit step: there is no `moxi repo rules` and no Commit-Check trailer. I committed under this place's own identity, and each message ends in `[skip ci]`.
- The skills: there is no commit skill and no module-shaping skill. I read CONTRIBUTING.md instead:
  - kept to its names rules;
  - added one CHANGELOG bullet at the top of moxi's Unreleased;
  - left every version and `moxi>=` floor to the release;
  - added no CHANGELOG line to launcher or slots, whose behaviour does not change.
- Firefox, WebKit, a picture set and a look at a render: none can be made here.

**What I had to install or work around, with the time each cost:**

- **uv's trust of the system certificates** (`/etc/uv/uv.toml`), the `checker` user, uv and the CA bundle copied to `/usr/local`, the safe.directory setting, and tini from apt: about 1 minute.
- **Playwright:** it asked for Chromium revision 1248, and 1243 is installed. I linked `chromium-1248` and `chromium_headless_shell-1248` under `/home/checker/.cache/ms-playwright` to the installed 1243 builds: about 1 minute.
- **Foreground commands end after about 2 minutes here, not 10.** Every longer run went detached with a log. The waiting cost no time, but it made many short polls.
- **Each `uv run` re-synced 29 packages** in the shared venv. So I ran no other `uv run` beside a running test run, apart from one ruff call during the fix-2 browser run.
- **The first base run of the 12 moxi reds**, by test id, gave no output: the ids hold spaces and quotes. I ran the two whole files at the base instead: about 2 minutes.

**Times (UTC):**

- First command: 17:44:23.
- Last push: the push of this report, just after 19:14.
- Of the about 90 minutes of wall time, about 78 went to test and check runs. The longest was the whole suites with the launcher browser parts, 18:16 to 18:57.

**Tokens:** this session's transcript is `/root/.claude/projects/-home-user/<session>.jsonl`. Each assistant record was summed once per message id, taken at 19:11:55 UTC:

- input_tokens 240
- cache_read_input_tokens 19090815
- cache_creation_input_tokens 184268
- output_tokens 56366
- requests 128

## Hand-in

state: done
left: launcher-home-options-two-red-on-windows, left out (no Windows run or log here); send it back with `moxi rounds fix back moxi launcher-home-options-two-red-on-windows --reason "..."` (section above)
left: moxi-schtasks-live-read-does-not-say-disabled-on-githubs-windows, left out (the read that times out is found, its cause is not); send it back with `moxi rounds fix back moxi moxi-schtasks-live-read-does-not-say-disabled-on-githubs-windows --reason "..."` (section above)
left: each of the ten Home files on macOS, from the worktree: `moxi remote run --system-temp --env UV_PYTHON=3.12 <macOS machine> -- uv run --locked --all-packages pytest packages/launcher/tests/test_browser_home_<name>.py -m browser -n 2 -q -p no:cacheprovider` for name in sheet, agent_names, preset_names, recents, name, fill, title, presets, where, beside_usage
left: the same ten on Windows: `moxi remote run --system-temp --env UV_PYTHON=3.12 <Windows machine> -- uv run --locked --all-packages pytest packages/launcher/tests/test_browser_home_<name>.py -m browser -n 2 -q -p no:cacheprovider`, and once with the Windows skip of test_browser_home_beside_usage.py lifted, to see whether it really needs it
left: the pipe test on macOS: `moxi remote run --system-temp --env UV_PYTHON=3.12 <macOS machine> -- uv run --locked --all-packages pytest packages/moxi/tests/test_terminal_walk.py -k named_pipe -n 2 -q -p no:cacheprovider`, five times
left: fix 4's changed test files on Windows and on macOS: `moxi remote run --system-temp --env UV_PYTHON=3.12 <machine> -- uv run --locked --all-packages pytest packages/moxi/tests/test_kills.py packages/moxi/tests/test_proc_run_end.py -n 2 -q -p no:cacheprovider`, then `... pytest packages/launcher/tests/test_job_cap.py ...` and `... pytest packages/slots/tests/test_runs.py ...`, one package a run
owed: Firefox and WebKit runs of launcher's browser tests, which can't be made here: `uv run --locked --all-packages pytest packages/launcher/tests -m browser --browser firefox -n 2` and `--browser webkit`
owed: the switch of fix 4, recorded by the lead: `moxi rounds switch moxi/fixes-moxi-1 --what "launcher and slots need the core with memory_kills(ended_at=) and proc.MEMORY_END_GRACE_S" --how "the release raises both packages' moxi floor to the core version that ships it" --needs lead --stage B1`
owed: the scoped check at the tip, `moxi rounds check moxi/fixes-moxi-1 B1 --wait`, by the lead or the queue

**The build:**

- Three of the five fixes are built, one commit each, on `claude/cloud-build-fxm1-b1`:
  - script-text-pipe-has-no-test: 970720a645
  - launcher-home-browser-tests-off-linux: 7e12cac75a
  - proc-journal-read-takes-the-grace-after-an-end: 5ab9c90992
- This report is the last commit.
- Two fixes are left out, each with what was found and the command that sends it back to wait.
- Nothing is uncommitted. The builder does not run the finish: the lead queues it after the check.

**Changed test files for the lead's runs on Windows and macOS:**

- packages/moxi/tests/test_terminal_walk.py
- packages/moxi/tests/test_kills.py
- packages/moxi/tests/test_proc_run_end.py
- packages/launcher/tests/test_job_cap.py
- packages/slots/tests/test_runs.py
- the ten Home browser files of launcher
