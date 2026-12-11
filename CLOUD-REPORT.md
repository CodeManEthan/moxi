# Cloud report: the timed run's units on the services registry, off

Start commit: `459cdaa39a3ddaa7995ddb368cf69d1190374a45` (origin/ci/main).
Branch: `claude/cloud-da-b3-doctor-alerts-moxi-units`. Build commit: `12d8b74d3` (one
commit; this report is a second commit, `cloud report [skip ci]`, for the lead to drop).

## What was built, file by file

Core (packages/moxi):

- `src/moxi/units/_task.py`: `register_task` takes `enabled: bool = True`, written as the
  task XML's `Settings/Enabled` (was always `true`). `_differs` also reads
  `Settings/Enabled` back; a missing element reads as Task Scheduler's default, true.
  Every other caller is unchanged.
- `src/moxi/units/__init__.py`: the docstring's signature line names `enabled=True`.
- `tests/test_units_task.py`: see the tests below.
- `CHANGELOG.md`: one `## Unreleased` line.

moxi-dev (packages/moxi-dev):

- `src/moxi_dev/tick.py`: a tick whose tree is not settled exits 0 (was 3); its tick file
  still records `not_settled` and `steps.tree = "not settled"`. `TICK_VERSION` 5 -> 6;
  `main`'s docstring exit list updated.
