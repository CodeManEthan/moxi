effort: high

# Report: directories, a backup pass runs only on the root the last good backup was taken of

Nothing was left out. Nothing needed an interface number, a dependency, or a version
change. The start commit had none of this built: `marker_gone` was the only guard, and
`moxi directories backup KIND` ran with no question.

Start commit: `84b0181b6eb9477526ca29402d796223a0e47676` (a merge, "Merge branch
'notes-watcher-saves'", 2026-12-24). Branch: `claude/cloud-fxdi-b1-backup-root-guard`.
Build commit: `b9f70ce6bc1dafae83fb94a46e2eb0cb64ba6018`, one commit, packages/directories only.

## What was built, file by file

- `src/moxi_directories/state.py`
  - `Unreadable(path, why)`: the exception for a state file that is there but can't be
    read: not UTF-8, not JSON, empty, not a JSON object, or refused by the system.
  - `read(name, env=None, *, strict=False)`: a missing file is `{}`. A file that can't be
    read is `{}` by default, as before, so lookup, coverage, cli `show` and the listener
    read as they did. With `strict=True` it raises `Unreadable`.
  - `change` raises `Unreadable` and writes nothing over such a file. A read refused by
    permission is told apart from a write error by reading the file once more.
  - `write_fresh(name)` writes `{}` over a file that can't be read. Only a run by hand
    calls it, after the word.
  - `note_seen` writes no record when the state file can't be read.
  - The docstring names the new `asked` key.
- `src/moxi_directories/backup.py`
  - `unproven(held, kind)` gives why a root is not known to be the folder the last taken
    state was of: `NO_RECORD`, `OTHER_ROOT` or `MARKER_GONE`. It gives None when the root
    is known. A taken state of this root with `marker: None` (a root Moxi could not
    write to) counts as known, as before.
  - `go_round` reads the state strictly before it measures anything, and never writes
    over an unreadable file on an automatic pass. On an automatic pass:
    - an unreadable file gives the outcome `asked`, with nothing written;
    - `MARKER_GONE` is refused as before, but its failure record's fix is now
      `marker_fix(kind)`;
    - `NO_RECORD` and `OTHER_ROOT` record `asked` in the state as
      `{"at", "root", "reason"}` and return `asked`.
  - `asked` is not a failure. `_go_rounds` returns 0 and does not retry, and no doctor
    record is written.
  - A run that works pops `asked` along with `failed`.
  - On a run by hand, an unreadable file is replaced with `write_fresh` only after the
    skip checks (the root exists, and the kind has a command).
  - `_failed` takes a `fix=` keyword and writes no state over an unreadable file. It
    still writes the doctor record.
  - `NewRoot(reason, root, lines, stop)` and `new_root_notice(kind, found, held,
    unreadable)` build the lines a run by hand says first:
    - the reason;
    - the folder;
    - its files and bytes, or "it is empty: it holds no files";
    - the last backup's root and file count, or "none recorded here", or "not known"
      for an unreadable file;
    - that a command that deletes at the destination, such as rclone sync, leaves only
      these files there (and, for an empty folder, that it leaves the destination
      empty).
  - `by_hand(name, *, on_new_root=None)` walks the root and checks it under the run
    lock. On an unknown root it calls `on_new_root(notice)` and goes on only on a yes.
    With no callback, or a no, it returns `asked` with `notice.stop`.
  - `marker_fix(kind)` and `new_root_fix(kind)` give the fix text. It says what
    `--new-root` does, then names it.
  - Also new: `NEW_ROOT_FLAG` and the reason constants.
  - `marker_gone` is unchanged, so `lookup.find_item` answers as before.
- `src/moxi_directories/cli.py`
  - `backup` gains `--new-root`. With no KIND the flag is a usage error (exit 2).
  - At a terminal (`_at_terminal`: `moxi.terminal.keyboard()` on stdin and on stdout, as
    the cloud CLI's test does), with one KIND and no `--json`, it asks
    `back up ROOT as it is now? [y/N]`. Only `y` or `yes` goes on, and the end of the
    input is a no.
  - A root missing its marker never gets the question: only `--new-root` goes on.
  - Without a terminal, or with `--json`, it stops, naming the flag.
  - `asked` exits 3 (`REFUSED`).
  - With `--json` the lines go to stderr and into the result as `notice`; stdout holds
    the JSON alone.
  - With no KIND, each kind that needs no word runs, and the others print their lines
    and stop.
- `src/moxi_directories/doctor.py`
  - The backup row reads the state strictly. An unreadable file is a warn row naming
    the file. Its fix is `moxi directories backup KIND`, which says what it will back up
    and asks first.
  - The marker rows' fixes: the root-present row gives `backup.marker_fix(kind)`, the
    same text the refusal records. The root-missing row says to mount the disk, or to
    make the folder and then gives `new_root_fix`.
  - The "no backup has worked" row and the "the root is now" row add that passes run
    nothing until one run by hand.
- `README.md`
  - The backup command line gains `--new-root` and the new exit-3 cause.
  - "Setting a command" now says `rclone sync` deletes at the destination. It gives
    `rclone copy` (deletes nothing there) and `rclone sync ... --backup-dir
    media-remote:media-old` (same remote, outside the destination). Both were checked
    against rclone's docs (`docs/content/commands/rclone_copy.md`, `rclone_sync.md` and
    `docs.md` "--backup-dir" in the rclone repository).
  - The "When a backup runs" bullet is changed to match.
  - A new subsection, "The first backup, a new root and a new machine", covers the first
    backup, a changed root (change the root, move the files, then back up by hand), a
    new machine, a disk not mounted, an unreadable state file, the question and the
    flag. It also says what the marker can't tell (see below).
  - The doctor table now names an unreadable state file.
- `CHANGELOG.md`: one bullet at the top of Unreleased.
- Tests: `tests/test_first_run.py` is new. `tests/test_backup.py`, `tests/test_doctor.py`
  and `tests/test_cli.py` are changed (next section).

The comment in kinds.py is unchanged, as asked.

## Tests

### New file, `tests/test_first_run.py` (23 tests with the parametrized cases)

The made-up sync is a script the test writes and runs with `sys.executable`. It makes
the destination hold exactly what the root holds. It exits first, changing nothing, when
`MOXI_TEST_SYNC_EXIT` is set. Each test starts with three files in the backup.

At the start commit, 20 of the 23 fail. One of the 20, the bare-permission test, fails
because the pass itself raises (the PermissionError in its row below). The 3 that pass
there are the ones that pin unchanged behaviour. Line numbers are in the start-commit
copy of the file, which is the same file.

| test | proves | failing line at the start commit |
|---|---|---|
| `test_a_new_machine_with_the_same_settings_runs_nothing_by_itself` (way 1) | no state file, one new file in the root: the pass runs nothing; `asked` recorded | `:113 assert kept(destination) == THREE` → `['new.png'] == [...]` |
| `test_a_root_changed_to_an_empty_one_runs_nothing_by_itself` (way 2; the old `test_a_new_root_is_not_held_to_the_old_roots_marker` behaviour changed) | new empty root: nothing run; `asked`, no `failed`, no record; doctor asks for one by hand | `:139 assert kept(destination) == THREE` → `[] == [...]` |
| `test_an_unmounted_disk_with_an_empty_or_lost_state_file_runs_nothing[empty]` and `[gone]` (way 3) | empty root and an empty or missing state file: nothing run; an empty file keeps its bytes | `:158 assert kept(destination) == THREE` → `[] == [...]` (both) |
| `test_a_failed_first_run_and_then_an_unmounted_disk_run_nothing` (way 4) | the first run failed; the disk is gone; past the retry wait the pass runs nothing | `:176 assert kept(destination) == THREE` → `[] == [...]` |
| `test_the_refusals_fix_leads_no_one_past_the_check` (way 5) | after the refusal, `moxi directories backup media` at a terminal with `y` typed stops with exit 3 and writes nothing in the root; the recorded fix equals `marker_fix`, says to mount the disk first, and says what the flag does before naming it | `:186 assert kept(destination) == THREE` → `[] == [...]` |
| `test_a_second_machine_with_the_same_destination_runs_nothing_by_itself` | second machine: its pass runs nothing; the first machine's restored state and root go on with no word | `:124 assert kept(destination) == THREE` → `['second.png'] == [...]` |
| `test_a_backup_that_works_today_goes_on_with_no_word_and_no_question` | a state and marker written in the start commit's format: the pass runs, and by hand prints only the result and never reads stdin | passes at both (behaviour held) |
| `test_a_marked_root_missing_some_files_is_backed_up_as_it_is` | the marker can't tell a partial root: the sync leaves one file; no guard added, the README says so | passes at both (behaviour held) |
| `test_a_root_whose_marker_could_not_be_written_runs_as_before` | `marker: None` for the same root still runs by itself | passes at both (behaviour held) |
| `test_the_first_run_says_what_it_will_do_and_a_yes_goes_on` | the exact lines and the `[y/N]` prompt; a yes goes on | `:255` first line is `media: taken: ...` |
| `test_a_no_or_the_end_of_the_input_stops_with_exit_3[n / EOF / "yes please"]` | the old root and its file count are said; a no or EOF gives exit 3 and "the answer was no" | `:274 assert 0 == 3` (all three) |
| `test_without_a_terminal_it_needs_the_flag` | an empty folder said in words; exit 3 naming `--new-root`; with the flag the same lines and a run; the new root is then known | `:287 assert 0 == 3` |
| `test_json_never_asks_and_keeps_standard_output_json` | stdout is JSON alone even at a terminal; the lines on stderr equal `notice`; `--json --new-root` runs | `:305 assert 0 == 3` |
| `test_the_flag_takes_one_kind_and_no_kind_stops_only_for_the_unknown_roots` | `--new-root` with no KIND gives exit 2; no KIND backs up the known kind and stops the new one with its lines (exit 3) | `:326` unrecognized `--new-root` |
| `test_a_missing_marker_by_hand_takes_the_flag_and_then_writes_a_new_one` | marker gone: exit 3 without the flag; with it, a new marker is written and the root recorded | `:345 assert (0 == 3)` |
| `test_a_pass_leaves_a_state_file_that_cant_be_read_as_it_is[not JSON / not an object / empty]` | same bytes after a pass and `note_seen`; strict read raises; doctor names the file | `:370` bytes overwritten (all three) |
| `test_a_state_file_with_no_read_permission_is_left_as_it_is` | mode 0: the pass runs nothing, `change` raises `Unreadable`, same bytes (skipped on Windows and as root) | the pass raises `PermissionError` (pathlib.py:1015) |
| `test_by_hand_names_the_unreadable_file_and_writes_a_fresh_one_after_a_word` | the lines name the file; no write without the word; `--new-root` writes a fresh state; then no word is needed | `:405 assert 0 == 3` |

How the red run was made:
- A scratch worktree of the start commit at a path outside this checkout, with its own
  `uv sync --locked`. The import path was confirmed to be the worktree's `src`.
- `test_first_run.py` and the new `test_backup.py` were copied in. In that copy only,
  `first_backup()` calls `backup.by_hand("media")`, because the start commit has no
  `on_new_root`.
- `cli._at_terminal` is patched with `raising=False`, so the patch works at both commits.
- The worktree was removed afterwards.

The fix texts of the refusal and of the doctor agree: way 5 above checks this, and so
does `test_doctor.py::test_a_root_missing_its_marker_is_warned_with_the_fix`, which
compares the doctor's row fix with the record the refusal wrote.

### Changed tests

Every one of these changes is the new rule: a first backup now comes by hand with a word.
- `test_backup.py`
  - New helpers: `agree` (a yes) and `first_backup()` (`by_hand("media",
    on_new_root=agree)`).
  - Tests whose first step was an automatic pass on an unrecorded root now take a first
    backup by hand. Run counts in the retries test move up by one.
  - `test_a_root_missing_its_marker_is_refused_until_backed_up_by_hand_with_a_word`: the
    recorded fix is `marker_fix`, a plain `by_hand` returns `asked`, and a yes runs.
  - `test_a_new_root_is_not_held_to_the_old_roots_marker` became
    `test_a_new_root_runs_nothing_by_itself_until_a_backup_by_hand`: `asked`, no
    failure, no record; after the word the root is known.
  - `test_a_changed_command_is_not_taken` became
    `test_a_changed_command_on_the_same_marked_root_runs_by_itself`.
  - `test_by_hand_runs_an_unchanged_root_again` became
    `..._with_no_word`.
  - The timeout test and the "turns to backed up elsewhere" test call
    `go_round(..., automatic=False)`.
  - The detached-pass test takes a first backup, then waits for the pass to take two
    files.
- `test_doctor.py`: `by_hand` takes `on_new_root=agree`. The marker test checks both
  rows' fixes. The no-backup row says passes run nothing.
- `test_cli.py`: `by_hand` takes `on_new_root=agree`. The backup-verb test takes the
  first backup with `--new-root --json`, then the no-KIND run needs no word.

## Suites run

All runs were as an ordinary user, not root, with umask 022 and `UV_PYTHON=3.12`.

| run | result | wall |
|---|---|---|
| packages/directories, start commit (baseline) | 210 passed, 4 skipped | 5.2 s |
| packages/directories, build, whole suite (`-n 4`), final | 233 passed, 4 skipped, 0 failed | 3.9 s |
| `tests/test_first_run.py` at the start commit (scratch worktree) | 20 failed, 3 passed | 2.5 s |
| `tests/test_first_run.py`, 5 times under `-n 2` (each test starts a process, the sync) | 23 passed ×5 (1.59, 1.66, 2.12, 1.65, 1.61 s) | |

The 4 skips are the start commit's own: Windows-only and non-Linux walk tests. No
browser tests are in this package.

Checks:
- `uv run --locked moxi-dev check --static`: one finding in my files, a names (MX3) hit
  on a test name with "folder". I renamed it to
  `test_a_root_changed_to_an_empty_one_runs_nothing_by_itself`.
- `--only names` then printed no findings (exit 0). So did `--only refs`, `ruff`,
  `renames`, `pronouns`, `machine` and `times`, over packages/directories.
- `--static` otherwise passed: tags, refs, ruff, renames, release, pronouns, machine,
  times, reads.
- `uv run --locked moxi-dev check --only lint`: fails only on deptry's
  `packages/moxi-dev/tests/test_kit.py:960 DEP001 '_wmi'`, the known sandbox finding.
  Directories' import contracts are kept, and deptry is clean in and outside tests.

No failure in this run is mine.

## Owed

Every test file added or changed must still be run on Windows and on macOS:
`tests/test_first_run.py` (new), `tests/test_backup.py`, `tests/test_doctor.py`,
`tests/test_cli.py`. On Windows, the permission test is skipped (it needs POSIX modes),
and the made-up sync uses `shutil` on local temp folders.

## Decisions left open

1. **Minor.** The state form is an `asked` key, `{"at", "root", "reason"}`, written by
   an automatic pass that ran nothing. It is popped when a run works. Older directories
   read and keep unknown keys, since `_parse` and `change` pass them through, so they
   read the file as before. Nothing foreclosed.
2. **Minor.** `marker: None` for the current root (a root Moxi could not write to) still
   runs by itself, as today. What the guard can't see there: an empty folder left at
   that same path, for example a mount point that is writable once the disk is gone, is
   not told from the root, and a deleting sync run there empties the copy. The README
   says so.
3. **Minor.** `--new-root` goes with one KIND; with no KIND it is exit 2. Plain
   `moxi directories backup` backs up each kind that needs no word, and prints the lines
   and stops for the others. It never asks a question with no KIND, even at a terminal.
4. **Minor.** A no at the question, the end of input, and no terminal without the flag
   all exit 3 with the state `asked`. A by-hand stop on a missing marker is also
   `asked` and exits 3; before, by hand never refused there.
5. **Minor.** Another recorded root counts as unknown even when the folder holds the
   recorded marker, for example a folder moved and then renamed in the setting. The
   item names "another root than the recorded one", so it needs one word. It could
   later be loosened to "same marker", with no state change.
6. **Minor.** The question is asked while the run lock is held, so an automatic pass
   that starts meanwhile waits for the answer and then sees the new record.
7. **Minor.** `state.read` keeps its default (`{}` for a file that can't be read), and
   `strict=True` raises. Only the backup pass, `by_hand` and the doctor's backup row
   read strictly, so `find`, `show`, coverage and the start line answer as before. One
   change follows: with an unreadable file, `note_seen` (from `find` or an archive test)
   now records nothing, where before it wrote a fresh file holding only `seen`.
8. **Minor.** An empty (0-byte) state file counts as one that can't be read, so a pass
   leaves it and by hand asks first. Moxi writes the file atomically, so it never
   leaves one empty.

## New finds

- When the state file can't be read, the automatic pass also skips the `measured`
  write. A kind's over-cap start line then shows the last good measure until the file
  is fixed. This follows from the rule that a pass never writes over that file.

## Deploy steps

None: no config key, no store migration, no setting. A state file from the start commit
reads as before: a working backup's `taken.marker` is honoured, with no word.

## Before the local checks

- `test_first_run.py` sets kind media's backup command with `set_row` (the config table
  path), as `test_backup.py` does.
- The test that needs a POSIX mode skips as root and on Windows.

## The scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
84b0181b6eb9477526ca29402d796223a0e47676 .`, run after both commits, exited 0. It printed
nothing but uv's build lines: no hit. The rerun after this section was filled in also
exited 0.

I also read `git diff 84b0181b6eb9..HEAD` myself and found no home path, machine name,
user name, token or key. The test paths are the fence's tmp home and `tmp_path`.
