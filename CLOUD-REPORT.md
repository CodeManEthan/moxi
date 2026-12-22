# Cloud report: the Codex host's window on Windows

- Start commit: `6147a18544295895457b82ed9f211715ac33f3d0` (checked out as named; the
  branch is `claude/cloud-chw-b5-codex-windows-window`).
- `printenv CLAUDE_EFFORT`: `high`.
- The start commit had none of this stage: no Windows branch in `poll`, `end`, `spawn`,
  `stop` or `terminal_fd`, no refusal of a host without a console, the four AF_UNIX skips
  and the window test's skip in place. Nothing there stood in the way of this work.
- The session's own preference asks for a "Moxi startup tool"; no such tool exists in
  this session, so nothing was called.

## What was built, file by file (all under packages/turns)

- `src/moxi_turns/codex_window.py`
  - `_windows()`: the one private question "is this Windows" (reading 1). `Terminal.save`
    and `take_back` ask it in place of `os.name == "nt"`.
  - `terminal_fd()`: on Windows, the first of 0, 1, 2 that `isatty` says is a terminal,
    or None; `/dev/tty` and `O_NOCTTY` are never touched there (reading 6).
  - `window_refusal()` (new, in `__all__`): None on Linux and macOS; on Windows the
    reason when standard input, then standard output, has no console mode
    (`_console_mode`, not `isatty`). Words: `a Codex window needs a console, and standard
    input is not one: run the host in a console window, or give --no-window` (`output`
    for the other).
  - `Window`: a `code` field beside `status`; `exited` is either set; `exit_code` gives
    `code` as it is, else the wait status converted as today.
  - `WindowSession.__init__`: with no `fd` given it asks `window_refusal()` and raises
    `RuntimeError` with it before it looks for a terminal. A lock and a `_taken_back`
    flag (true until a window opens).
  - `spawn`: on Windows `_taken_back` is reset under the lock before `save`, no handle is
    passed (`stdout=None, stderr=None`) and the command line from `windows_command_line`
    goes as `windows_command` whatever the descriptor; `with_stdin` and `os.ttyname` are
    never called there. Linux and macOS unchanged.
  - `poll`: on Windows `Popen.poll()`; the first code read is kept under the lock and
    never changed. Linux and macOS unchanged.
  - `end`: on Windows `terminate()`, up to `TERM_GRACE`, then the job closed
    (`reap`), then the wait; `SIGCONT` is never looked up. Linux and macOS unchanged.
  - `stop`: on Windows the thread is joined first (up to `POLL + GENERATION_CHECK_WAIT +
    2*TERM_GRACE + KILL_GRACE`), then every window not yet ended is ended, then
    `_take_back()`. Linux and macOS: exactly today's order and calls.
  - `_take_back()`: Linux and macOS call `terminal.take_back()` every time, as `run` did;
    Windows takes back once per window that opened, under the lock. `run` calls it in
    the three places it called `terminal.take_back()`.
  - Docstrings: the module's (Linux/macOS sentences marked as such, one paragraph on
    Windows), `Window`, `end`, `reap`, `stop`, `terminal_fd`.
- `src/moxi_turns/codex_host.py`: `main` asks `window_refusal()` right after
  `codex_host_refusal`, only with a window, before `_log_to` and before any endpoint;
  prints `moxi-turns-codex-host: <reason>` and exits 1. The docstring's exit-status
  sentence names it. `codex_host_refusal` and `WINDOWS_REFUSAL` are untouched.
- `tests/fake_codex.py`: `FAKE_CODEX_CHILD` (window and app-server each start one
  sleeping child, its pid in the event as `child`); the window's event carries
  `console` (Windows input mode before it changed it), `stdin_console`,
  `stdout_console`; `foreground` is None where `os.tcgetpgrp` is missing; on Windows the
  window clears processed input, line input and echo in the console's input mode and
  puts nothing back. Helpers `console_mode`, `is_console`, `child`.
- `tests/run_codex_host.py` (new, no package, not collected): replaces
  `codex_host.codex_host_refusal` in its own process with one that answers None, writes
  a `host` event with its own pid through `fake_codex.event`, and calls
  `codex_host.main` (reading 7).
- `tests/codex_console_driver.py` (new, no package, not collected): the first process on
  the private terminal (deeds below).
