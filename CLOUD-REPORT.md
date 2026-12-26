effort: high

# Survivors built on the carry's merge during its check

Start commit: `eddffd4c6a63811db3e533b14f8a31adc74055e2` (Merge branch 'handoff-description').
Branch: `claude/cloud-lf-lander-idle`. All points are built. None was left as the code had it.
The start commit had none of this: `build_during_carry` returned as soon as any group waited.

## What was built, file by file

- `packages/rounds/src/moxi_rounds/batching.py`
  - New `_carry_group(queue, groups)`. It decides whether a short pass builds while groups wait, and which group it builds.
    - Every waiting group must have the role SURVIVORS and a source batch that belongs to no hunt (`Trees.hunting`). If any group fails that, nothing is built, as before. The docstring gives the reason: such groups are judged against the target's own head, and a base that hasn't landed would falsify that comparison.
    - It then asks `_goes_first` (with `idle=False`, as the pass did not start idle) and builds the first group that goes first and keeps a member `_grouped` builds (`started_idle=False`).
    - If no group goes first, the waiting members are stacked and the group is built at a later pass.
    - If a group goes first but `_grouped` leaves it no member, nothing is built. A full pass does not stack while groups wait either.
  - `build_during_carry` calls `_carry_group` and passes the chosen group to `stack`.
  - `stack` takes a new keyword `group`. A waiting group counts as members waiting, so `place_after` makes the missing merges.
    - After `place_after` it reads the queue again, takes the group's members from `regrouped()` and filters them through `_grouped`.
    - It builds on `place_after`'s batch and place with `on`, plus `source`, `role` and `group_id` from `group_fields`, as a full pass sets them.
    - It is the same code path as an ordinary stack: the same cap with its deciding-jobs count, nothing at a cap of 1, `stackable`, the source-group rule and one batch a pass.
  - The module docstring now describes the build at the last step of a short pass, in the paragraph on the short pass and in "Several batches". The `build_during_carry` and `stack` docstrings are updated.
- `packages/rounds/src/moxi_rounds/queue_file.py`: `Queue.trees` takes a batch's parent from `on` first, then `source`. The module docstring's **Trees** paragraph and `trees`' docstring now say so. They also say that only a survivors group built during a carry's check has both fields, and that no batch an older lander wrote has both, so older files read as before.
- `packages/rounds/tests/test_queue_carry_builds.py`: the new tests listed below, plus a module docstring line for them.
- `packages/rounds/README.md`: not foreseen in the brief. Its "While a carry's check runs" paragraph said the short pass builds only when "no group waits to be built", which is no longer true. It now names the survivors-group exception and its reason, and says what becomes of survivors on the merge.
- `packages/rounds/CHANGELOG.md`: one bullet under Unreleased.
- `queue_view.py` and `critical_hold.py` are unchanged (reasons below).

## Every place that reads `source` or `on` of a batch, with both set

- `Queue.trees` (queue_file): changed to `on` first, as above.
- `Queue.regrouped` (queue_file): marks a group built by its batch's `source`, whatever `on` says. That is correct for a group built on the merge.
- `Trees.hunting`, `hunts`, `beside_holder`, `beside_open`, `beside_tree`, `order`: all go by root, so a survivors batch now follows the batch it stands on.
- `cascade` (batching): reads `on`. Survivors on the carried batch end with it, either as "the batch below … ended" or with the merge given up, and their members wait as plain members. `end_batch` gets no groups there, as for any stack.
- `given_up` (batching): `batch.main` is the carried batch's merge, which `places` gives as that batch's place through `kept_merge`, so the batch is not given up while the carry holds. After the target moves again, the new merge differs and the batch ends. Covered by a test.
- `places` and `place_after`/`_stands_on` (batching): read `on` and `main` only. A batch on the merge has the carried batch's place as its `main`, so its place is its candidate.
- `regroups_of` (batching): for any batch with a `source` it names the remaining members as one group with no role, as for survivors on the head today. That holds, but while such a role-less group waits, rule 1 stops building during a carry. That is safe and the same as for any role-less group.
- `restart_groups` (batching): SURVIVORS is not among the restarted roles, as today.
- `refused_while_running` (batching): skips any batch with a `source`, as it does today for survivors on the head. Not asking for an early refusal is never unsafe.
- The red path (`red`): with `on` set it waits while the batch below runs, so no member is compared before the base lands. `below_carried` and the comparison then go by `on` and `main` as for any stack on a carried merge. `build` records no `comparison` for SURVIVORS, as today. Covered by a test.
- `decide` (red): reads `source` only for a confirmation's `initial`, which is not a survivors batch.
- `stack_beside`: refuses to stack on a batch with a `source`, as today.
- `stack`'s source-group rule: a survivors batch is checked for a hunt by its root, which is now the carried batch's root. A hunt there would need a source group running, and then nothing is built.
- `blocker` (batching): walks the `on` chain to name a conflicting member. That is correct for a batch on the merge.
- The carry of the batch itself (`main_change`, `carried_below`): its `main` is the merge, an ancestor of the target once the carried batch has landed, so a later carry reads `main..head` as for any batch.
- `clear_line` (batching): orders runs by `Trees.order`, which now puts a survivors batch after the batch it stands on.
- `critical_hold.decide`: ends a batch whose `on` was ended by the hold. That is correct with `source` also set.
- `queue_view._stacked`: says ", on <id>'s merge", which is right.
- `queue_view` stack-cap line (`not any(one.source …)`): left unchanged. It omits the cap line while any source batch runs. That is the same text as today for a survivors batch on the head, so it is not wrong for this batch in particular.
- `queue_view.beside_line` (`tree[-1].source`): matches what `stack_beside` does, unchanged.

