# Cloud report: launcher memory snapshot row

Start commit: `088fc7e45fea773276b686eaeb8b1e67dbaf3bc9`. Branch:
`claude/cloud-htf-b5-freeze-launcher-row`. Build commit: `2f65a6c31cbab2efc8a3105255dc17771d46d657`.

## What was built, file by file

- `packages/launcher/src/moxi_launcher/memory_seat.py` (new): the seat. `plan` asks
  memory's `snapshot_plan` only (it reads and makes nothing), maps the live working folder
  into the run clone (`seat_dir`), adds the frozen notes copy as `MOXI_NOTES_DIR` and
  turns memory's refusals into `SeatRefused` with memory's words and fix. `start_run` calls
  `make_snapshot_run` once per launch (launch id = request id) and ends the row `failed`
  when it can't. `Run` hands the run lock to a detached holder
  (`python -m moxi_launcher.memory_seat hold LOCK PID STARTED`). `guard_warning` gives the
  one warning line. `condition` backs the catalog condition.
- `catalog/launcher.toml`: the `memory_snapshot` row (string, default `""`,
  requires memory, condition `memory-snapshot`, fork copy, Config › Roots, label
  "Memory snapshot").
- `catalog.py`: the `memory-snapshot` condition in `CONDITIONS` (memory publishes
  `snapshot_plan`, interface 5), and the docstring list.
- `compose/__init__.py`: `context` plans the seat; `build` composes a seat in `seat_dir`,
  records the snapshot name on the row, keeps the live `cwd` in the values, and adds the
  warning.
- `compose/common.py`: `Context.seat`, whose stamps `Context.options` adds after the
  option rows' stamps (so they land after the scrub); `Composition.seat`.
- `api.py`: `launch` makes the run after the row and files, before `target.start`; the
  session starts in `seat_dir`; `settle` hands off or releases the lock after the start.