- `tests/test_codex_console.py` (new): the console tests.
- `tests/real_codex_check.py` (new, no package, not collected): the real-Codex script.
- `tests/test_codex_window.py`, `tests/test_codex_host_entry.py`: below.
- `CHANGELOG.md`: one bullet first under `## Unreleased`.
- README.md: unchanged; its Codex-on-Windows passage (requirements) stays true.

Files beyond the list: none. The list allowed "the console driver below (one file or
two)" and the script of reading 7; there are exactly those two plus the real-Codex script
and the new test file.

## Tests added and what each proves

`tests/test_codex_window.py` (every system; Windows by replacing `_windows`):
- `test_the_window_passes_the_command_line_only_on_the_direct_spawn[windows|posix]`:
  Windows passes `stdout=None, stderr=None` and the `.cmd` command line for fd 0 and 7
  and never calls `with_stdin` or `os.ttyname`; POSIX passes what it does today, fd 0 and
  fd 7 (the existing assertions unchanged, plus the handles).
- `test_windows_poll_asks_popen_and_keeps_the_exit_code_as_it_is[None|0|1|3221225786]`,
  `test_windows_poll_keeps_the_first_code_it_read`,
  `test_windows_window_closed_gets_the_code_as_it_is[0|1|3221225786]`: `os.waitpid`
  never called (it fails the test), the code kept and passed on as is.
- `test_windows_end_terminates_then_closes_the_job`,
  `test_windows_end_of_a_window_already_ended_only_reaps_it`,
  `test_windows_a_window_that_outlives_its_terminate_is_ended_by_its_job`,
  `test_windows_end_from_two_threads_at_once_neither_raises_nor_changes_the_code`:
  order terminate → job; `SIGCONT` deleted from `signal` for the test.
- `test_windows_stop_while_waiting_for_the_thread_takes_nothing_back`,
  `test_windows_stop_in_the_polls_wait_ends_the_window_then_takes_back_once`,
  `test_windows_stop_inside_spawn_ends_the_window_it_opened`,
  `test_windows_a_window_on_the_next_generation_is_saved_and_taken_back_again`,
  `test_windows_a_window_that_closes_is_taken_back_once_however_stop_follows`:
  real threads; exact event lists (save, spawn, terminate, job, take-back).
