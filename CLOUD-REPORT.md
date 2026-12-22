effort: high

# Cloud build report: remote's listed fixes

Start commit: 87d4d69cde5770602a1775846aa4f6ce2ec0c346 (checked out as asked; branch
`claude/cloud-lf-remote`). Build commit: the commit before this report's.

All six faults went in. One fix is not the one the design named: the signal fault's
suggested `trap - INT QUIT` does not work under dash or bash 3.2, so the command now runs
in the far shell's foreground (details below). Read that part before the local checks.

## What was built, file by file

- `packages/remote/src/moxi_remote/far/work.sh`
  - `remote_run`: the command runs in the foreground of the far shell, in a subshell
    that first writes its own pid (`sh -c 'printf "%s\n" "$PPID"'`) to
    `tmp/.remote-pid` and appends `pid=`/`started=` to the marker. The polling loop
    (reason file, heartbeat silence) moved into an asynchronous watcher subshell that
    waits for the pid file, polls until the main shell writes the done file, and on a
    reason writes `tmp/.remote-ended` and calls `remote_end_processes`. The main shell
    writes the done file, waits for the watcher, reads the reason from the ended file,
    then ends the monitors (now watcher too) and cleans up as before. The trap
    `remote_interrupted=1` on 1 2 15 is unchanged.
  - `remote_is_marker`: its own variables, `remote_marker_tool` and `remote_marker_job`.
  - `remote_sweep`: its work directory is `remote_sweep_dir` (it overwrote
    `remote_prepare`'s `remote_work`); old and new note names are skipped, and leftovers
    cleared outside a dry run; writing moved to `remote_seen_write`.
  - New `remote_seen_new_name` (`moxi-sweep.seen.<$$>.<random>.new`),
    `remote_seen_leftover` (clears a note whose writer pid has ended, the old shared name
    at once, a link without touching its target; leaves directories and names without a
    pid), `remote_seen_write` (refuses a name already taken, writes with `set -C` so it
    never writes through a link, removes its own file on a failed write or rename, says
    `moxi remote run: first-seen state was not written` on stderr, returns 0).
  - Comment on `remote_seen_find` updated (a cut line now comes from a half-written file
    renamed into place, not one sweep renaming another's).
- `packages/remote/src/moxi_remote/far/work.ps1`: `Remote-SeenLeftover` and
  `Remote-SeenWrite` (name `moxi-sweep.seen.<$PID>.<8 hex>.new`, `FileMode.CreateNew`,
  Replace/Move in the try, own file removed on failure, message on stderr);
  `Remote-ReadSeen` returns no rows when the note can't be read (held by another
  process with write access); `Remote-Sweep` skips both name forms and clears leftovers
  outside a dry run.
- `packages/remote/src/moxi_remote/run.py`: `_prepare` keeps the job it sends and
  refuses an answer whose last path part (after `/` or `\`) doesn't start with
  `<job>-`: `RemoteError("prepare returned a folder named for another job: <dir>",
  "run it again; the sweep removes that folder after <age_hours> h", exit_code=125)`.
- `packages/remote/src/moxi_remote/sweep.py`: one docstring example changed (it named a
  `moxi-sweep.seen.new` that is a directory, which no longer says anything).
- `packages/remote/README.md`: "Age and the first-seen file" brought up to date.
- `packages/remote/CHANGELOG.md`: three bullets under "## Unreleased" (signals, job
  name, first-seen note).
- `packages/remote/tests/test_far.py`, `tests/test_run.py`, `tests/test_sweep.py`: tests
  below.
- `packages/comms/tests/conftest.py`: autouse `stop_secrets_worker(threads_end)`; it
  tears down before `threads_end` looks and calls `shutdown()` on
  `sys.modules.get("moxi_secrets.fallback")` only when that module is loaded.
- `.python-version` (`3.12`) and `.public-paths` (`public .python-version` after
  `.nvmrc`).

## Each fault: cause, test, before and after, what is owed

### Interrupts in a far command (Linux and macOS)

Files: work.sh, test_far.py.

Cause, proven: the async `( ... ) &` gives the command SIGINT and SIGQUIT ignored. The
suggested fix does not hold: with `trap - INT QUIT` as the first thing in the brackets,
the new test still failed 4 of 4 under dash 0.5.12 (this machine's `sh`) and under
bash 3.2.39 started as `sh` (macOS's `/bin/sh` is bash 3.2), and passed only under bash
5.2.21. Probing `/proc/self/status` showed SigIgn 6 inside the async subshell after the
trap, in dash and bash 3.2; both mark the two signals hard-ignored there, and anything
started from that subshell inherits them. So no POSIX-sh change inside the brackets can
reset them, and the command had to leave the asynchronous list. The bash 3.2 here is
Ubuntu's 3.2-4ubuntu1 binary (from old-releases.ubuntu.com), put first on PATH as `sh`
through a small shim for whole test runs.

Test: `test_a_far_command_ends_by_an_interrupt_it_sends_itself[int|quit × words|line]`:
a Python command sends itself SIGINT or SIGQUIT and must end by it (exit line 130/131);
with the signal ignored it goes on to exit 7. No /proc read.

- Before (start code): 4 failed, `AssertionError: moxi-remote-exit n0nce 7 ... assert 7
  == (128 + <Signals.SIGQUIT: 3>)`, under dash and under bash 3.2.
- After: 4 passed under dash, bash 3.2 and bash 5.
- The runner's own interrupt: a throwaway probe (not committed) sent SIGINT, SIGTERM and
  SIGHUP to the far shell while a 3 s command ran; old and new code alike let the
  command finish and returned 255, under dash and bash 3.2.
- Whole test_far.py, test_run.py: pass under dash, bash 3.2 and bash 5 (78 passed, 6
  skipped before the note-file work; the whole remote suite, 129 passed, 7 skipped, under
  dash and under bash 3.2 at the end).

Owed on macOS: test_far.py and test_run.py, and a live `moxi remote run`.

### A run's folder named after another job (Linux and macOS)

Files: work.sh, run.py, test_far.py, test_run.py.

Cause, proven as described: `remote_is_marker` overwrote `remote_job`. Other variables
of `remote_prepare` that what it calls overwrites: `remote_work` (overwritten by
`remote_sweep` with the guard's real path of the same directory, so an equal value;
mended anyway by giving the sweep `remote_sweep_dir`), `remote_now` and `remote_marker`
(overwritten by the sweep, but `remote_prepare` sets both again before it reads them;
left). The other functions it calls run in `$( )` or set no name it uses.

Tests:
- `test_prepare_beside_another_jobs_run_dir_names_its_own_for_its_own_job`: before,
  `AssertionError: .../moxi-work/other-227f3388` (the folder took the other job's name);
  after, passes.
- `test_prepare_refuses_a_run_dir_named_for_another_job[posix|windows|job-in-a-parent|
  job-a-prefix]` (test_run.py): a fake far side answers another job's folder; before,
  each `Failed: opened run session`; after, pass.

Owed on Windows and macOS: test_far.py, test_run.py.

### Two starts in the same second (the first-seen note)

Files: work.sh, work.ps1, sweep.py (docstring), README.md, test_far.py,
test_sweep.py.

Cause, as described; on Linux the shared name let one sweep delete the other's
half-written note (shown by the overlap test below).

Tests (test_far.py):
- `test_two_starts_whose_sweeps_overlap_both_succeed` (POSIX): an `mv` first on PATH
  holds the first start at its note's rename on a gate the test holds; the second start
  runs whole; the test checks the second left the first's note, then opens the gate and
  both succeed, with no note left.
- `test_a_start_succeeds_when_its_note_cannot_be_written[write|rename]` (POSIX): the
  write fails (the note's name, replaced in the script, points into a missing folder)
  or the rename fails (an `mv` on PATH that refuses it); the start succeeds, no note is
  left, the message is said.
- `test_sweep_clears_notes_whose_writer_ended_and_keeps_the_rest`: a note of an ended
  pid is cleared, one of a live pid (this process) kept, a directory of the new name
  with an old marker kept and never swept, the old shared name cleared, a link cleared
  without touching its target; a dry run changes none; no sweep line names any of them.
- `test_a_start_succeeds_while_another_process_holds_the_seen_file` (Windows only;
  another process holds `moxi-sweep.seen` open for reading, as Python opens a file
  there, so it can be read but not replaced): the start succeeds, says the message,
  leaves no note, and the seen file is unchanged. NOT RUN HERE.
- Changed: `test_seen_new_leftovers_are_overwritten_or_named` is now
  `test_seen_new_leftovers_are_cleared_or_left`. Its first two parts are unchanged (a
  leftover file at the old name is cleared; a link there is removed, its target kept).
  Its last part changed only as the fix needs: a directory at the old name no longer
  blocks the write, so instead of asserting the "first-seen state was not written"
  message it asserts no such message, that the directory is still there, and that the
  seen file is as before (the same line).
- `test_seen_file_is_replaced_by_each_sweep`, `test_dry_run_changes_no_work_dir_or_seen_file`
  (test_far.py) and `test_a_dry_run_names_what_would_go_and_changes_nothing`
  (test_sweep.py) now assert no note of either name is left, not only the old name.

Before (start code with only the job-name fix applied, since that fault otherwise names
every folder in these tests `case-…`): 5 failed. The overlap test: `assert [] ==
['moxi-sweep.seen.new']` (the second start deleted the first's note); the rename failure:
`assert ['moxi-sweep.seen.new'] == []` (left behind); the write failure: no message (the
old script has no name hook to replace, so this row only shows the new path); the
leftovers test: the old code reported the note-named directory as `would-remove` and the
link as `link`; the changed test: the old directory message. After: all pass.

PowerShell: work.ps1 can't run here as Windows PowerShell 5.1. I read the change twice,
and with PowerShell 7.5.5 for Linux (from packages.microsoft.com, unpacked into a scratch
folder) a throwaway harness parsed work.ps1 with no errors and ran `Remote-SeenWrite`,
`Remote-SeenLeftover` and `Remote-ReadSeen` on Linux with `Remote-Long` stubbed: 15 of
15 checks passed (write, replace, a forced failed move leaves no note, a failed write
leaves nothing, leftovers by pid, old name, link, directory, name without a pid, an
unreadable note gives no rows). That is not Windows: sharing violations and `\\?\`
paths were not exercised. The Windows test above is owed.

Owed on Windows: test_far.py and test_sweep.py, two `moxi remote run` at once on one
machine; on macOS: test_far.py and test_sweep.py.

### .python-version

`uv python find` with UV_PYTHON unset, each in a clean worktree with no `.venv`:
- start commit: `/usr/local/bin/python3` (Python 3.13.18, the newest here);
- with `.python-version`: `/usr/bin/python3.12` (Python 3.12.3).
CONTRIBUTING.md says nothing about a Python version; the root README's "Python 3.12 or
later" stays true. No test and no CHANGELOG line, as asked.

### The run_far bound test's child check

File: test_far.py. `test_a_far_run_past_its_bound_fails_with_what_it_said` now ends
with `psutil.wait_procs(children, timeout=30)` and asserts none is alive. Forced: a
throwaway line starting `subprocess.Popen(SLEEPER)` before the wait made it fail after
the 30 s bound: `AssertionError: assert [psutil.Process(pid=27370, name='python',
status='sleeping', ...)] == []`. Not reproducible here as on Windows. Owed on Windows:
test_far.py.

### comms' tests and secrets' fallback worker

File: packages/comms/tests/conftest.py only.

Forced under Python 3.12 with a throwaway autouse fixture (`sys.modules["re2"] = None`
and `moxi_secrets.engine.reset()`, as secrets' `use_engine` does) and the three files:
before, 214 passed, 4 errors, each `threads this test started are still running after
its teardown (30 s): moxi-secrets-fallback` (test_chat_address.py's two
`test_under_interface_*`, test_connector_identities.py's two); after, 214 passed.
Under a real Python 3.15.0b4 (uv could fetch it; a separate environment, google-re2 not
installed there): without the fixture the same 4 errors; with it 214 passed.
Owed on macOS under Python 3.15: test_chat_address.py, test_connector_identities.py,
test_connector_tools.py.

## Suites run (Linux, as an ordinary user, umask 022, UV_PYTHON=3.12)

- packages/remote, whole, `-n 4`: 129 passed, 7 skipped, 61 s (the skips are Windows
  only: PowerShell job, PSModulePath, tar ×2, held seen file, UTF-16 marker, held folder
  rename). Again with bash 3.2 as `sh`: 129 passed, 7 skipped, 61 s.
- packages/comms, whole, `-n 4`: 6598 passed, 54 skipped, 1 failed, 392 s (and the same
  on an earlier run, 403 s). The failure is
  `test_mcp_launch.py::test_the_contributor_and_listener_import_light`, a `timed` test
  that `moxi-dev check` holds back: best import 11.1 ms against a 10 ms budget. Alone it
  fails the same way, and also with the start commit's conftest (13.4 ms): this
  sandbox's speed, not the change. Skips: mock/local backend and Windows-only rows.

## Five-times runs under -n 2

- remote, every test added or changed (test_far.py, test_run.py, test_sweep.py by name):
  18 passed, 1 skipped (the Windows held-file test), five of five: 13.3, 5.5, 5.7, 5.6,
  5.5 s.
- remote, all of test_far.py (its run supervision changed): 59 passed, 7 skipped, five
  of five, 44.5 to 44.7 s each.
- comms, the three files with secrets forced onto its fallback engine: 214 passed, five
  of five, 16.1 to 17.1 s.

## Repo checks

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads pass). Its first run refused three names with
  "folder" (MX3); the tests and a binding were renamed to `run_dir`/`note_dir` forms.
- `uv run --locked moxi-dev check --only lint`: exit 1, only from the known deptry
  finding `'_wmi'` in packages/moxi-dev/tests/test_kit.py; remote's and comms' import
  rules and dependency checks pass.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
87d4d69cde5770602a1775846aa4f6ce2ec0c346 .`, run after both commits: exit 0, no
output but uv's build lines (29 s). Run again after this section was written into the
report commit: see the final message. My own read of `git diff <start>..HEAD` found no
home path, machine name, user name, token or key.

## Decisions the design left open

- Major: the signal fix. The design's `trap - INT QUIT` doesn't work under dash or
  bash 3.2, so `remote_run` changed shape: the command in the foreground, the polling
  loop in a watcher subshell, two new files in the run's `tmp` (`.remote-pid`,
  `.remote-ended`, beside `.remote-done`, `.remote-reason`, `.remote-heartbeats`). The
  run's end still waits up to one tick for the watcher, as the loop did. The marker's
  `pid=` is the subshell that runs the command (the subshell itself, or the command when
  the shell execs its last command), as before. Forecloses nothing; worth a look before
  the local checks, and a live run on macOS.
- Minor: the refusal's fix text for a far folder of another job is "run it again; the
  sweep removes that folder after N h", not the ssh-reachability fix the "no work
  directory" refusal uses, which would mislead here.
- Minor: on POSIX a note that can't be written or renamed now says
  `moxi remote run: first-seen state was not written` on stderr (it was silent); on
  Windows a held, unreadable note now reads as empty instead of stopping the run.
- Minor: a leftover note is cleared once `kill -0` (POSIX) or `GetProcessById`
  (Windows) finds its pid gone. A reused pid only delays the clearing; a sweep from
  another pid namespace sharing the folder could have its in-progress note cleared,
  which only loses that note.
- Minor: a directory at the old shared name is now left without a message.

## Deploy steps

None.

## Before the local checks

- Owed by the lead: packages/remote tests/test_far.py, tests/test_run.py and
  tests/test_sweep.py on Windows and macOS; packages/comms tests/test_chat_address.py,
  tests/test_connector_identities.py and tests/test_connector_tools.py on macOS under
  Python 3.15; a live `moxi remote run` on Linux, macOS and Windows, and two at once on
  Windows. Also comms' conftest change on Windows and macOS generally.
- work.ps1 is untested on Windows (parse and unit checks under PowerShell 7 on Linux
  only).
- One slip of mine: a scratch command removed a folder through a shell variable
  (`rm -rf $D`) before making it; it named a folder that did not yet exist, so nothing
  was deleted.
