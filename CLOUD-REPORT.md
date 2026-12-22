# Cloud report: the lander's critical hold

Start commit: `c93e6a2dbf34a5b1a4f3f647a1afd73c00430105`. Branch:
`claude/cloud-ul-b11-critical-hold`. Build commit: `5a30b967527361fc95491357e227e3593fcb49bd`.
All changes are in `packages/rounds`; no other package, file or interface changed.

## What it does

While a member at a level that runs alone is in a repo's queue file, the lander runs no
other batch's CI until that build lands, is ejected, leaves, is lowered (once its alone
batch, where one runs, ends) or is set aside. Running batches are let finish when their
CI left is under `let_finish_minutes`, landed when green with nothing left, or ended with
their members back in their places. The target's full runs are put off except those the
alone batch needs. The queue file records the hold's start and lift and each decision;
the owner and the director are told of the start and the lift; `moxi rounds queue`
shows it.

## Files

- `src/moxi_rounds/queue_file.py`: the `critical hold` event kind (`CRITICAL_HOLD`, in
  `KINDS` and `__all__`); `CriticalHold` and `Queue.critical_hold()`, the one function
  that says whether the hold is on and names the member it is for; the docstring names
  the new event, the `held` run and `at_s` on `read`.
- `src/moxi_rounds/critical_hold.py` (new): the pure readings the lander and the view
  share: the newest and the open hold, a batch's decision for a hold, run time,
  estimate, time run, whether a batch may finish, and the decision itself. It reads
  only. Added because `batching.py` was already far past 250 lines.