- `test_posix_stop_and_run_make_the_calls_they_make_today`: SIGTERM, SIGCONT, the
  lifeline, the join, and no take-back from the stopped thread (today's behaviour).
- `test_windows_terminal_fd_with_no_terminal_is_none_and_opens_nothing`,
  `test_posix_terminal_fd_with_no_terminal_still_tries_dev_tty`.
- `test_windows_a_host_with_no_console_on_input_or_output_refuses_a_window[a file|a
  pipe|NUL|a closed descriptor]` (isatty patched true: the mode decides),
  `test_windows_a_console_on_input_and_output_opens_a_window_whatever_error_is`,
  `test_posix_never_refuses_a_window_for_its_handles[...]`.
- `test_the_console_mode_is_none_for_a_file_a_pipe_nul_and_a_closed_descriptor`
  (Windows only, real descriptors; also asserts `isatty(NUL)`).
- `test_a_session_with_no_fd_given_raises_the_refusal`.
- The skip on `test_exited_window_checks_generation_before_calling_it_operator_close` is
  gone (its reason no longer holds).

`tests/test_codex_host_entry.py`:
- `test_a_host_with_no_console_for_its_window_exits_1_before_anything_starts`: exit 1,
  the exact line, `_launch` and `_log_to` never called, no `codex-host.log` anywhere
  under the state home.
- `test_a_host_with_no_window_is_not_asked_for_a_console`,
  `test_a_bad_flag_still_exits_2_before_the_console_is_asked`,
  `test_the_systems_refusal_is_said_first_and_the_console_is_not_asked` (also: with
  `sys.platform` `win32`, `codex_host_refusal()` still gives its sentence).
- The four AF_UNIX skips are gone.
- `Rig`: `argv` runs `run_codex_host.py` on Windows; `host_pid()` reads the `host` event
  (pid or parent equal to the launcher's); `kill()` ends the host's own process; `close`
  uses SIGKILL where it exists and TerminateProcess otherwise. Linux and macOS keep the
  installed entry.
- Opened on every system: `test_a_host_spawned_with_a_lifeline_is_found_by_pid_and_ends_
  with_the_pipe` (process group, session and `stdin_tty` lines, and the
  `app-server-exit` event, kept for Linux and macOS: a terminated app-server writes
  nothing, and NUL reads as a terminal), `test_a_host_spawned_with_a_stdin_lifeline_ends_
  when_its_stdin_closes`, `test_the_app_server_ends_when_its_host_is_killed`,
  `test_a_launch_that_fails_exits_1_with_the_reason_on_stderr`,
  `test_a_codex_without_inject_exits_1_with_the_line_and_sends_no_turn`. Reads of
  `host.out` now give `encoding="utf-8"`.
- Left Linux-only, with reasons: `test_a_host_forks_a_live_thread_into_a_new_one_a_later_
  host_resumes` and `test_a_host_without_a_lifeline_ignores_its_stdin_and_resumes_its_
  thread` (both stop the host with SIGTERM and assert exit 0 / "stopped (SIGTERM)": on
  Windows SIGTERM is TerminateProcess); `test_a_stop_once_the_first_load_is_accepted_
  ends_the_session_with_0` (SIGTERM to its own process); `test_the_window_shares_the_
  hosts_terminal_and_its_close_ends_the_host` (a POSIX pty and process groups; its
  Windows counterpart is the console tests). Everything under "terminal shells" is
  untouched.

`tests/test_codex_console.py` (skipped where `moxi.proc.terminal_here()` gives a reason;
the driver runs as the first process of `moxi.proc.run(..., terminal=True)`):
- `test_a_window_told_to_quit_ends_the_host_and_leaves_the_terminal_as_it_was`
- `test_a_killed_window_ends_the_host_and_leaves_the_terminal_as_it_was`
- `test_a_host_asked_to_stop_ends_every_process_and_gives_the_terminal_back` (SIGTERM;
  Ctrl-Break for the whole console on Windows, ignored by the driver)
- `test_a_host_killed_outright_leaves_no_window_app_server_or_child` (no mode asked: no
  one is left to put it back, said in the test)
- `test_a_killed_app_server_opens_the_next_window_on_the_next_one` (the first window is
  gone when the second's event is seen; then quit ends as the first)
- `test_a_host_whose_input_is_a_file` (Windows: exit 1, the exact line, only the `host`
  event; Linux and macOS: a window on the terminal its output is, as today)
- `test_a_console_closed_under_a_running_host_leaves_nothing` (Windows only; see
  "Design that didn't fit")
Each checks exit 0, every recorded pid (host, windows, app-servers, their children) gone
within `PROC_WAIT_S`, and the terminal's mode as before (termios attributes on POSIX;
console input and output modes on Windows).

## Suites run (Linux, as an ordinary user, umask 022, UV_PYTHON=3.12)

- Baseline at the start commit (the touched files plus OpenCode's): 148 passed, 4 skipped.
- `tests/test_codex_window.py`: 41 passed, 1 skipped (Windows-only).
- `tests/test_codex_host_entry.py`: 111 passed.
- `tests/test_codex_console.py`: 6 passed, 1 skipped (Windows-only).
- Touched files + `test_opencode_host_process.py`, `test_opencode_console.py`,
  `test_codex_host.py`, after the last edit: 288 passed, 6 skipped, 31 s.
- Whole `packages/turns` suite once (`-n 4`): 5537 passed, 19 skipped, 0 failed,
  257.7 s (4 warnings, all in ACP tests this change doesn't touch).
- Browser tests (`-m browser`, PLAYWRIGHT_BROWSERS_PATH a folder of symlinks naming the
  installed 1243 build as 1248): 72 passed, 70.6 s.
- Five times under `-n 2` (console tests; the threaded window tests; the opened entry
  process tests):
  - run 1 (39 s): 6 passed 1 skipped | 11 passed | 7 passed (cold start: 17 s for the
    thread tests, 1.2–1.5 s in every later run; `--durations` shows none over 1.6 s)
  - runs 2–5 (23–24 s each): 6 passed 1 skipped | 11 passed | 7 passed, every time.
- The real-Codex script with the fake Codex given as `--codex`: `window` exit 0
  (`ok: true`: window up, modes the same, nothing left, both rounds; the terminated
  round's `window_closed` got 0), `killed` exit 0 (nothing left), `load` exit 0 (both
  loads; the fake writes no rollout, so `rollout: null`).

Mutation check (each broken alone, then restored; restoration checked with `cmp`):
1. no take-back in `stop()` on Windows: 2 failed;
2. the job closed before the terminate: 1 failed;
3. handles passed as on Linux: 1 failed;
4. `isatty` in place of the console's mode in `window_refusal`: 4 failed;
5. the entry's question moved after `_launch` (the endpoint open): 1 failed;
6. the once-only guard on the take-back removed (a second take-back): 2 failed.

Static checks: `moxi-dev check --static` first failed on `names` (MX3, `folder` in the
real-Codex script, renamed `scratch_dir`) and `renames` (a string and an attribute named
`closed`; renamed). After the fixes `--only names`, `--only renames`, `--only ruff` exit
0; the final full `moxi-dev check --static` on the build commit exits 0 (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads all pass; 333 s). `moxi-dev check --only lint`: turns passes; it
exits 1 only for moxi-dev's known `_wmi` deptry finding in `tests/test_kit.py`.

Failures seen and their cause: only my own, fixed before the commit (a test's stand-in
host lacked `app_socket`; the import contract below; the names above). No failure is
left. None judged to be the sandbox's.

## Readings, with what was found

1. `_windows()` in codex_window.py; tests replace it. The module's two `os.name == "nt"`
   tests moved to it. The existing console-mode test, which patches `os.name`, passes
   unchanged. Minor.
2. Found as described: the inner loop's `else: continue` returns from `run` without
   `end` or a take-back when `_stop` is set during the poll's wait, and a window opened
   while `stop()` walked its list was never ended. Windows' `stop()` now joins first,
   ends every unended window, and takes back once per opened window under a lock
   (`_taken_back` reset in `spawn` before `save`). Linux and macOS `stop()`/`run()` are
   unchanged (pinned by a test). My view: they should follow, since a window that exits
   on SIGTERM without restoring the terminal (or one opened mid-stop) leaves the same
   gap there; not changed here. Minor; forecloses nothing.
3. `Window.code` holds Windows' exit code as given; `status` stays the wait status
   elsewhere; concurrent poll/end is covered by the lock and a test. Minor.
4. `window_refusal()`, public and in `__all__` because codex_host.py imports it. Words
   name input or output and both remedies. Asked by the entry only with a window, right
   after `codex_host_refusal`, before `_log_to` and any endpoint; exit 1. `WindowSession`
   asks it when no `fd` is given. Minor.
5. As stated: the command line goes as `windows_command` on Windows whatever `fd`;
   `with_stdin`/`os.ttyname` never used there. Minor.
6. As stated; opencode_host.py unchanged. Minor.
7. `tests/run_codex_host.py`, which also writes the `host` event. Minor.
8. codex.py unchanged; nothing needed it. (codex.py's `close` still calls
   `terminal.take_back()` itself after `stop()` when `unjudged` is set: on Windows that
   is one extra take-back, harmless, and the other open build removes that call.)
9. No interface number, setting, verb or variable; `INTERFACES` unchanged. One public
   name, `window_refusal`, added to `__all__` on a line of its own at its sorted place.

## Design that didn't fit the code

- The console-close test was to use `moxi._win.PseudoConsole` and `close_console` from
  the test. turns' import contract ("only the core's public modules are imported")
  refuses any import of `moxi._win` from turns' tests (`moxi-dev check --only lint`
  broke on it), and the core has no public way to close a pseudo-console. The test
  instead gives the driver a console of its own (`CREATE_NEW_CONSOLE`, as
  test_opencode_console.py does), and closes it as a person does: `WM_CLOSE` posted to
  that console's window, which the driver reports (`GetConsoleWindow`). No job of the
  test's holds the processes, so only the close and the host's own jobs can end them.
  Weight: minor; it forecloses nothing. Unsure on Windows: a machine whose default
  terminal is Windows Terminal may hand `CREATE_NEW_CONSOLE` to it, and then
  `GetConsoleWindow` names a stand-in window; on Windows 10 19045 (conhost) it should
  pass.
- Nothing else; no new restriction or lost capability was added.

## Skips left in the files touched

- test_codex_window.py: `test_the_console_mode_is_none_for_a_file_a_pipe_nul_and_a_closed_
  descriptor` (Windows only).
- test_codex_console.py: the module skips where `terminal_here()` gives a reason;
  `test_a_console_closed_under_a_running_host_leaves_nothing` is Windows only.
- test_codex_host_entry.py: `LINUX` on the four tests named above and on everything under
  "terminal shells" (with its `NO_UNIX`), untouched.

## Deploy steps

None: no config, setting, store or migration.

## Owed by the lead

On Windows, with `UV_PYTHON=3.12`:

    uv run --locked --all-packages pytest packages/turns/tests/test_codex_window.py packages/turns/tests/test_codex_host_entry.py packages/turns/tests/test_codex_console.py packages/turns/tests/test_opencode_host_process.py -q -n 5 -p no:cacheprovider

On macOS, the same command without the variable.

Tests that run on Windows for the first time:
- test_codex_window.py: every test added above (all run on every system), plus
  `test_exited_window_checks_generation_before_calling_it_operator_close` and
  `test_the_console_mode_is_none_for_a_file_a_pipe_nul_and_a_closed_descriptor`.
- test_codex_host_entry.py: the four formerly AF_UNIX-skipped tests, the four entry tests
  added, and the five opened process tests.
- test_codex_console.py: all seven.
Those I am unsure of on Windows, and why:
- `test_a_host_spawned_with_a_lifeline_is_found_by_pid_and_ends_with_the_pipe`: the "fd"
  lifeline's handle has to pass through the venv's `python.exe` launcher to the real host
  (inherited by handle list into the launcher, then by its own CreateProcess).
- `test_a_host_asked_to_stop_ends_every_process_and_gives_the_terminal_back`: relies on
  `signal.SIGBREAK` set to `SIG_IGN` making the driver's console handler swallow
  Ctrl-Break, and on the launchers ignoring it.
- `test_a_console_closed_under_a_running_host_leaves_nothing`: see above.
- `test_a_killed_app_server_opens_the_next_window_on_the_next_one`: kills the fake
  app-server's launcher `.exe`; its own job should take the real interpreter and its
  child.
Those that wait, to be run five times: all of test_codex_console.py; in
test_codex_window.py `-k "windows_stop or windows_a_window or posix_stop or
windows_end_from_two or window_closed_gets"`; in test_codex_host_entry.py `-k "lifeline
or killed or launch_that_fails or without_inject"`.

On Windows with a real Codex 0.172.0 on PATH and no sign-in, from the repo root:

    uv run --locked python packages/turns/tests/real_codex_check.py window
    uv run --locked python packages/turns/tests/real_codex_check.py killed
    uv run --locked python packages/turns/tests/real_codex_check.py load

A pass exits 0 and prints one JSON object with `"ok": true` and `version` naming
0.172.0. `window`: `listening` true; `stopped` and `terminated` each with `up` true,
`modes_same` true, `left` []; `terminated.closings` holds one code; `server_left` [].
`killed`: `listening` and `up` true, `left` []. `load`: always `ok` true; read
`no_window` and `window`: `loaded` true with a `thread`, `rollout`, `lines`,
`last_line_whole` and `opening_item`, or `loaded` false with the host's `reason` and
`code`. Add `--keep` to keep the throwaway folder; on failure without a result the
screen's last text is printed.

On Windows with the owner's sign-in, at a real desktop (a later stage waits for this):
start a console window (conhost), `cd` to a project folder and run the host below its
refusal: `uv run --locked python <repo>\packages\turns\tests\run_codex_host.py --cwd .`
(it uses the real `codex` on PATH and the real Moxi home). Then:
- type into the window: Codex's own screen echoes keys and draws as in a plain
  `codex` run;
- resize the console window: Codex redraws to the new size;
- quit Codex (Ctrl-C twice or its quit command): the host exits 0, the prompt comes back
  with echo and line input working, and no `codex.exe` is left in Task Manager;
- start it again and close the console window with its X: no `codex.exe` and no
  `python.exe` of the host is left a few seconds later.

On Windows with the owner's sign-in and no desktop (over SSH): whether a rollout's last
lines survive.
1. Start the host with `--no-window` as above; in a Python of the same environment take
   its session with `moxi_turns.client.wait_ready(harness_pid=<the host's pid>,
   timeout_s=60)` and deliver one short prompt
   (`session.deliver("Say hi.", only_if_idle=True).wait_ended(120)`).
2. Stop the host at once (Ctrl-Break in its console, or close its lifeline); read the
   thread's rollout under `%USERPROFILE%\.codex\sessions\...\rollout-*-<thread>.jsonl`:
   its last line is whole JSON and the turn's items are there.
3. Again, but kill the host's own python.exe outright (`taskkill /F /PID <pid>`) right
   after the turn ends; read the rollout the same way and report the count of lines and
   whether the last is whole.

## Before the local checks

- `moxi-dev check --only lint` exits 1 here only for moxi-dev's `_wmi` finding.
- The scan (`moxi publishing scan --ci --rev HEAD --from 6147a1854...`) exited 0 and printed nothing but uv's own deprecation warnings, on the build commit and this one. My own read of the diff found no home path, machine or user name, token or key.