## Tests added (test_queue_carry_builds.py)

Tests marked * were confirmed red at the start commit. Eight others also fail there, only because they share the setup that builds survivors on the merge. `test_an_older_file_…` passes at the start commit, as it must.

- * `test_survivors_of_a_batch_on_the_merge_are_built_on_the_merge_during_the_check`: the survivors' batch has `source`, `role`, `group_id` and `on`, sits on the merge and is pushed. The check still runs, the carry worktree and branch stay at the merge, and it is in the carried batch's tree, not hunting.
- * `test_survivors_on_the_merge_land_by_fast_forward_once_the_check_is_green`: both land, main is the survivors' candidate, and the only check run is the carry's merge.
- * `test_a_refused_check_ends_the_survivors_with_it_and_they_are_built_on_the_head`: both batches end and the survivor waits in join order. It has no ejection, hold or merge failure on record. The next pass builds it on the target's head.
- * `test_a_build_behind_the_survivors_stacks_on_them_up_to_the_cap`: the next build stacks on the survivors' candidate, and the one after waits at the cap of 2.
- * `test_the_carried_batch_beside_a_hunt_keeps_the_survivors_on_it_after_it`: from queue-file events, the survivors on a beside batch come after it in `landing_order`, their root is the beside batch, and `behind` holds them. The old source-first rule would have given them a different root.
- `test_a_stack_on_the_batch_that_lost_its_member_ends_and_waits_for_the_survivors`: the stack ends as today, the survivors are built, and the stack's member is stacked on them at the next pass.
- `test_the_carried_batch_losing_a_member_ends_the_survivors_on_it_as_any_stack`: the check ends, both batches end, and the survivor is rebuilt on the head.
- `test_a_member_leaving_the_survivors_batch_has_the_rest_built_again_on_the_merge`: the second survivors batch has its source in the first and sits on the merge while the check still runs.
- `test_red_survivors_on_the_merge_wait_for_the_batch_below_before_they_are_judged`: rerun and failures are listed, then it waits on the batch below with no comparison, retest, ejection or hold. The batch below then lands.
- `test_main_moving_again_ends_the_survivors_on_the_old_merge_and_builds_them_on_the_new`.
- `test_while_any_other_group_waits_nothing_is_built_during_the_check[half|suspect|rest|each-alone|confirmation|no role]`.
- `test_which_waiting_group_a_short_pass_builds`: `_carry_group` on folded files covers plain survivors, survivors of a hunt, a survivor that runs alone, a group the pause keeps back, and a member at an earlier level waiting, which is stacked first.
- `test_at_one_batch_at_once_waiting_survivors_are_not_built_during_the_check`.
- `test_a_critical_hold_or_a_survivor_that_runs_alone_builds_nothing_during_the_check[held|runs alone]`.
- `test_while_paused_only_survivors_that_land_while_paused_are_built_during_the_check`.
- `test_a_new_lander_goes_on_with_the_survivors_on_the_merge_and_builds_none_twice`: after the lander is forgotten, the check restarts on the same merge, no batch is built twice, and both land.
- `test_an_older_file_of_source_groups_and_stacks_reads_its_trees_as_before`: roots equal the old source-first rule for every batch. Landing order, hunts and beside trees are as before, with and without a survivors tree.
- `test_a_survivors_group_beside_the_carried_batch_is_left_alone_and_nothing_is_built` passes unchanged. No existing test was changed, loosened, skipped or removed, and no test's claim changed.

