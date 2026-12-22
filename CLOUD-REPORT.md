# Cloud report: fixes to the launcher's memory snapshot row

Built on `2f65a6c31cbab2efc8a3105255dc17771d46d657`, on the branch `claude/cloud-htf-b5-f2`.
The fix is one commit, `launcher: a memory snapshot run's lock stays held through its
hand-off`. This report is the commit after it. Every change is inside `packages/launcher`.
Nothing changes in the core (`packages/moxi`) or in memory.

## What changed, file by file

- `src/moxi_launcher/memory_seat.py`
  - **The holder** (`hold_main`) now goes in this order:
    1. It does all its imports.
    2. It opens the lock file that is already there, read-only, and never creates it.
    3. It writes `WAIT_LINE` to the launch's run log.
    4. It tries for the lock in a loop, pausing `SPIN_S` (0.2 ms) between tries.
    5. Once it has the lock, it checks that the locked file is still the one at the path:
       `st_dev` and `st_ino` match, and `st_nlink > 0`.
    6. It writes `HELD_LINE` and holds the lock until the session's process ends.
  - When the file is missing, or is no longer the one at the path, the holder writes
    `GONE_LINE` and exits with `GONE` (3). It makes no folder and no file.
  - The holder takes the same lock `moxi.files.lock` takes: `flock` on Linux and macOS, and
    on Windows `msvcrt.locking` on one byte at `moxi.files.LOCK_OFFSET`. It has to do this
    itself, because `files.lock` creates the parent folders and opens the file with
    `O_CREAT`.
  - **`Run.hand_off`** starts the holder and waits for `WAIT_LINE`. Only then does it
    release its own hold. It then waits for `HELD_LINE` or `GONE_LINE`. On `GONE_LINE` it
    sets `Run.gone` and returns a plain reason (`gone_words`). If the holder never answers,
    the launcher takes the lock back, as before, but only if the file still exists.
  - **`Run.settle(started, *, ended=False)`** now returns the `Started` the launch
    reports:
    - When the run is gone after a non-terminal start, it ends the session's process tree
      and ends the row `failed` with `spawn-failed`. Both the row's `start-failed` event
      and the result's line say the memory snapshot was removed. The run log already has
      the holder's `GONE_LINE`.
    - `ended=True` (this terminal, which on Windows waits for the harness) releases the
      lock with no holder. Before, a Windows terminal launch would have reached
      `hand_off` on the ended harness's pid.
  - **`Run` now keeps `conn` and the snapshot's `name`.** `make_run` and `start_run` pass
    them in.
  - **New helpers `_norm` and `_same`** use `normcase(normpath(...))`. `_within` uses
    them, treats another drive as outside (the `ValueError` from `relpath`), and checks
    against `os.path.sep`. The seat-folder comparison in `plan` (`kept`) uses `_same`.
  - **The docstring** describes the hand-off as it now works, including the remaining gap
    and what happens when a run is removed in it. Its closing words say what memory
    itself says: snapshots and seats run on Linux, macOS and Windows.
- `src/moxi_launcher/api.py`: one line. `started = seat_run.settle(started,
  ended=target.name == "terminal")`, with a comment.
- `README.md`, the "On a memory snapshot" section:
  - The lock paragraph describes the hand-off and its sub-millisecond gap, and what
    happens on each path when a run is removed in it. It no longer says "instant" or
    "already waiting".
  - The closing words now read "memory's snapshots, and so its seats, run on Linux, macOS
    and Windows" (memory's README: "Snapshots run on Linux, macOS and Windows.").
- `tests/test_snapshot_row.py`:
  - The module-level win32 skip is removed.
  - The index is built by an autouse `live_index` fixture, as in memory's
    `tests/test_snapshot_seat.py`.
  - The exec terminal test skips on Windows only, with its reason.
  - `same()` compares the folders a process reports by `normcase(realpath)`.
  - The `harness` fixture now ends its stand-ins when the test ends.
  - New tests are listed below.

`CHANGELOG.md` is unchanged. Its bullet ("the run's lock is held while the session runs")
was not named as wrong.

## The gap that is left

I measured it with a script outside the repo. It makes a lock as `make_snapshot_run`
does, then probes `files.lock_held` in a tight loop from before `Run.hand_off` until after
it, against a live process. The figure is the longest stretch the lock reads free. Five
runs: **0.287, 0.161, 0.298, 0.327, 0.282 ms**.

For comparison, 2f65a6c31 read free for 61 and 124 ms with the same script, and 87.2 ms
in the new test below. A note on the first measurements of the fix: some showed 50 to
100 ms. That came from the script, which started its probe before taking the lock. It was
not the hand-off.

## Tests added, and what each proves

Each of the first five was run against 2f65a6c31, with the product files stashed, and
failed there:

| Test | What it proves | How it failed on 2f65a6c31 |
|---|---|---|
| `test_the_lock_reads_held_through_the_hand_off_to_the_holder` | A probe thread reads the lock from the moment the run is made, through the hand-off, until a headless launch returns. It never reads free for 25 ms or more, and reads held at the end. The run log has both the wait line and the held line. | "the lock read free for 87.2 ms" |
| `test_a_run_removed_in_the_hand_off_fails_a_terminal_launch_before_exec` | The holder is stopped (SIGSTOP), the launcher releases, memory's own `snapshot.remove` removes the snapshot, then the holder is let go (SIGCONT). The launch fails before exec with a plain reason. The harness never runs, and the row ends `failed`, `spawn-failed`. The run log has the holder's gone line, the holder ends, and the snapshot folder is not made again. | The old holder made the folders again. The launch went on and failed with "No such file or directory: …/runs/r1/work/proj" instead. |
| `test_a_run_removed_in_the_hand_off_ends_a_headless_session` | The same removal on the headless path. The row ends `failed`, both the line and the run log say the run was removed, the session's process ends, and nothing is made again. | The row read `started`. |
| `test_the_holder_makes_nothing_for_a_run_that_is_gone` | A holder pointed at a lock in a missing folder exits `GONE`, says gone, and makes no folder. | The old holder made the folder and held the lock; timed out at 60 s. |
| `test_on_windows_this_terminal_waits_and_the_launcher_keeps_the_lock_itself` | Runs on every system with `targets.WINDOWS` forced on and a stand-in child. While the child is waited for, the lock is held and no holder has been started. After the launch, no holder was ever started and the lock is free. | A holder was started (`[1915] == []`). |
| `test_the_seat_compares_paths_as_windows_does` | With `ntpath` in place of `os.path`: drive letter and case differences match, another drive is outside, and `C:\notes-2` is not inside `C:\notes`. | Not run there: it calls `_same`, which 2f65a6c31 lacks. On that commit `_within` raises `ValueError` across two drives. |

## Runs

- **Launcher whole suite, `-n 4`, final product code:** 10397 passed, 1 failed, 1
  skipped, in 243.6 s. The one failure is
  `test_folder_trust.py::test_a_relative_paths_worktree_opened_through_a_symlink_gets_rules`.
  It is known in this sandbox: git 2.43 lacks `worktree add --relative-paths`.
  - An earlier whole run had two more failures, `test_contract.py` and
    `test_page.py::test_the_launcher_works_without_the_ui`. Both were contract check 8
    (a raw file write). They came from my first version: the launcher appended to the run
    log, and the holder opened the lock file read-write. Both writes were removed, and the
    two tests now pass.
  - After that whole run, only the `harness` fixture's teardown changed, in the test file.
- **`tests/test_snapshot_row.py`, five times under `-n 2`:** 25 passed each time.
  - Before the teardown change: 12.3, 13.6, 12.0, 13.3 and 14.0 s.
  - After it: 12.3, 11.0, 23.1, 10.9 and 12.1 s.
  - No flakes. After each set, no stand-in, holder or pytest process was left.
- **memory's `tests/test_snapshot_seat.py`:** 29 passed, 6.7 s.
- **`moxi-dev check --static`:** exit 0. It first flagged two MX3 names, the test names
  `…folders…` and `…no_folder…`, which I renamed.
- **`moxi-dev check --only lint`:** exit 1. The only finding is the known DEP001 `_wmi` in
  `packages/moxi-dev/tests/test_kit.py`. Import-linter's contracts are kept.
- **`ruff check`** on the three touched Python files: passed.
- **Publishing scan** (`moxi publishing scan --ci --rev HEAD --from 2f65a6c31… .`): exit
  0, no output. It was run on the fix commit, and again with this report committed. I
  also read the diff myself and found no home path, user or machine name, token or key.
- Browser tests were not run. Nothing they cover changed.

## Decisions

- **The holder takes the core's lock itself (major).** No core call takes a lock without
  creating the file and its folders, and none checks that the locked file is still the one
  at its path.
  - So the holder repeats `moxi.files.lock`'s mechanism: `flock`, or one byte at the
    public `files.LOCK_OFFSET` with `msvcrt.locking`. If the core ever changes how `lock`
    locks, the holder must change with it.
  - What would remove this is a core call that locks an existing file without creating
    it and reports whether it is still at its path, for example
    `files.lock(path, create=False)`. Nothing is foreclosed.
- **The holder writes no pid in the lock file (minor).** The launcher's contract check
  refuses a raw write, so the holder opens read-only. The launcher's release truncates the
  file, so a `files.lock` that waits on a held run gets a `LockTimeout` that names no
  holder pid. `snapshot remove` only uses `lock_held`, so it is not affected.
- **What is left of the gap (minor):** about 0.3 ms per hand-off. A remove that lands in
  it is caught: the launch fails, or the session is ended. Nothing is recreated.
- **A run gone after a non-terminal start ends the row `failed` with `spawn-failed`
  (minor).** The words say the memory snapshot was removed. On a slot it ends the process
  the row records (the pane's harness), not the pane.

## Owed by the lead

**On Windows:**
- Run `tests/test_snapshot_row.py`, which no longer skips there. In particular:
  - `test_on_windows_this_terminal_waits_and_the_launcher_keeps_the_lock_itself` covers
    the Windows terminal branch natively.
  - The headless and slot lock tests and `test_the_lock_reads_held_through_the_hand_off_to_the_holder`
    exercise the holder's `msvcrt` lock on a read-only descriptor against
    `moxi.files.lock_held`.
  - `test_the_holder_makes_nothing_for_a_run_that_is_gone`.
- Expected skips there, each with its reason: the exec terminal test, and the two
  removal-in-the-gap tests, which need SIGSTOP.
- Also run `tests/test_compose_env.py` and `tests/test_catalog.py`.
- Something to watch: on Windows, memory's `snapshot remove` in the gap may fail rather
  than remove, because the holder keeps the lock file open and Windows refuses to rename
  or delete it. This is untested.

**On macOS:** run the same three files. The removal tests read `/proc` where it exists,
and otherwise wait 0.2 s after SIGSTOP.

**Still owed from the first build:** one launch with a real harness on a real snapshot.
