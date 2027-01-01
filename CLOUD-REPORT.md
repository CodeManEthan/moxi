# B1 build: the core's tests that go red by chance on GitHub's Windows

Branch `claude/cloud-build-ctw-b1`, base cb0340c765781b159cb203a2b050484eb4f98d5f. One package: packages/moxi. All runs below were made on Linux (a cloud sandbox, 4 cores, Python 3.12.3), as a non-root user, under `timeout -s INT -k 30`, at most `-n 2`, one pytest run at a time.

## S1: the units' write record is read through files.windows_retry

Commit cb7ccdc7a `moxi: a read of the units' records is tried again on Windows`.

### What was built

- `moxi.units._written._read` reads the bytes through `files.windows_retry(where.read_bytes)`. The retry sits inside the `try`, so a reader still meets the same `WriteRecordError` ("could not be read") once the bound has run out. `FileNotFoundError` is not retried (`windows_retry` retries `PermissionError` alone), so a missing file is still an empty record at once. Every reader of the record goes through `_read`: `read`, `row`, `for_ref`, and `_load_again.wait`'s poll, which calls `_written._read(record)`. The module docstrings of `_written` and `_load_again` say so.
- `moxi.units._state.read` (units.json) reads its text through `files.windows_retry` too. It is the one other bare read in src/moxi/units of the same kind: a file the units code replaces with `files.update` while another process (the settle step, a status read) may read it. A refused read there counted as an empty table, so `recorded` said None and the holds read as none.
- Changelog line under Unreleased (packages/moxi/CHANGELOG.md): an act on a unit on Windows is no longer told as failed when its read meets another process replacing the record.
- test_units_load_again.py: both restart tests now give `acted.lines` as the assertion's message, in the form line 202 has (`assert acted.ok, acted.lines`). The 219 test: `assert not acted.ok, acted.lines` and `assert any(... is not loaded ...), acted.lines`. No assertion's condition changed.
- New tests, tests/test_units_refused_reads.py. They play Windows (`files._WINDOWS = True`, `files.POLL = 0`) and force the refusal by standing in `Path.read_bytes` / `Path.read_text` for the one file: refused for a set number of reads, or always. No loop of tries, no sleep.
  - `test_a_write_record_read_refused_at_first_gives_the_row`: two reads refused, the third answered; the row comes back, 3 tries.
  - `test_a_write_record_read_that_stays_refused_is_still_a_write_record_error`: always refused, on a clock stepped 0.3 s a read (as files.py's own replace test does); `WriteRecordError` "could not be read" after 2 to 5 tries.
  - `test_a_missing_write_record_is_empty_at_once`: with Windows played, a missing file is `{}` and `time.sleep` is never called.
  - `test_elsewhere_a_refused_write_record_read_is_an_error_at_once`: off Windows a refused read is the error at once, 1 try.
  - `test_the_restart_wait_goes_on_past_a_refused_read`: `_load_again.wait` meets two refused reads, then reads the try's `load_tried` (ok) and answers ok.
  - `test_the_units_table_read_refused_at_first_gives_the_entry`: units.json refused twice, then `_state.recorded` gives the digest.
  - They hold on all three systems: the refusal is kept for as many reads as each case needs, not "refused once", so the real retry on Windows, which reads again at once, meets it too.

### Red at the base, for the reason they name

With the source of the commit taken away (git stash of packages/moxi/src) the new file gave 4 failed, 2 passed:
- refused at first: `WriteRecordError ... could not be read: [Errno 13] The process cannot access the file`;
- stays refused: raised after 1 try (the `2 <= len(tries)` assertion);
- the restart wait: `AssertionError: how it went can't be read: ... unit-writes.json could not be read: [Errno 13] ...; it is left as it is`;
- units.json: `assert None == 'd'`.
The two that pass at the base (missing file, off Windows) guard what stays the same.

### The cause of the red at line 219, shown

A probe test (not committed) at the base: the 219 test's own steps, with every read of unit-writes.json in the test's process refused (`PermissionError 13`) for the first reads after the detached process was launched, that is inside `_load_again.wait`'s poll. Result: `assert not acted.ok` passed and the assertion at line 219, `any(f"{LABEL} is not loaded" in line ...)`, failed: `assert False`, as in the log. The act's one line was:

    `launchctl bootstrap gui/501 <tmp>/LaunchAgents/moxi.demo.relay.plist` failed: how it went can't be read: <tmp>/home/.local/state/moxi/moxi/unit-writes.json could not be read: [Errno 13] The process cannot access the file: '<tmp>/.../unit-writes.json'; it is left as it is

That is the shape of the 202 red in reds.md (`launchctl bootstrap gui/501 ...unit-writes.json'; it is left as it is`). So both reds are one fault: the caller's poll gives up at the first refused read while the detached process replaces the record. The forced refusal gave no other red.

### The two bounds together

`_load_again.WAIT_S` is 3 × 30 + 5 + 10 = 105 s; `files.REPLACE_RETRY` is 1 s a read, with `files.POLL` (0.05 s) between tries. The poll checks its deadline after each read, so at worst the last read starts just before the deadline and takes about 1.05 s, and when the process has just ended there is one more read: about 105 + 0.1 (`POLL_S`) + 2 × 1.05 ≈ 107.2 s at worst, against 105.1 s before. Refusals don't add up past that: a read that stays refused for its whole 1 s ends the wait at once with the same "how it went can't be read".

### The reads inside `_change` (under the file's lock)

`_change` goes through `files.update`, which reads the bytes with a bare `read_bytes` under `<path>.lock`. Every write of the record is a `files.update` under that lock, so no replace of the file can happen while a lock holder reads it. A reader outside the lock opens the file with read and write sharing; that can make a *replace* fail for a moment (which `files.replace` already retries), not a read. So a refused read inside `_change` can't come from a reader outside the lock; only a third program (a scanner or indexer opening the file without sharing) could refuse it. That read was left as it is: it is `files.update`'s own, shared by the whole core, and not in this scope.

### Other bare reads in src/moxi/units, of another kind (named, not mended)

- `_schtasks.py:1406` (`_live_file`) and `:1557`: the gate's runtime file `RUNTIME/moxi/units/<module>-<name>.json`. It is written by `moxi.run` (`_write_runtime`, `files.atomic_write`), not by the units code; a refused read reads as None (no live process), or raises with `strict`.
- The unit files themselves: Task Scheduler's XML (`_schtasks.py:576`, `marked`, which skips a refused read), and plists and systemd files (`_launchd.py:313/334`, `_systemd.py`, `_plan.py:303/430`, `_path.py:118`, `_act.py:303`). These are the units' definitions, not a record, and their refused read is skipped or read as missing rather than failing an act; launchd and systemd files are not read on Windows.

### Tests and checks (Linux)

- tests/test_units_refused_reads.py: 6 passed.
- test_units_load_again.py, test_units_refused_reads.py, test_units.py, test_units_launchd.py, test_units_schtasks.py, test_units_put_back_whole.py at -n 2: 512 passed, 12 skipped.
- The changed restart tests (they wait on a detached process) with the new file, five times at -n 2: 29 passed each time (2.6 to 3.6 s).
- `moxi-dev check --only names|refs|ruff|pronouns|machine|times|starts packages/moxi`: each clean. `ruff check` on the touched files: all checks passed.

### What the next slice must know

Nothing of S1 is in test_proc_run_end.py.

## S2: the run-end test accepts an ended process that the job still lists

Commit b300e953b `moxi tests: a run's end may find an ended process the job still lists`.

### What was built

`test_on_windows_a_run_that_leaves_nothing_waits_on_nothing` (test_proc_run_end.py), the one test changed in that file. Older assertions that changed: `assert lists == [[], []]` and `assert waits == []` are gone. The test now:

- stands the run's own process in at `_win.Job.pids`: its pid, from `on_start`, is put in every list read before the job is terminated (a stand-in `Job.terminate` marks when that is). When `Job.end` runs, `proc.run` has already waited on that process, so it has ended and is still listed: the order the red in reds.md met by chance is forced.
- `assert started[0] in lists[0]`: the ended process was listed;
- `assert terminated and lists[-1] == []`: the list read after the terminate is empty;
- `assert all(ended_before)`: before each wait `Job.end` makes, the stand-in `wait_process` asks the same handle with 0 ms whether the process has ended; every one had. This is how "a run that leaves nothing isn't held up" is shown with no clock: no wait `Job.end` makes is on a process that still runs, so none can take time;
- `assert len(ends) == 1 and ends[0].gone`: a stand-in `Job.end` keeps what the real one found; every process it held was seen gone, none unopened, no list error: no process of the run is left.

If the run's pid can no longer be opened when `Job.end` reads the list, `_JobCalls.open` raises `ProcessLookupError` and it counts as gone; the assertions hold then too. `proc.run`, holding its `Popen`, keeps the process object open, so by reading the handle is taken and waited on.

### Shown by breaking the code, by reading (owed on Windows)

The test runs on Windows alone and there is no Windows here, so these were not run:
- a `Job.end` that waits on a process that goes on running: break `proc.run` so that `_end_run` runs before `proc.communicate` (or stand a running child's pid in the list): the 0 ms check of that handle is False, and `all(ended_before)` fails with the lists as its message;
- a last list that isn't empty: break `_win._end_listed` so it does not read the list again after `calls.terminate` (drop the second `gather()`): the last list is then one read before the terminate, which holds the stood-in pid, and `lists[-1] == []` fails.

### Tests and checks (Linux)

- test_proc_run_end.py at -n 2: 39 passed, 10 skipped (the Windows tests, this one among them, skip).
- `moxi-dev check --only names|machine|pronouns` on the file: clean; `ruff check`: all checks passed.

## The whole suite at the tip, and the repo's checks

- packages/moxi/tests at b300e953b, -n 2, run detached (so the tests that need a person at a terminal ran): **12 failed, 8219 passed, 220 skipped in 377 s**.
- The 12 are all in test_install_person.py (10: `test_units_only_asks_before_a_changed_timer_runs_and_keeps_the_yes`, `test_replace_and_units_only_ask_nobody_under_an_agent`, 7 cases of `test_a_shell_line_never_leaves_a_person_s_yes_on_a_timer`, `test_an_install_whose_python_goes_while_it_runs_asks_its_person[removed]`) and test_terminal_walk.py (`test_live_a_run_whose_starter_ended_is_not_a_persons[shared]` and `[own]`). **They are red at the base as well**: the two files at cb0340c gave the same 12 failed (471 passed), the same list line for line. They read the terminal and the person behind it (`not enough values to unpack (expected 1, got 0)`, `assert None is not None`) and a copied venv's python; this sandbox has no terminal of its own. Not from this build; not mended.
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release, pronouns, machine, times, reads pass).
- `moxi-dev check --only lint packages/moxi`: exit 0 (import rules kept, deptry clean).
- packages/moxi has no browser tests (`-m browser` selects none), so no Chromium run was due.

## Decisions the scope left open

1. **units.json mended with the write record** (weight: small). It is the one other read in src/moxi/units of the same kind; a refused read of it now waits up to 1 s on Windows before it counts as unreadable, as before. Forecloses nothing.
2. **The unit files' and the runtime file's reads left as they are** (weight: small). They are of another kind (named above); mending them would change how `marked`, status and the Task Scheduler reads treat a refused read. Forecloses nothing: the same `windows_retry` fits them if the lead wants it.
3. **`files.update`'s own read under the lock left bare** (weight: small). A refused read there can't come from Moxi's own readers (above); it is the core's shared writer. Forecloses nothing.
4. **The S2 test forces the listed-but-ended order on every run** rather than accepting it when it happens (weight: small). So the case the red met runs each time, and the last-list break shows deterministically. It relies on `Job.pids`, `Job.terminate`, `Job.end` and `wait_process` staying the names `Job.end` calls, as the test did before. Forecloses nothing.
5. **The new tests went in a file of their own**, test_units_refused_reads.py, not in test_units_load_again.py, whose tests run the detached process on the fake; these are in-process and about the reads alone (weight: none).
6. No switch, no deploy step.

## The cloud session

- The notes copy: /home/user/moxi-notes, beside the moxi checkout; 847M, 40258 files. Its clone time can't be told from here (it was there before the first command). Files read: notes/designs/core-tests-red-on-githubs-windows/cloud-prompt-b1.md, brief-b1-build-1.md, base-b1-1.md, note-b1.md, scope.md, terms.md, reds.md, lead-notes.md, round-note.md, slices-b1.txt. Not read: queue-ctw-b1-vb1.md (the checker's brief). Files I was sent to that were not there: design.md (the cloud prompt says there is none in this round; scope.md is the whole scope) and the earlier stages' build reports (none: B1 is the first stage). Nothing else was missing.
- What this session could not do that a builder on the lead's computer does:
  - the rounds commands (claim, next, check, merge-target, finish, switch): no round store; no switch was due;
  - the test machines: no Windows run (mini-2) and no macOS run (mac-1), listed under owed;
  - the commit step: no `moxi repo rules`, so no Commit-Check trailer; commits carry `[skip ci]` as their last line;
  - skills: none here; the commit skill's step was read from CONTRIBUTING.md and git log (subject `moxi: ...` / `moxi tests: ...`, plain body); no module-shaping was due (no public surface added or moved).
