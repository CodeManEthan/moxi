# Cloud report: the check line reads each check's own figure, and a check that fits passes

Start commit: 088fc7e45fea773276b686eaeb8b1e67dbaf3bc9 (present; branched as asked).
Branch: claude/cloud-fd-b18-check-line-pass. Build commit: the first commit on top of the
start; this report is the second.

Nothing of this was at the start commit: `own_need` fell to `need_mib` with no estimate,
`growth_mib` fell to `need_mib`, and only the first ticket tried. Nothing there conflicts.
Built in full: part 1, part 2, docs.

## What was built, file by file (all in packages/rounds)

- `src/moxi_rounds/check_line.py`
  - `Need.by_declared`; `own_need`: estimate first, else the declared `memory_mib` plus
    `reserve_mib` and `growth_mib` (`by_declared=True`), else None (needs `need_mib`).
  - `StandIn(int)` and `STAND_IN` (`memory_stand_in`): `_declared` marks a stand-in figure on
    the ticket and holder record; `_declared_figure` reads no declaration there.
  - `held_expect_mib(one, need_mib)`: `expect_mib`, else `memory_mib` (any measure), else
    `need_mib` when above 0, else None. `growth_mib` uses it.
  - `Limits.passing` (key `check_lock.pass`), `Limits.pass_max_s`, `Limits.passes`.
  - `_try` split: `_Readings` (free memory, pressure, load, CPUs read at most once per poll;
    disk once per root, via `_once`), `_decide_for` (one ticket's own figures), and `_try`
    taking `passing` (first decides first) and `since` (the passer's own wait for
    `load_wait_max_s`). Returns None when the passer yields.
  - `_gate(..., waited_out=)`, `_own_waited_out`.
  - `PASSABLE`, `WAITING_ON`, `WAITING_SINCE`, `_passable`, `_passing`, `_note_waiting`
    (rewrites only on a change of reason, under the line's lock, read fresh, refused write
    let go), `_without_waiting` (stripped in `place_away` and `restore`).
  - `_wait` and `coordinated_place` pass, write `waiting_on`/`waiting_since` each poll
    (`window`, `order`, or the decision's reason).
  - `_need_words` names `declared X`; `_got_words` names the declared need's parts.
  - Module docstring (the first tries / a later ticket passes, the need, the growth, what a
    ticket holds, the holder record's `expect_mib`, a new paragraph on the pass) and the
    docstrings that named the old fallback; `__all__`.
- `src/moxi_rounds/checking.py`: `_LOCK_KEYS = {"passing": "pass"}` read in
  `lock_setting` (the one place the key is mapped; `_LOCK_DEFAULTS`/`lock_limits` unchanged
  in shape); `declared_mib` returns `check_line.StandIn(need_mib)` when the table declares
  none; `lock_fields` leaves `estimate_mib` (and so `measure`, unless `reserved_mib`) out
  for a declared figure; one docstring word in `_local_coordinated`.
- `src/moxi_rounds/settings.toml`: `[check_lock.pass]` (bool, true) and
  `[check_lock.pass_max_s]` (int, 0, seconds), with doc, label, line and unit; docs of
  `need_mib`, `reserve_growth`, `by_package`, `peak_min_runs`, `by_memory` name the declared
  figure before `need_mib`.
- `src/moxi_rounds/settings.py`: `_check_pass_max` (whole number 0 to 86400); the bool's
  type is the schema's.
- `src/moxi_rounds/api.py`: `check_runs` alone: uses `check_line.held_expect_mib`, and its
  docstring. Row shape unchanged; no interface number, `INTERFACES` and module.py untouched.
- `src/moxi_rounds/doctor.py`: two docstrings that named the need by pick only.
- `src/moxi_rounds/events.py`: the comment on `estimate_mib`.
- `README.md`: config table (`by_package` row, two new rows), the growth paragraph, the
  `by_package` paragraph (declared figure and its words), the parts' paragraph (stand-in),
  a new part "A check that fits passes one waiting on its own figures" with an example,
  interface 3's paragraph. `CHANGELOG.md`: one bullet, first under "## Unreleased".

## Decisions (open in the design)

1. Stand-in (asked): the smallest honest way I found is a marker carried with the figure.
   `checking.declared_mib` returns `check_line.StandIn(need_mib)`, an `int` subclass, so
   neither caller (`run_hold`, `precheck_owed.part_place`) changes; `_declared` writes
   `memory_stand_in: true` beside `memory_mib` on the ticket and holder record, and
   `own_need` reads no declaration there. precheck_owed.py is untouched. Minor; a new
   ticket/holder field older readers ignore. An equality test (`memory_mib == need_mib`)
   was rejected: it misreads a table that declares exactly `need_mib`, and breaks when
   `need_mib` is changed while a run waits.
2. a. A part behind a waiting whole check never tries, writes `order`, and can't be passed
   until it is first and refused for its own figures. Built so. Minor; cost as stated.
3. b. Only a whole check the window does not hold passes; one it holds writes `window`
   and tries nothing. Built so. Minor.
4. c. A passer's gate counts only its own wait for `load_wait_max_s`; in first decides
   first, the first in line (the first ticket ahead) uses every ticket's wait as its own
   try would, and any later passed ticket only its own. Minor.
5. d. The one `--no-wait` cycle over lanes (`_coordinated_once`) passes: it takes a ticket
   and tries through `coordinated_place`, which passes like any whole check. The first
   `slot(wait=False)` try before it, with no ticket, stays refused while a live ticket
   waits. Minor.
6. The got-in line names the declared figure's parts only for a declared need (an
   estimate's got-in line is as before), so no pinned words of estimates changed. Minor.
7. A passer that yields (first decides first) writes `order` and says today's held-place
   line. Minor.
8. `_once` caches an `OSError`/`ValueError` of a reading (as `decide` handles a failed
   pressure read); any other error ends the poll as before. Minor.

Nothing forecloses later work; no new restriction was added.

## Tests added (what each proves)

test_check_estimate.py
- `test_with_no_estimate_a_run_needs_its_declared_figure_and_both_headroom_figures`: an
  estimate wins; declared + both, `by_declared`; none, `by_package` off, `need_mib` 0, a
  bool give None.
- `test_the_stand_in_of_a_part_or_held_command_that_declares_none_needs_need_mib` (part,
  command): `declared_mib` gives a `StandIn`, marked on ticket and holder record, `own_need`
  None, admitted on `need_mib`, `expect_mib` = `need_mib`; a real declaration is `by_declared`.
- `test_a_run_admitted_on_its_declared_figure_expects_it_and_records_no_estimate`.
- `test_the_lines_name_the_declared_figure_and_both_headroom_figures`: the refusal, the
  wait line, the got-in line; `lock_fields` without `estimate_mib`.
test_check_growth.py
- `test_a_held_run_is_expected_to_reach_its_expect_mib_else_its_declared_figure` (8 cases,
  both measures): the order, with `use_mib`.
test_api.py
- `test_the_expected_peak_is_the_one_growth_reads_in_any_measure` (rss, pss): `check_runs`
  and `held_expect_mib`/`growth_mib` agree, a record in another measure included.
test_doctor.py
- `test_the_doctors_memory_words_name_the_first_in_lines_declared_figure`.
test_check_slots.py (the pass, real tickets and holder processes in the fenced lock folder)
- `test_a_small_whole_check_starts_while_a_big_one_ahead_waits_on_its_own_figures`
  (memory, workers, disk, pressure; each set up so the big one really waits on it, but
  pressure which is the label with the big one's memory too high).
- `test_a_ticket_waiting_on_anything_else_is_not_passed` (held, alone, own, unknown, floor,
  load, spacing, window, order, none, an unknown value); `test_a_lander_ahead_is_not_passed`.
- `test_every_ticket_ahead_must_be_passable_not_only_the_first`.
- `test_the_first_decides_first_and_starts_at_its_own_poll`,
  `test_with_room_for_the_small_one_alone_the_passer_starts`,
  `test_the_firsts_figure_is_read_again_at_each_poll` (a peak recorded meanwhile),
  `test_one_poll_reads_the_memory_pressure_and_load_once_and_the_disk_once_per_root`.
- `test_parts_plain_pre_checks_and_held_commands_never_pass`,
  `test_a_whole_check_passes_a_part_first_in_line_waiting_on_its_own_figures`.
- `test_past_pass_max_s_nothing_passes_a_ticket_counted_from_its_own_since` (0 never
  bounds; inside, past, unreadable `since`).
- `test_with_pass_off_or_one_place_the_line_keeps_its_order`.
- `test_a_whole_check_the_window_holds_tries_nothing_and_writes_window`,
  `test_a_raised_whole_check_follows_the_pass_in_the_window`.
- `test_the_gate_holds_a_passer_too`, `test_a_passers_load_wait_is_its_own_and_the_firsts_is_every_tickets`,
  `test_a_passer_that_has_waited_long_itself_starts_whatever_the_load` (reading c).
- `test_waiting_on_is_written_kept_and_renewed_and_never_reaches_the_holder_record`
  (first refused poll, kept, new on change, a priority set meanwhile kept, not in holder).
- `test_a_waiting_reason_written_is_no_progress_to_the_stall_clock`,
  `test_a_refused_waiting_write_does_not_end_the_wait`.
test_lane_coordination.py
- `test_a_restored_ticket_keeps_no_waiting_reason`.
- `test_a_check_with_lanes_passes_and_is_passed_for_this_machines_place` (ahead with and
  without lanes): writes `order`, then passes; lane owners and heads unchanged.
test_check_lock_settings.py
- `test_the_pass_is_on_and_unbounded_as_shipped`, `test_the_pass_reads_as_set_and_again_at_each_poll`,
  `test_the_pass_refuses_what_cant_be_read` (non-bool x2, non-int x2, below 0, above 86400).
test_settings.py: the two keys in the pinned keys, types and units.

## Existing tests changed, and why

- test_check_slots.py `test_reserving_takes_each_holders_growth_off_the_available_memory`:
  two cases had "no expected peak: need_mib stands in"; a held run declaring 7168 now
  expects 7168, so the room kept and the boundary figures changed.
- test_check_slots.py `test_turning_by_memory_on_opens_a_place_beside_every_held_one`: the
  room kept for two holders declaring 7168 is now 2 x 7168, not 2 x need_mib; the
  available stand-in and the words follow.
- test_check_slots.py `test_a_part_by_its_own_estimate_weighs_the_whole_checks_estimate`:
  the part now carries the stand-in (it meant "a part with no figure of its own"), and the
  whole check declares 600, not 100, since a declared 100 now needs 115 and would end the
  window at once; the test's point (the estimate falling under the declared need) holds.
- test_check_by_memory.py `test_a_holder_of_another_measure_counts_as_unrecorded`: a record
  in another measure still has no `expect_mib`, but its declared 7168 is now read (a
  declaration is no measurement), not `need_mib`.
- test_check_slots.py "a waiter in line behind a run waiting on memory does not pass it" is
  left as it was: it is a `--no-wait` try with no ticket, which the design keeps refused
  while a live ticket waits, and the ticket ahead writes no `waiting_on`. It passes as is.
- test_settings.py: the pinned keys, types and units gain the two keys.

## Suites run (as user builder, umask 022, UV_PYTHON=3.12)

- packages/rounds, whole suite, `-n 4`: 68 failed, 8285 passed, 5 skipped, 521 s. The 68
  are all tests/test_rule.py and fail the same at the start commit (stashed run: 68 failed,
  162 passed): `moxi rounds: error: unrecognized arguments: Q1`, the rule CLI there not
  taking what those tests pass. Not this build's.
- packages/rounds browser tests (`-m browser`, `-n 4`, PLAYWRIGHT_BROWSERS_PATH a folder of
  symlinks naming build 1248 for the installed 1243): 139 passed, 190 s.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads pass), 312 s.
- `uv run --locked moxi-dev check --only lint`: lint fail only in moxi-dev, the known
  deptry `_wmi` finding in packages/moxi-dev/tests/test_kit.py:868; rounds clean.
- An earlier full run had one failure of my own: the waiting_on test set the free memory
  before the workers figure, a race; fixed by setting the figure first. And
  tests/test_unfenced.py refused a broad `except Exception` in `_once`; narrowed.

Five-times runs, `-n 2`, of every new or changed test that waits on a process, a thread or
time (57 tests selected across test_check_slots, test_lane_coordination, test_check_estimate,
test_doctor): 57 passed each time (3.8 s, 3.5 s, 3.4 s, 3.3 s, 3.4 s).

## The real thing, in a scratch home

HOME, MOXI_HOME and every XDG folder in a fresh temporary folder (`$SCRATCH` below); free
memory a stand-in file, so no real memory used. Four processes on one check lock,
`Limits(at_once=1, need_mib=1024, by_memory=True, by_package=True)`, no peaks recorded:
`first` (proj-a, declares 6000) holds; `big` (proj-a, 12000) waits on memory; `small`
(proj-b, 2000) starts beside `first` at its first poll; `medium` (proj-c, 3000) waits, its
line naming its declared figure. Free memory 10000 MiB, then 16000 once `first` ends.
`big` then starts (`medium` yields to it at that poll: first decides first), and `medium`
starts once the others end. Printed (monotonic seconds first):

```
--- tickets while big waits
$SCRATCH/moxi/state/rounds/locks/check.line/000000000001.json
{"pid": 20695, "created": 1797910180.67, "round": "proj-a/big", "stage": "B1", "step": "check", "repo": "proj-a", "memory_mib": 12000, "run_tag": "1d88dad3568e662634b8c63a0ddc7470", "since": "2026-12-22T03:29:41Z", "waiting_on": "memory", "waiting_since": "2026-12-22T03:29:41Z"}
--- tickets after small's start
$SCRATCH/moxi/state/rounds/locks/check.line/000000000001.json
{"pid": 20695, "created": 1797910180.67, "round": "proj-a/big", "stage": "B1", "step": "check", "repo": "proj-a", "memory_mib": 12000, "run_tag": "1d88dad3568e662634b8c63a0ddc7470", "since": "2026-12-22T03:29:41Z", "waiting_on": "memory", "waiting_since": "2026-12-22T03:29:41Z"}
$SCRATCH/moxi/state/rounds/locks/check.line/000000000002.json
{"pid": 20703, "created": 1797910184.68, "round": "proj-c/medium", "stage": "B1", "step": "check", "repo": "proj-c", "memory_mib": 3000, "run_tag": "3fa60a14353a45a0c855d084969252d5", "since": "2026-12-22T03:29:45Z", "waiting_on": "memory", "waiting_since": "2026-12-22T03:29:45Z"}
--- holders
$SCRATCH/moxi/state/rounds/locks/check-2.holder.json
{"pid": 20701, "created": 1797910182.68, "round": "proj-b/small", "stage": "B1", "step": "check", "repo": "proj-b", "memory_mib": 2000, "run_tag": "cf0fcb5a0703e9699a89cd4e3e75f80f", "check_lock": 2, "measure": "pss", "expect_mib": 2000, "since": "2026-12-22T03:29:43Z"}
$SCRATCH/moxi/state/rounds/locks/check.holder.json
{"pid": 20693, "created": 1797910178.67, "round": "proj-a/first", "stage": "B1", "step": "check", "repo": "proj-a", "memory_mib": 6000, "run_tag": "4223d9b05839e978798d4f99ac4f1ba7", "check_lock": 1, "measure": "pss", "expect_mib": 6000, "since": "2026-12-22T03:29:39Z"}
--- first
1572.85 first: holds place 1
1580.74 first: let its place go
--- big
1574.84 big: check lock 2 is free; waiting for memory: 9.8G available, 5.9G kept for the running checks to grow, a check needs 11.7G (declared 11.7G, 0.0G reserve and 0.0G for the rest of the machine); read every 0.5 s
1580.86 big: got check lock 1 after 6.0 s, beside proj-b/small B1 (15.6G available, 2.0G kept for growth, 11.7G needed (declared 11.7G, 0.0G reserve and 0.0G for the rest of the machine))
1580.86 big: holds place 1
1582.72 big: let its place go
--- small
1576.83 small: holds place 2
1582.72 small: let its place go
--- medium
1578.85 medium: check lock 3 is free; waiting for memory: 9.8G available, 7.8G kept for the running checks to grow, a check needs 2.9G (declared 2.9G, 0.0G reserve and 0.0G for the rest of the machine); read every 0.5 s
1580.86 medium: waiting for the check lock: 1 held (proj-b/small B1 for 0 min); 1 ahead of you
1581.36 medium: check lock 3 is free; waiting for memory: 15.6G available, 13.7G kept for the running checks to grow, a check needs 2.9G (declared 2.9G, 0.0G reserve and 0.0G for the rest of the machine); read every 0.5 s
1582.87 medium: got check lock 1 after 4.0 s, alone
1582.87 medium: holds place 1
1584.74 medium: let its place go
```

`small` prints no waiting line because it took a place at its first poll (a run that got
in without waiting says nothing, as before), 2 s after `big` began waiting.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from 088fc7e45fea773276b686eaeb8b1e67dbaf3bc9 .`:
exit 0, no findings printed (only uv's build lines). Run again after this report was
amended into its commit: exit 0. My own read of the diff: no home path, machine name, user
name, token or key (the demo's scratch folder is written `$SCRATCH`; `builder` is the
throwaway sandbox user the tests ran as).

## Owed by the lead

- Windows and macOS runs of the touched test files: tests/test_check_slots.py,
  tests/test_check_estimate.py, tests/test_check_growth.py, tests/test_check_by_memory.py,
  tests/test_api.py, tests/test_doctor.py, tests/test_lane_coordination.py,
  tests/test_check_lock_settings.py, tests/test_settings.py. Nothing in the new tests
  reads /proc or sends a signal; pressure, load, disk and CPUs are stand-ins.
- After install: with a check holding a place and a second waiting on memory, a check of a
  second registered project with a small `memory_mib` and no recorded peaks starts beside
  them within one poll, its wait line names its declared figure while it waits, and the
  second check starts once the first ends.

## Deploy notes

- No migration. Two new settings keys with shipped defaults: `check_lock.pass = true`
  (read only with `at_once` above 1 or `by_memory`; as shipped, at_once 1, nothing
  changes) and `check_lock.pass_max_s = 0`.
- With `by_package` on, a check that declares `memory_mib` and has fewer than
  `peak_min_runs` peaks now needs its declared figure plus the headroom figures, not
  `need_mib`; and the room kept for any held run with no `expect_mib` is its declared
  `memory_mib`, not `need_mib`. A machine whose tables declare small figures admits more
  beside each other than before.
- Tickets gain `waiting_on`, `waiting_since`, and (parts and held commands with no table
  figure) `memory_stand_in`; older readers ignore them. A waiter still running older code
  writes no `waiting_on`, so it is never passed.
- README.md and CHANGELOG.md changes are each in their own places; the other two stages
  also add to both.