## Suites run (packages/rounds, `-n 4`, umask 022, run as an ordinary user)

There are 46 files: every `test_queue_*.py`, `test_lander.py`, `test_critical_hold.py`, and every other file `git grep -l` finds naming `queue_file`, `batching` or `landing_order`. They ran in groups of three.

| Files | Result | Wall time |
|---|---|---|
| browser_page, build_count, check_wait | 93 passed | 6s |
| ci_refs, commission_kind, critical_hold | 142 passed | 26s |
| doctor, index_lock, kept_rows | 121 passed | 15s |
| kind_guards, lander, level_mark | 127 passed | 12s |
| level_notices, notice_owed, notice_passes | 145 passed | 12s |
| notice_timer, pass_record, queue_batch | 200 passed | 64s |
| queue_carry, queue_carry_builds, queue_file | 133 passed | 44s |
| queue_fold, queue_generated, queue_join | 57 passed | 13s |
| queue_kept, queue_levels, queue_local | 85 passed | 10s |
| queue_local_check, queue_main, queue_merge_faults | 137 passed | 52s |
| queue_read, queue_retest, queue_settings | 147 passed | 17s |
| queue_settled_files, queue_stack, queue_stack_rerun | 110 passed | 48s |
| queue_telling, queue_view_levels, retest_real_pytest | 110 passed | 28s |
| session_work, show, stall_scan | 107 passed | 10s |
| start_kind, sweep, throughput | 131 passed, 1 skipped | 11s |
| unfenced | 63 passed | 5s |

**Total: 1908 passed, 0 failed, 1 skipped, about 373 seconds.** The skip is `test_sweep.py:418`, which is Windows-only ("a synchronous folder watch is Windows'"). The rest of the package's suite was not run here, as instructed.

The new tests wait on gated background checks (threads). I ran `test_queue_carry_builds.py` five times under `-n 2`: 42 passed each time, in 32.5s, 34.0s, 30.0s, 30.5s and 30.0s.

## Static checks

- `uv run --locked moxi-dev check --static`: exit 0. Tags, refs, names, ruff, release, pronouns, machine, times, reads and starts all pass.
- `uv run --locked moxi-dev check --only lint`: exit 1, only because of the known deptry `_wmi` finding in `packages/moxi-dev/tests/test_kit.py:960`, which is not in my files. The rounds lint (import contracts and deptry) passes.

## Scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from eddffd4c6a63811db3e533b14f8a31adc74055e2 .`: exit 0, with no output beyond uv's deprecation warnings about its TLS setting. I also read the diff myself for home paths, machine or user names, tokens and keys, and found none. The scan was run again after this line was added, again with exit 0.

## Choices

- Minor: when a survivors group goes first but `_grouped` leaves it no member (paused with none that lands while paused, or a lone member that runs alone), nothing is built in that short pass. This is the reading that changes least: a full pass with a group waiting doesn't stack either. It forecloses nothing.
- Minor: when no group goes first, the members `take_batched` gives are stacked, as a full idle pass's `take` would take them all. They are not cut down to those strictly before the group. Forecloses nothing.
- Minor: a survivors batch on the merge that ends through `end_moved` (for example in `place_after` with listed failures and no place) names its members as a role-less group, as `regroups_of` does today for any source batch. While that group waits, nothing is built during the carry, and the next full pass builds it on the target's head. This is safe. It is only less eager.
- Minor: the survivors group and its members are re-read after `place_after`, since that step can end batches. If the group is gone by then, the pass builds nothing.
- I found no case where building survivors on the merge could land a build untested or out of order, lose a build, or blame one build for another's fault, so nothing was left out for safety.

## For the lead

- No deploy step, setting, migration, new event or new field. Queue files written before this read the same.
- The README edit is the one file the brief did not foresee. It was needed because the README stated the old rule.
- The commit message ends with `[skip ci]` and has no session link, as instructed.