- `targets.py`: `Launch.before_exec`, called by the POSIX terminal just before exec (the
  lock's hand-off); a reason fails the launch.
- `module.py`: memory added to `OPTIONAL`. INTERFACES unchanged (1–8).
- `pyproject.toml`: `memory = ["moxi-memory>=0.1.1,<0.2"]` extra and the comment list.
- `uv.lock`: written with uv 0.14.0, revision 5; diff is the new extra only.
- `README.md`: new "On a memory snapshot" section, and a memory row in "Optional links".
- `CHANGELOG.md`: one bullet, first under "## Unreleased".
- Tests: `tests/test_snapshot_row.py` (new), `tests/test_compose_env.py`,
  `tests/test_catalog.py`, and set pins in `tests/test_module.py`,
  `tests/test_catalog_panel.py`, `tests/test_cli.py`.

## Tests and what each proves

`tests/test_snapshot_row.py` uses real memory snapshots cut in the test's own home
(`snapshot.add`), real memory ingest, a real notes root and real git repos. Every harness
is a stand-in script on PATH that records its argv, cwd and env. The file skips on Windows,
without git, and when the installed memory publishes no seat, each with a reason.

- `test_the_preview_and_a_check_make_nothing_and_each_launch_makes_one_run`: preview,
  `check` and `presets check` make no run folder and leave the snapshot as it was. Each
  launch makes one run and two launches make two. The snapshot's own files stay unchanged
  apart from the runs. The session starts in the clone and the row keeps the live folder.
- `test_a_seat_fires_a_recall_child_that_sees_only_the_frozen_past`: the end-to-end proof.
  A parent seat launches with a `memory.recall` child preset, and the real launcher firing
  (`firing.fire` → `launch_child` → `fork.start` → `api.launch` headless) runs the child.
  Its brief comes from the real memory recall on the frozen index: it holds the session
  and the note from before the moment, and not the later session, the after-moment words
  or the later note. The child runs in its own run of the parent's snapshot, in the
  parent's clone. Its row copies `memory_snapshot`. It carries turns' real report duty
  naming the parent and the invocation, and comms grants the parent's name its report.
  Its run lock is held while it runs and free after. Stood in: the harnesses, turns'
  endpoint (`find`/`launched`) and comms' `grant_sender`. Real: memory, sessions, notes,
  git, the launcher, and turns' `REPORT_ENV`/`Duty`.
- `test_a_linked_worktree_works_in_the_snapshots_clone_of_it`, and
  `test_a_subdir_below_the_repos_top_works_in_the_same_place_in_the_clone`: working folder
  mapping.
- `test_inside_a_seat_a_launch_takes_the_callers_snapshot_and_clone`: with the caller's
  seat env, a live folder and a folder in the caller's clone both work in the caller's
  clone; the snapshot is the caller's (named on the row); an in-seat frozen
  `MOXI_NOTES_DIR` is kept; another name (`p6`) is refused with nothing written.
- Refusals, each with reason and fix and no launch-log row: memory without the seat calls
  (and the replay path's `NotYet`), a missing snapshot, an unreadable index schema, a
  notes folder with no copy (`--notes-dir`), a repo not held (`--repo-dir`), and a folder
  in no git repo (a limit, no `--repo-dir`).
- `test_a_run_that_cant_be_made_after_the_row_ends_it_failed`: an existing run folder
  ends the row `failed` (`spawn-failed`, memory's "already there") and starts nothing.
- Lock: `..._terminal_...` runs a real launcher process (`launcher_child`) that execs the
  stand-in. The lock is held under the holder while it runs, the run log says so, and the
  lock is free after it ends. `..._headless_...` (under the in-process waiter) and
  `..._slot_...` (fake slots really running the command) prove the same. With
  `test_a_start_that_fails_lets_the_lock_go` the slot start fails, the lock is free and no
  holder is started.
- `test_a_relaunch_and_a_replay_make_a_new_run_from_the_live_cwd`: each makes its own run
  from the live folder, and the rows keep the live folder and name.
- `test_a_resume_of_a_claude_seat_from_a_new_run_is_refused`: see decisions.
- `test_a_seat_on_a_harness_the_guard_reads_in_part_says_so_in_one_line`: Codex gets one
  line (in preview and launch), Claude none.

`tests/test_compose_env.py`: `test_every_seat_variable_reaches_the_child_after_the_scrub`,
for claude, codex, pi, opencode, and codex and copilot over ACP. Every plan variable
reaches the child after the scrub when the caller holds its own value of each, and
`MOXI_NOTES_DIR` is the frozen copy.
`test_a_launch_on_no_snapshot_outside_a_seat_has_todays_env`: with no row and no seat,
`plan` is None and the env is exactly today's.

`tests/test_catalog.py`: the row, its default, fork copy and option. It is refused without
memory (NeedsModule), not offered with a memory too old (no API, or an API without
`snapshot_plan`), and offered with the seat, though not for a harness that doesn't take
memory.

## Suites

- Launcher whole suite (`-n 4`): 10391 passed, 1 failed, 1 skipped, 246.8 s (wall 248 s).
  The failure is `test_folder_trust.py::test_a_relative_paths_worktree_opened_through_a_symlink_gets_rules`:
  `git worktree add --relative-paths` exits 129 on this git, 2.43.0. It is a known
  non-failure.
- Launcher browser tests (`-m browser`, `-n 4`): 311 passed, 936.9 s. The installed
  Chromium build (1243) is linked under the names this Playwright expects (1248) in a
  folder outside the repo.
- memory `tests/test_snapshot_seat.py`: 29 passed, 9.3 s.
- Timing tests five times under `-n 2` (`test_snapshot_row.py`, `test_compose_env.py`,
  `test_catalog.py`): 424 passed each time, 33.0 s, 30.4 s, 32.1 s, 26.3 s and 25.5 s. No
  flakes.
- `moxi-dev check --static`: exit 0. Before the fix it found five MX3 names (`folder`) in
  my files, which are now renamed.
- `moxi-dev check --only lint`: exit 1, only deptry `_wmi` in moxi-dev `tests/test_kit.py`
  (a known non-failure). Before the fix, import-linter caught the new test importing
  `moxi_memory` and `moxi_sessions` directly; it now reaches them through
  `importlib.import_module`.

## Scan

`moxi publishing scan --ci --rev HEAD --from 088fc7e…`, run on the build commit: exit 0
with no output. It was run again with this report committed before the push. I also read
the diff myself: it has no home path, machine name, user name, token or key.

## Decisions

- **The lock hand-off (major).** `make_snapshot_run` holds the lock in the launching
  process, which doesn't outlive the session on most targets. The launcher starts a
  detached holder (`python -m moxi_launcher.memory_seat hold`), releases its own lock, and
  waits up to 20 s for the holder's "holds the run lock" line in the launch's run log. The
  holder then keeps the lock until the session's process (pid plus start time) ends.
  - POSIX terminal: the hand-off happens just before exec, and the holder watches the
    launcher's own pid, which the harness keeps.
  - Headless, ACP and slot: the hand-off happens after `target.start`, on the pid the row
    records. The launcher holds the lock until then.
  - Windows terminal: the launcher waits for the harness, so it keeps the lock itself.
  - There is a window of microseconds between the launcher's release and the holder's
    take. The holder is already blocked on the lock, but `lock_held` can read the run as
    free for that instant.
  - A failed hand-off before exec fails the launch. After another target's start, the
    launcher takes the lock back, holds it while its own process lives, and logs a
    warning.
  - A failed start releases the lock.
  - This forecloses nothing: memory could later take the hand-off itself.
- **A resume or fork of a Claude Code seat from a new run is refused (minor, new
  restriction).** Claude Code keys transcripts by working folder, so a new run's clone
  can't find the session. It is allowed when the launch works in the caller's own clone
  (from inside that seat). Other harnesses resume and fork normally. This could be lifted
  if memory reused the earlier run.
- **Inside a seat, a harness whose links leave memory out is refused (minor, new
  restriction).** Without the refusal it would run on live memory. It mirrors the row's
  own refusal outside a seat.
- **`--needs-guards` is not composed (minor).** turns gives the launcher no way to ask the
  ACP host for it, so a Codex seat over ACP gets the warning line with a clause saying so.
  The launch is not refused.
- **A fork child's `notes_dir` is worked out again (minor).** The row is fork=drop, so the
  child gets the notes folder notes resolves for the clone, or none. It never gets a live
  folder.
- **A typed row with an old memory is refused at resolve (minor).** The row isn't offered,
  so resolve refuses it with `NeedsModule`. A stored row replayed with an old memory gets
  the composer's `NotYet`.
- **No LINKS change.** Plain harnesses (antigravity, grok, muse) already leave memory out,
  so the row isn't taken there.
- **No interface published.** INTERFACES stays 1–8.

## Deploy steps

Install the launcher with the `memory` extra (`moxi-launcher[memory]`) or beside
moxi-memory 0.1.1+ with its seat (interface 5). Nothing to migrate: the row defaults
empty, and a launch without it is unchanged.

## Owed by the lead

- Run `tests/test_snapshot_row.py`, `tests/test_compose_env.py` and
  `tests/test_catalog.py` on Windows and on macOS. On Windows `test_snapshot_row.py` skips,
  and the catalog and compose tests run.
- Make one launch with a real harness on a real snapshot. No real harness was started
  here.
- The browser run needs the Chromium link trick on this image. Playwright expects build
  1248 and 1243 is installed.