- `src/moxi_rounds/batching.py`: `let_finish_minutes` read per repo; the hold marked at
  the pass's start and lifted before `main_afterwards`; no batched build under the
  hold and the alone build built alone once nothing runs; each running batch decided
  once and recorded (`held`), ended (`end_for_hold`, why `held for a critical build`,
  groups kept) or let finish until `until`; a stack on an ended batch ended with it;
  the carry check's short pass looks at `until`; no move, cancel or rerun for a held
  batch; target heads put off (`head_put_off`, `head_state_put_off`, `no_run`,
  `push_head`); `at_s` on every `read`; nothing stacks on a batch built alone
  (`stackable`); start, lift and ended members told once. Module docstring updated
  (Read, the target's full runs, a new "The critical hold" paragraph, Telling).
- `src/moxi_rounds/queue_view.py`: `hold_lines` under the lander's line; with no alone
  member the view is unchanged.
- `src/moxi_rounds/settings.py`, `settings.toml`: `defaults.let_finish_minutes` (int,
  default 10, 0 to 240) and the project override, each checked; placed right after
  `ci_server_error_minutes` in each list and table.
- `README.md`: "The critical hold" after "The lander's order"; one added line each in
  "A batch", "Main afterwards", "Telling" and the `moxi rounds queue` paragraph; the
  settings row; a line beside `defaults.batches_at_once`. Only lines added; none changed.
- `CHANGELOG.md`: one bullet, first under "## Unreleased"; only lines added.
- `tests/test_critical_hold.py` (new), `tests/test_queue_settings.py`,
  `tests/test_queue_telling.py`, `tests/test_queue_stack.py`, `tests/test_settings.py`,
  `tests/test_project_settings.py`: below. No existing expectation changed except the
  settings key lists.

## Tests

Every new test fails or errors at the start commit, but for the `batched` case of
`test_a_stack_never_stands_on_a_batch_built_alone` (run with the start commit's
`moxi_rounds` on the path: `test_critical_hold.py` errors on import, the rest fail;
19 failed, 1 error, 548 passed in those six files). The beside-a-hunt test was added
after the timed runs below and passed on its own and in a run of the file.

`tests/test_critical_hold.py` (48 tests, 72 cases):

- `test_the_hold_is_on_for_an_alone_member_wherever_it_is_in_the_queue`: on for a
  running alone batch, a member waiting in line, one in an unbuilt source group, and
  one raised inside a batched batch; names the member and its batch.
- `test_the_hold_names_the_running_alone_batch_first_then_the_first_alone_member_waiting`:
  the order of who it is for.
- `test_the_hold_is_off_with_no_alone_member_in_the_queue`: off with no alone level,
  parked, and a landed member raised afterwards.
- `test_a_member_set_aside_by_a_presence_hold_does_not_count`: held does not count,
  released does.
- `test_a_member_that_turns_alone_during_a_pass_turns_the_hold_on_at_the_next`: the
  flag is read at the pass's start only.
- `test_while_the_hold_is_on_no_batched_batch_is_built_and_off_each_is_built_as_today`
  (take, stack, beside a hunt, stack beside a hunt, source group): built off, not
  built on; the alone member is built only when nothing runs.
- `test_the_alone_member_is_built_by_itself_from_its_source_group`.
- `test_the_whole_of_it_once`: estimate over the threshold, the end, members back in
  place, the alone batch built the next pass.
- `test_a_let_finish_batch_that_reads_green_lands`: the record's fields, landing, then
  the alone build.
- `test_a_let_finish_batch_still_running_at_until_is_ended`: one second before and at
  `until`; one record only.
- `test_a_batch_whose_estimate_is_at_or_over_the_threshold_is_ended`: at and over.
- `test_a_batch_with_no_estimate_is_ended`, `test_with_let_finish_minutes_0_every_running_batch_is_ended`.
- `test_a_batch_built_and_not_pushed_is_ended`,
  `test_a_batch_whose_reading_is_absent_or_cancelled_is_ended`,
  `test_a_batch_whose_local_check_is_not_run_or_failed_is_ended`.
- `test_a_batch_in_its_red_rerun_under_the_threshold_finishes_on_green_and_ends_on_red`,
  `test_a_batch_red_past_its_rerun_is_ended`.
- `test_a_batch_waiting_on_its_base_is_ended_and_the_alone_batch_built_the_next_pass`
  (base's full run going; comparison not yet started).
- `test_a_hunts_halves_are_ended_and_keep_their_role`,
  `test_a_confirmation_is_ended_and_keeps_its_role`: groups and roles kept, nobody
  ejected or left.
- `test_an_ended_candidates_unfinished_run_is_cancelled_once`: the end's own cancel,
  once.
- `test_members_of_an_ended_batch_wait_at_their_own_join_lines_in_their_order`.
- `test_a_green_batch_stacked_on_a_let_finish_batch_lands_after_it`,
  `test_a_green_batch_stacked_on_a_let_finish_batch_is_ended_with_it`.
- `test_a_green_batch_whose_carrys_check_still_runs_at_until_is_ended`: the short pass
  looks at `until`.
- `test_a_green_batch_beside_a_hunt_lands_once_the_hunts_batches_are_ended`.
- `test_a_batch_whose_landing_commit_is_on_the_target_is_finished_as_landed`.
- `test_under_the_hold_owed_heads_are_neither_pushed_nor_rerun_and_after_it_they_are`,
  `test_under_the_hold_a_red_targets_landing_is_not_pushed_and_after_it_it_is`,
  `test_under_the_hold_a_full_run_going_is_not_cancelled_and_its_green_read_is_recorded`,
  `test_a_push_the_alone_batchs_red_path_needs_is_made_beside_a_put_off_older_head`,
  `test_the_fix_of_a_red_target_landing_alone_is_pushed_in_the_same_pass_and_the_lift_told`.
- `test_the_hold_lifts_at_the_first_pass_that_starts_with_no_alone_member` (ejected,
  left, lowered, set aside): lifts, the let-finish batch runs on undecided again.
- `test_a_release_or_a_new_join_brings_the_hold_back_and_decides_each_batch_anew`: a new
  `on`, a second record naming the new hold, the alone build built first.
- `test_lowering_the_member_of_a_running_alone_batch_lifts_the_hold_once_the_batch_ends`,
  `test_the_hold_lifts_in_the_pass_its_alone_batch_lands`,
  `test_two_alone_members_are_built_alone_one_after_the_other_under_one_hold`.
- `test_an_alone_member_whose_level_does_not_land_while_paused_holds_while_paused`: the
  first point below, as built.
- `test_after_the_lift_a_member_waiting_at_a_higher_level_goes_before_a_kept_place`.
- `test_the_estimate_is_the_median_of_the_newest_five_green_batches_with_no_rerun`,
  `test_a_batch_with_a_rerun_or_with_no_times_is_left_out_of_the_estimate`,
  `test_time_run_counts_from_the_newest_push_or_from_the_red_rerun_while_it_runs`,
  `test_the_kinds_and_whys_read_here_are_those_the_lander_writes`.
- `test_a_lander_killed_midway_finishes_the_hold_once_at_the_next_pass` (after the
  `held` record, after the end, after the `critical hold` event): one record, one
  end, one notice each.
- `test_the_view_names_the_hold_and_where_its_member_is`,
  `test_the_view_says_how_long_a_let_finish_batch_has_left_and_when_it_is_ended`,
  `test_with_no_alone_member_the_view_has_no_hold_line`.

`tests/test_queue_settings.py`:
`test_let_finish_minutes_is_10_unless_a_project_or_the_defaults_say_otherwise` (10, a
project's 0, the defaults' 240) and `test_let_finish_minutes_is_a_whole_number_from_0_to_240`
(-1, 241, true and text refused in the defaults and a project table; true and text by
the schema's type check, in its words).

`tests/test_queue_telling.py`:
`test_a_critical_holds_start_and_lift_are_told_once_each_to_the_owner_and_director`,
`test_each_member_of_a_batch_the_critical_hold_ended_tells_its_lead_and_builder_once`,
`test_without_comms_a_critical_hold_sends_nothing_and_raises_nothing`.

`tests/test_queue_stack.py`: `test_a_stack_never_stands_on_a_batch_built_alone`,
`test_nothing_stacks_on_a_running_alone_batch` (fails at the start commit: the old
code stacked on an alone batch), `test_nothing_stacks_on_a_batch_let_finish_under_the_critical_hold`.

`tests/test_settings.py`, `tests/test_project_settings.py`: the new key in the key
lists, one entry per line.

## Runs

All under umask 022, Python 3.12, `uv run --locked`.

| Run | Result | Wall time |
|---|---|---|
| `tests/test_queue_*.py` at the start commit | 620 passed | 138 s |
| touched test files after the change (`-n 4`) | 687 passed | 55 s |
| whole `packages/rounds` suite, not browser (`-n 4`) | 8507 passed, 68 failed, 8 skipped | 622 s |
| browser tests (`-m browser`) | 139 passed | 623 s |
| hold tests and the two hold stack tests, 5 times under `-n 2` | 73 passed each time | 26 to 28 s each |

The 68 failures are all in `tests/test_rule.py` (`moxi rounds: error: unrecognized
arguments: Q1`). The same 68 fail at the start commit in this container: not this
change. The browser ran with `PLAYWRIGHT_BROWSERS_PATH` pointed at a temporary folder
of links naming the installed Chromium build by the revision this Playwright expects;
the folder was removed afterwards.

`uv run --locked moxi-dev check --static`: exit 0 (a first run flagged three `"round"`
string keys in the new telling tests and a docstring word; fixed, no `keep` row needed).
`uv run --locked moxi-dev check --only lint`: exit 1, only the known `_wmi` finding in
`packages/moxi-dev/tests/test_kit.py`; every rounds section passed.

Older rounds against the new events: a worktree of the start commit (in a temporary
folder, removed afterwards by its full name) folded a queue file holding a `critical
hold` `on` and `off`, a `held` run, a batch ended `held for a critical build` with its
`critical` field, an alone batch and `at_s` on reads. Its member states, batches,
waiting order, owed heads, `settled` and `moxi rounds queue` lines were the same as
the new code's. An older lander would ignore an open hold (it does not know the
event) and build as before.

Source search: the only code that writes a queue `join` is `joining.py` (two places),
and neither writes `level`; no code writes a queue `level` event (`queue_file.LEVEL` is
only defined and folded).

Scan: `moxi publishing scan --ci --rev HEAD --from c93e6a2… .` on the build commit:
exit 0, nothing found. The diff was read for home paths, machine and user names and
tokens: none.

## Readings A to L

- A (major, forecloses nothing): `lift_after_landing` reads the queue file again
  before `main_afterwards`; with no hold any more it records and tells the lift and the
  target's runs go as today. Nothing is built after it.
- B (minor): `critical hold` with `state` `on` (`round`, `stage`, `at_s`) or `off`
  (`at_s`); keys `critical hold:on:<line>` and `critical hold:off:<line>`, sent once
  through `telling.sends_of`. Several alone builds in turn are one hold.
- C (minor): `Queue.critical_hold()`; batching.py and queue_view.py both call it.
- D (minor): `held` carries `decision`, `left_s` where there is an estimate, `until`
  for `finish` and `land`, `at_s` and `hold` (the line of the `on` event). An `end`
  record whose batch still runs is ended at the next pass with no second record.
- E (major): `until` binds every batch not ended at once, green ones too; a fresh read
  comes first; the carry check's short pass checks `until` (`held_carry_step`), and the
  check is then ended by `resolve_carry` as for any ended batch.
- F (minor): `on_target` is always finished as landed; a round lock that waits doesn't
  keep a batch past `until` (it is ended there).
- G (minor): `ci.local` not run or failed with no rerun going, or absent: ended; a
  failed read is recorded as today and the decision uses the newest read that worked;
  none: ended.
- H (minor): no `move_read` for a held batch, nor for a head the alone batch doesn't
  need.
- I (minor): a put-off head is read; pending or green is recorded, red, cancelled or
  absent leaves nothing written; it counts as going only while a run there is
  unfinished.
- J (minor): a stack on an ended batch is ended in the same pass with the same why and
  words; a green beside batch lands once the hunt's batches are ended (tested).
- K (minor): the words are fixed and read no level's name.
- L (minor): the view's minutes are `left_s` less the time since `at_s`, at least 0,
  rounded to whole minutes.

Point (i), built as written and tested: an alone member whose level does not land while
paused keeps the hold on while the queue is paused, ending running batches, though it
cannot be taken. The change, if wanted: `Queue.critical_hold` would skip such a member
while `paused` is set (one condition in that function), so a paused queue holds only
for a level it can still land. Point (ii), a batch waiting on a comparison, a full run
or a confirmation, and every batch in a repo with no estimate yet, is ended at once, as
meant.

Did not fit the code: nothing found. One addition: `stackable` now refuses any batch
built alone, hold or no hold (the start commit would stack on one).

## Deploy

No store migration. `let_finish_minutes` defaults to 10 and needs no config; a project
that wants another value sets `defaults.let_finish_minutes` or its own. A queue file
written by this lander stays readable by the start commit's code.

## Notes for the lead

- Owed on Windows and macOS (nothing in them depends on Linux): `tests/test_critical_hold.py`,
  `tests/test_queue_settings.py`, `tests/test_queue_telling.py`, `tests/test_queue_stack.py`,
  `tests/test_settings.py`, `tests/test_project_settings.py`.
- Live step, the first real build at an alone level through a real queue: in the queue
  file, one `critical hold` `on` event, a `held` run for each batch that was running,
  `batch` `ended` events with the why `held for a critical build` for those ended, the
  alone batch's `built` event with `alone`, its `read` runs with `at_s`, and one `off`
  event after its landing. On the CI host, runs for the alone candidate's ref and for no
  other queue ref after the hold's start (let-finish batches' runs aside), and no new
  run on the target's ref but the alone batch's base or comparison. The two notices:
  the hold's start and its lift, each once, to the queue owner and the director.