- Installed or worked around:
  - uv's native-tls, the checker user, uv and the CA bundle copied, tini from apt: about 25 s;
  - the first `uv run` built the workspace: about 5 s;
  - `files.atomic_write` calls Windows APIs while `_WINDOWS` is played, so the new tests write their fixture files plainly: about 2 min;
  - `--static` refuses `--base`, and local `main` is far behind the base; run plainly, it passed: about 1 min;
  - foreground commands past 2 min moved to the background by the harness; long runs went detached with logs under /home/checker: no cost.
- Times (UTC, 2027-01-01): first command 05:51:21; last push: see the report commit (about 06:21). Of the about 30 min of wall time, test and check runs took about 22 min (the whole suite 6.3 min, the base run of the 12 reds 2 min, the static and lint checks about 11 min, the rest short runs).
- Token count, from this session's transcript (the newest .jsonl under /root/.claude/projects), each assistant message counted once by its id, taken at 06:19:21 UTC: input_tokens 114, cache_read_input_tokens 6829770, cache_creation_input_tokens 126507, output_tokens 36806, requests 61.

## Hand-in

state: done
left: none
owed: on Windows, from packages/moxi: `timeout -s INT -k 30 900 uv run --locked python -m pytest tests/test_units_load_again.py tests/test_proc_run_end.py tests/test_units_refused_reads.py -n 2`, five times (the changed tests wait on processes)
owed: on macOS, from packages/moxi: `timeout -s INT -k 30 900 uv run --locked python -m pytest tests/test_units_load_again.py tests/test_proc_run_end.py tests/test_units_refused_reads.py -n 2`
owed: on Windows, the two breaks of the run-end test (S2 above), each once, to see it red: `_end_run` before `communicate` in `proc.run`, and no second `gather()` in `_win._end_listed`
owed: the 12 reds of test_install_person.py and test_terminal_walk.py, red at the base too here, on a machine with a terminal: `timeout -s INT -k 30 900 uv run --locked python -m pytest tests/test_install_person.py tests/test_terminal_walk.py -n 2`
owed: `moxi rounds check moxi/core-tests-red-on-githubs-windows B1 --wait`, by the lead or the queue

Both slices are built: S1 in cb7ccdc7a, S2 in b300e953b. Nothing is in the tree uncommitted. The builder does not finish: the lead queues the finish. No Firefox, WebKit or render runs were due (no page changed).