- `src/moxi_dev/schedule.py`:
  - Names: `moxidev-timed.timer`/`.service`, with `--stamp`
    `moxidev-timed-stamp.timer`/`.service` (`OnCalendar=*:0/5`, `Persistent=false`, the
    same `--stamp-only` exec line). No `.path` unit, no `SuccessExitStatus=`. `TASK_KEY`
    unchanged. New constants `ROW`, `STAMP_ROW`, `OLD_*`, `STAMP_CALENDAR`,
    `STAMP_EVERY`, `ROW_AT`.
  - The registry: `read_row` (runs `moxi services show NAME --json`, `moxi` found on the
    given env's PATH; exit 0 = row with `row.unit` and `flag`, exit 3 = none, anything
    else / no moxi / unparsable JSON = no registry; never matches refusal text),
    `remove_row`, `add_argv`, `command_line`, `task_path()` (Windows task path from the
    core's `_win.user_sid()`, replaced in tests).
  - `schedule`: new check 4 reads the rows before anything is written (a row naming
    another unit exits 2, nothing written). Linux: units written + verified + reload as
    before, then the adds for missing rows (`--at 08:00,09:00,10:00,11:00`, stamp
    `--every 5m`), then old-unit replacement. No `systemctl --user enable --now` any more;
    an armed timer stays armed. Failed add: its output, the add lines to run again,
    exit 2, units off, old units untouched. No registry: one line saying so, units
    unarmed, the add lines and `systemctl --user enable --now moxidev-timed.timer [...]`
    printed, exit 0. Closing lines say each row reads on or name `moxi services enable
    <row>`; one-tick/journal lines use the new names.
  - Without `--stamp`, `drop_stamp_units` removes the `moxidev-timed-stamp` row first.
  - Old units: after the adds, `moxi-dev-timed.timer` and `moxi-dev-timed-stamp.path` are
    stopped/disabled and whichever of the four old files carry a `# moxi-dev timed: `
    mark are deleted (any run directory; the takeover line said once per other run
    directory), then reload. An old-named file with no mark stays, with one line. No
    drop-in directory is touched.
  - Windows: task registered `enabled=True` only when its row exists and reads on;
    with no row it registers disabled, then runs the add with the returned task path.
    No registry: disabled, and `schtasks /change /tn <task> /enable` printed. Never
    calls `moxi services enable`.
  - `unschedule`: removes each row (when the row is our unit) before stopping/removing
    units; removes old names under its own mark too and lists old names under another
    mark among "another source's"; with no registry says any rows stay. Windows: row
    `moxidev-timed` removed before `remove_task`.
  - Module doc rewritten for all of the above (checks renumbered 1-10).
- `README.md` ("The scheduled run"): new names, the switch/registry, the turn-on lines,
  old names, the drop-in move to `moxidev-timed.service.d/`, exit 0 for a tree not
  settled, the stamp timer.
- `CHANGELOG.md`: entries incl. "`TICK_VERSION` is 6: run `schedule` again on each machine".
- Tests: `test_timed_schedule.py`, `test_timed_tick.py`, `test_timed.py` (below).

## Tests added or changed, and what each proves

Stand-in `moxi` added to `FAKE`/`PROGRAMS` in `test_timed_schedule.py`: logs each call,
answers `services show NAME --json` from a row table (`rows.json`; exit 0 with the row JSON,
3 for none, or `show_exit`, e.g. 2, for no services), and `add`/`remove` with a set exit,
updating the table on 0. `FakeTasks.register` takes `enabled`; the `windows` fixture
replaces `task_path`.

test_timed_schedule.py (new):
- `test_no_unit_is_in_moxis_namespace_and_none_is_a_path_unit`: the four new names, no
  `moxi-*`, no `.path`, no `SuccessExitStatus=`, stamp service has `--stamp-only`.
- `test_each_unit_passes_the_real_systemd_analyze_verify`: real `systemd-analyze --user
  verify` on all four units (skipped where not installed; ran and passed here).
- `test_schedule_reads_each_row_before_it_writes_and_adds_them_after_the_reload`: both
  shows come before the sync and any unit write; exactly the two add lines after the
  reload; no `enable`/`start`; rows off.
- `test_a_row_that_exists_gets_no_add_and_no_enable_or_disable[on/off]`: no add, only
  the reload; an armed timer stays armed.
- `test_a_row_that_is_another_unit_exits_2_with_nothing_written`.
- `test_a_failed_add_exits_2_with_the_units_written_and_off`: add output and run-again lines.
- `test_unschedule_removes_each_row_before_its_units`;
  `test_unschedule_leaves_a_row_that_is_another_unit`.
- `test_with_no_registry_the_units_are_written_unarmed_and_the_lines_printed[no moxi / show exits 2]`.
- `test_with_no_registry_the_windows_task_is_registered_disabled[no moxi / show exits 2]`.
- `test_unschedule_with_no_registry_removes_the_units_and_says_rows_stay`.
- `test_windows_schedule_again_follows_the_rows_switch[off/on]`: `enabled` False/True.
- `test_windows_schedule_with_no_row_registers_disabled_then_adds_the_task`: add with the
  returned task path; a re-run keeps it off; `enable` never called.
- `test_windows_a_row_that_is_another_task_exits_2_before_registering`.
- `test_windows_unschedule_removes_the_row_before_the_task`.
- `test_schedule_replaces_the_old_units_after_the_rows_are_added[this/another]`: old
  units disabled after the adds, deleted, takeover line for another's, drop-in
  `moxi-dev-timed.service.d/` unchanged.
- `test_an_old_named_file_with_no_moxi_dev_mark_stays_with_one_line`.
- `test_a_schedule_that_fails_at_or_before_its_adds_leaves_the_old_units_armed[add/verify]`.
- `test_unschedule_removes_old_units_under_its_mark_and_lists_anothers`.

test_timed_schedule.py (updated): the first schedule test (no `SuccessExitStatus`, only
the reload, the show+add calls, new one-tick/journal lines); the stamp test is now the
stamp timer test; the reflog check row is gone (see decisions); the rewrite test (stamp
row removed before the stamp timer is disabled); the run-lock tests (nothing armed;
`unschedule` lock test arms by hand); the unschedule test (show/remove per row, then
`disable --now` of both timers); the Windows registration test pins `enabled: False` and
`TASK_KEY`; the no-pytest driver replaces `task_path`.

test_timed_tick.py: the exit-3 test rewritten to
`test_a_synced_tick_whose_tree_hasnt_settled_exits_0_with_its_cause` (exit 0, tick file
`exit` 0, `not_settled`, `steps.tree == "not settled"`). `TICK_DIGEST` pinned at 6;
version 5's digest added to `SHIPPED_TICK_DIGESTS`.

test_timed.py: `test_a_tick_of_version_5_is_marked_run_schedule_again`.

packages/moxi/tests/test_units_task.py: `test_enabled_is_written_and_reads_back_as_written`
(default/True/False -> `<Enabled>` true/true/false, each registers, i.e. reads back as
written); `test_a_task_registered_off_that_reads_back_on_is_put_back`; the read-back
parametrized test gains an `enabled` case (earlier task put back, raises); the
other-form test checks a missing `Enabled` reads as true and differs for `enabled=False`.

## Suites run (as an ordinary user, UV_PYTHON=3.12, -n 4)

- packages/moxi-dev, whole suite: 2696 passed, 16 skipped, 0 failed; 64.5 s (67 s wall).
- packages/moxi, whole suite: 5881 passed, 176 skipped, 2 failed; 101.9 s (104 s wall).
  The 2 failures are `tests/test_units_systemd.py::test_systemd_analyze_verifies_every_generated_file`
  and `::test_systemd_analyze_reads_the_path_line`: `systemd-analyze` writes "Failed to
  connect to system bus: No such file or directory" on stderr here. They fail the same
  way at the start commit with my changes stashed: this sandbox's, not this change's.
- Static: `moxi-dev check --only` names, refs, ruff, pronouns, machine, times over the 11
  touched files: all exit 0.

Five-times runs under `-n 2` (the new tests run processes: the fake tools, the real
`systemd-analyze`):
- moxi-dev `tests/test_timed_schedule.py` + the rewritten tick test + the new show test:
  117 passed x5 (34.9 s, 25.3 s, 13.6 s, 15.1 s, 15.2 s).
- moxi `tests/test_units_task.py`: 41 passed x5 (0.7-1.9 s).

## Scan

`moxi publishing scan --ci --rev HEAD --from 459cdaa39a3ddaa7995ddb368cf69d1190374a45 .`:

- First run: exit 3, one hit: `message line 25, session-link: Claude-Session: <session
  URL>` in the build commit's message (the attribution line this session adds). The line
  was dropped from the build commit message (the `Co-Authored-By:` line stays, `[skip ci]`
  is still the last line); no file changed.
- Second run, over both commits and the tree: exit 0, no output.
- My own read of `git diff 459cdaa39..HEAD`: no home path (test paths are tmp or made-up
  `/data/...`, `/opt/...`), no machine or user name, no token or key.

## Decisions the design left open

- (minor) The `--stamp` pre-check "main's reflog exists" is gone: it served only the
  path unit's `PathChanged=` on the reflog, and its refusal text ("--stamp watches main's
  reflog") would be false now. `--stamp` still needs a clone. `Plan.common_dir`, used
  only for that path, is gone. Forecloses nothing; easy to put back.
- (minor) The tick still passes through the run's own exit 3 (`moxi-dev timed`'s "a test
  not measured alone", as the design asked to leave it). With `SuccessExitStatus=3`
  dropped, such a tick now reads as a failed unit run (and on a wrapped timer, a failed
  run to services). If that should not alert, the tick could map run exit 3 to 0 in a
  later change (another `TICK_VERSION`).
- (minor) Windows `unschedule` removes the `moxidev-timed` row before `remove_task`, as
  the design says, even when `remove_task` then finds the task carries another source's
  mark (the core gives no read of the mark first). Linux removes a row only when its
  timer carries this run directory's mark.
- (minor) A row that is another unit: `unschedule` leaves it with one line rather than
  removing it.
- (minor) A failed add prints every add line not yet done (the failed one and any after
  it), and the stamp add is not tried after the tick's add fails.
- (minor) "no registry" also covers a `show --json` exit 0 whose JSON does not parse or
  has no `row`.
- (minor) The one-tick line (`systemctl --user start --no-block moxidev-timed.service`,
  `schtasks /run`) is kept as the design says; while a row reads off the wrap's gate
  skips that run on Linux, and Windows may refuse to run a disabled task.
- Version/floor: moxi-dev now passes `enabled=` to `register_task`, which needs this
  core. moxi-dev pins `moxi>=0.1.13,<0.2`; the repo's release step (moxi-dev README, "The
  release step") forbids a change from raising a floor or a version (`moxi publishing
  bump` does it), so the pins are unchanged. The core's in-tree version is 0.1.14 with
  an undated `## Unreleased`; the release should raise moxi-dev's floor to the core
  version that ships `enabled`.

## Deploy steps for the lead (none were run)

- On each machine that runs timed ticks, run `moxi-dev timed schedule` again from its
  source, with the flags its `schedule.json` records. Do this after the installed
  services is new enough to accept `--at`/`--every` with `--unit`; an older services
  refuses, and `schedule` then exits 2 with its units off. Then check that `moxi services
  list` shows the rows `off`.
- The owner of any drop-in on the old service (for example
  `moxi-dev-timed.service.d/50-note.conf`) moves it to `moxidev-timed.service.d/`
  unchanged, so it keeps applying to the renamed tick.
- Turning the rows on (`moxi services enable moxidev-timed`, `moxi services enable
  moxidev-timed-stamp`) is the machine owner's step at the keyboard, after the drop-in
  move. Pass the two lines on; run neither.
- Release: raise moxi-dev's `moxi` floor to the core version that ships
  `register_task(enabled=)`.

## Before the local checks

- The build commit ends with `[skip ci]`; this report commit is to be dropped.
- The two `test_units_systemd.py` failures above are this sandbox's (no system bus).
- `test_each_unit_passes_the_real_systemd_analyze_verify` uses the real tool when
  installed, with its own `XDG_RUNTIME_DIR` and `SYSTEMD_UNIT_PATH`.
