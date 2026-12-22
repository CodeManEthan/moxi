effort: high

# Cloud report: usage points as one percent of a window

Start commit: `5c1efcae1554473647340c092f1562ed313a7598` ("Merge branch 'flaky-comms-usage'"),
branch `claude/cloud-up-b4-points-share`. Build commit: `6ea9fc9a1f7e6adaf90987353266426c3c6d7755`.

The start commit had none of this: `points.py` still held the fixed bundle, its class fit
and interface 14's bundle names. Everything below was built here.

## What was built, file by file

All in `packages/usage`, one commit, 16 files.

- `src/moxi_usage/cost.py`: `size_bound` (moved from `reports._size`); `price_records(records,
  table)`, which groups stored rows by exact model, provider, speed, service tier, prompt-size
  bound and price period (each row looked up at its own `requested_at`), builds `Sums` with
  the per-request floors and unknown counts of `grouped`'s SQL, prices each group with
  `price`, and returns `RecordGroup`s with the classes their rows left null (less the write
  classes when a provider rule stood in); `TOKEN_CLASSES`, `CORE_CLASSES`, `WRITE_CLASSES`;
  a docstring paragraph on stored rows.
- `src/moxi_usage/reports.py`: `_Query.usage_account` and its `f.usage_account_id = ?`
  clause; `grouped(..., names=True)` adds `GROUP_CONCAT(DISTINCT r.unknown)` and keeps the
  named columns in each group's facts as `unknown` (off by default, so every other report's
  SQL is the start commit's); `_SpanRow`; `account_sums(usage_account, spans, *, env=None,
  table=None)` beside `harness_sums`: one connection, one query built once with its range
  set per span, one total per span with cost, unknown and unpriced counts, `complete`,
  rules, unpriced models, `absent_classes` and provenance; `_resume` uses `cost.size_bound`.
- `src/moxi_usage/points.py`: rewritten. Public shapes `ProvenancedNumber`, `PointBounds`,
  `WindowCost`, `JobUsagePoints`, `ProfileCost`, `UsagePointProfile`, `UsagePointJobs`,
  `Calibration`, `UsageWindowPoints`, `UsageAccountPoints`, `UsagePoints`, `WorkProfile`;
  `usage_points`, `job_usage_points`, `usage_point_jobs`, and `work_profiles` (the one
  function that decides what a profile holds). Sizes come only from `reports.account_sums`
  and `cost.price_records`; the fit is pooled; `MIN_INTERVALS = 5`, `MIN_QUANTA = 3.0`,
  `PROFILE_DAYS = 30`; states `ready`, `collecting`, `changed`, `incomplete-plan`,
  `plan-mismatch`, `no-window`, `models-unnamed`. No token split, class weight or bundle.
- `src/moxi_usage/cli.py` (points part only): one table per window length (5h, 7d, then
  others by minutes), columns account, harness, plan, used, left, burn, fills, evidence;
  `no usage reader` and `no such window` rows; the jobs line per label and harness; a note
  per unpriced model with its fix under both commands; one decimal; help texts.
- `src/moxi_usage/accounts.py`: `DOCUMENTED_COUNTERS = {}` and the allowance refusal in
  `_plan`/`_window`, naming the row, the window and the fix; the `usage_point` period check
  and `_period_minutes` removed.
- `src/moxi_usage/doctor.py`: the points row counts complete plans, accounts with no usage
  reader, attributed requests and window readings, and says when a rate collects.
- `src/moxi_usage/api.py`: docstring for interfaces 1 to 16, interface 14 retold, an
  interface 16 paragraph, the points section; `_HOMES` lists the new names.
- `src/moxi_usage/module.py`: `16` in `INTERFACES` and its comment.
- `README.md`: Usage points section, the three one-line limits, the `points` command, the
  doctor bullet, the Python example and the interface list.
- `CHANGELOG.md`: one new bullet at the top of Unreleased; the older bundle bullet is as it was.
- Tests: `test_points.py` (rewritten), `test_reports.py`, `test_accounts.py`,
  `test_doctor.py`, `test_page.py`, `test_room.py`.

## Tests and what each proves

Ruler (`tests/test_reports.py`):

| line of the brief | test |
|---|---|
| `price_records` over stored rows equals `grouped` over the index: several models, a tier at and above its bound, a service tier, a speed, a dated price period, a null in each class, a negative fresh input, a write with an unknown 1-hour part | `test_price_records_over_stored_rows_equal_grouped_over_the_index` |
| a stored row is looked up by the model asked for alone | `test_a_stored_row_is_looked_up_by_the_model_asked_for_alone` |
| a stored row with no model is unpriced, never 0 | `test_a_stored_row_with_no_model_is_unpriced_never_zero` |
| `size_bound` is the reports' bound | `test_the_size_bound_is_the_reports_bound` |
| `account_sums` reads only the named account's claimed rows over several spans, an empty one included | `test_account_sums_reads_only_the_named_accounts_claimed_rows` |
| every other report's output, `harness_sums` included, is unchanged | `test_account_sums_leaves_every_other_reports_output_as_it_was` |
| None or the same faults as `harness_sums` with no index, an older and a newer one | `test_account_sums_answers_as_harness_sums_with_no_index_an_older_or_a_newer_one` |
| a provider rule standing in for a write count is named, its rows not partial | `test_a_provider_rule_standing_in_for_a_write_count_is_named_and_not_partial` |

Points (`tests/test_points.py`):

| line of the brief | test |
|---|---|
| a job's, an interval's, a burn's and a profile's figure is the tracker's price times the rate | `test_a_jobs_an_intervals_a_burns_and_a_profiles_figure_are_the_trackers_price_times_the_rate` |
| two models with one token vector cost differently | `test_two_models_with_one_token_vector_cost_differently` |
| one job's rows cost differently on two accounts | `test_one_jobs_rows_cost_differently_on_two_accounts` |
| fresh window: used, left = 100 less it, while the rate collects, `measured`, equal bounds; stale gives unknown | `test_a_fresh_window_shows_used_and_left_while_the_rate_collects_and_a_stale_one_does_not` |
| left never below 0 | `test_left_is_never_below_zero` |
| concurrent jobs counted once through the account's flow | `test_concurrent_jobs_are_counted_once_through_the_accounts_flow` |
| a partial and an unpriced interval counted and left out | `test_a_partial_and_an_unpriced_interval_are_counted_and_left_out` |
| five intervals, one short | `test_five_intervals_are_needed_and_one_short_collects` |
| three points of movement, one short | `test_three_points_of_movement_are_needed` (two cases) |
| the bounds and their order | `test_the_bounds_and_their_order` |
| a climb from elsewhere | `test_a_climb_from_elsewhere_counts_only_through_the_pooled_rate`, `test_climbs_from_elsewhere_alone_give_no_rate` |
| `changed` | `test_three_new_climbs_that_dont_overlap_make_the_window_changed` |
| a new plan epoch | `test_a_new_plan_epoch_starts_the_rate_again` |
| a changed model table refits with no new epoch | `test_a_changed_model_table_refits_with_no_new_epoch` |
| unpriced: a job's size and cost, known after a price | `test_a_job_on_an_unpriced_model_has_no_cost_until_a_price_is_added` |
| unpriced: a profile, known after a price, the jobs text names it once with the fix | `test_a_profile_with_an_unpriced_job_is_unknown_on_every_window_until_a_price` |
| unpriced: an interval | `test_a_partial_and_an_unpriced_interval_are_counted_and_left_out` |
| unpriced: burn and fill, the text names the model once | `test_burn_with_unpriced_tokens_is_unknown_and_the_text_names_the_model_once` |
| an unpriced group with no tokens changes nothing | `test_an_unpriced_group_with_no_tokens_changes_nothing` |
| a partial job is an estimate naming its absent classes | `test_a_partial_job_is_an_estimate_naming_its_absent_classes` |
| a provider rule is named and not partial | `test_a_provider_rule_for_an_unknown_write_is_named_and_not_partial` |
| profiles: one per label and harness, two accounts share it, another harness untouched | `test_a_profile_is_one_label_on_one_harness_and_its_accounts_share_it` |
| no recorded tokens: unknown with count and date, known once over 30 days old | `test_a_job_with_no_recorded_tokens_makes_the_profile_unknown_until_it_is_old` |
| both reasons at once | `test_both_reasons_at_once` |
| `launch-failed` and `synthetic-error` left out, back in with a model's tokens | `test_runs_that_started_no_turn_are_left_out_unless_a_model_wrote_tokens` |
| any other outcome without tokens, `empty` included, counted | `test_a_run_of_any_other_outcome_without_tokens_is_a_job` (four cases) |
| stand-in rows are no model's tokens | `test_a_job_with_only_stand_in_rows_has_no_recorded_tokens` |
| a run with no end counted beside the figures, text and JSON | `test_a_run_with_no_end_is_counted_beside_the_figures` |
| `--since` | `test_since_sets_the_look_back_for_the_profile_the_runs_and_the_clearing_date` |
| a label with runs and no job keeps its row | `test_a_label_with_runs_and_no_job_still_has_its_row` |
| audit log keeps every run, classes and models, no size | `test_the_audit_log_keeps_every_run_with_classes_and_models_and_no_size` |
| the median is the typical | `test_the_median_is_the_profiles_typical` |
| Antigravity: both groups, rows of three made-up models (standing in for Claude, GPT and Gemini), `?` with the reason, another account still fits | `test_antigravity_groups_show_used_and_left_and_no_cost_while_another_account_fits` |
| no reader | `test_an_account_with_no_reader_has_nothing_known` |
| no such window, decided by the other window | `test_a_window_the_plan_lacks_has_no_share_and_its_table_says_so` |
| a reader with no reading and no plan window | `test_a_reader_with_no_reading_and_no_plan_window_shows_why_in_its_tables` |
| another window length | `test_a_window_of_another_length_has_a_table_after_5h_and_7d` |
| no index | `test_no_index_leaves_burn_unknown_and_used_and_left_known` |
| an index of another version | `test_an_index_of_another_version_is_refused_with_its_fix` |
| burn, fill capped at the reset | `test_burn_and_fill_capped_at_the_reset`, `test_fill_runs_out_before_a_late_reset` |
| every label case; no `model-blind` | `test_every_label_case`, `test_a_configured_price_labels_an_interval_and_a_burn`, `test_no_model_blind_tag_anywhere` |
| one decimal in text, full precision in JSON | `test_text_has_one_decimal_and_json_full_precision` |
| no size, rate, bundle or dollar in text or JSON (whole JSON walked) | `test_neither_text_nor_json_carries_a_size_a_rate_a_bundle_or_a_dollar` |
| the commands print text and JSON; a collecting window reads as its state | `test_the_commands_print_text_and_json`, `test_a_collecting_window_reads_as_its_state_in_the_table` |
| `points.py` holds no token split, class weight or bundle, nor `api.__all__` | `test_points_holds_no_token_split_class_weight_or_bundle` |
| interface 16 loads with the new shapes | `test_interface_16_loads_with_the_new_shapes` |
| kept, turned to the new values | `test_climbs_keep_usage_page_behavior_and_planner_partitions_real_resets`, `test_detected_plan_from_open_epoch_calibrates_without_configured_plan`, `test_a_stored_epoch_with_an_old_allowance_is_read_and_the_allowance_ignored`, `test_a_read_window_with_no_length_makes_the_account_figure_unknown`, `test_a_spend_limit_with_no_length_leaves_the_account_figure_as_it_was`, `test_the_account_figure_takes_every_window_even_when_the_output_is_filtered`, `test_points_since_uses_the_historical_local_offset`, `test_an_allowance_in_config_is_refused` |

Others:

- `tests/test_accounts.py`: `test_an_allowance_in_an_undocumented_unit_is_refused_naming_the_row_window_and_fix`
  (`usage_point`, `credit`, `x`); `test_an_allowance_is_refused_on_a_row_the_core_list_decides`;
  the bad-rows case and `test_alternate_home_and_plan_are_checked_and_fingerprinted` turned
  to the refusal and to a plan with no allowance.
- `tests/test_doctor.py`: `test_the_points_row_says_what_evidence_there_is_without_a_bundle`.
- `tests/test_page.py`: `test_usage_offers_interfaces_1_to_16_and_no_other` (16 loads, 18 does not).
- `tests/test_room.py`: the interface set pin with 16, and `interface=16` loads.

Removed, each holding for the bundle alone or replaced by a test above:

| removed test | reason |
|---|---|
| `test_bundle_v1_is_fixed_and_one_whole_bundle_is_one_point` | the bundle is gone |
| `test_partial_and_empty_vectors_keep_absent_classes_out_of_the_sum` | the bundle's vector sum; partial sums are now the tracker's (`test_a_partial_job_is_an_estimate_naming_its_absent_classes`) |
| `test_reader_identities` | the bundle's reader identities |
| `test_negative_reader_identity_is_a_contract_error_and_other_classes_count` | the bundle's reader; a negative fresh input is now floored by the tracker (`test_price_records_over_stored_rows_equal_grouped_over_the_index`) |
| `test_class_fit_publishes_scaled_per_class_rates` | the per-class fit is gone |
| `test_ill_conditioned_class_mix_falls_back_to_pooled_single_rate` | the per-class fit and its fall-back are gone |
| `test_interface_14_exports_the_bundle_and_planner_names` | those names leave the interface; replaced by `test_interface_16_loads_with_the_new_shapes` |
| `test_plan_allowance_keeps_period_and_reset_anchor` | allowances are refused |
| `test_usage_point_allowance_without_reset_anchor_does_not_invent_used_flow` | the `usage_point` allowance path is gone |
| `test_provider_unit_allowance_stays_unknown_without_a_documented_counter` | an undocumented unit is now refused at load (test_accounts) |
| `test_allowance_period_must_match_and_future_anchor_rolls_back` | allowances are refused |
| `test_provider_allowance_does_not_hide_percent_calibration_state` | allowances are refused |
| `test_no_index_leaves_burn_and_allowance_use_unknown` | allowance use is gone; replaced by `test_no_index_leaves_burn_unknown_and_used_and_left_known` |
| `test_the_text_table_names_the_absent_classes` | the old table; absent classes are now in `test_a_partial_job_is_an_estimate_naming_its_absent_classes` |
| `test_points_cli_text_and_json` | the old output; replaced by `test_the_commands_print_text_and_json` |
| `test_provenance_rules_refuse_empty_or_mixed_measured_labels` | folded into `test_every_label_case` (same checks) |
| `test_stale_provider_percent_does_not_publish_point_headroom` | replaced by `test_a_fresh_window_shows_used_and_left_while_the_rate_collects_and_a_stale_one_does_not` |
| `test_fill_pace_age_bounds_and_reasons_are_in_json_and_real_text` | replaced by the burn and fill tests and `test_the_commands_print_text_and_json` |
| `test_scalar_uses_every_windows_conservative_left_even_when_output_is_filtered` | renamed `test_the_account_figure_takes_every_window_even_when_the_output_is_filtered` |
| `test_a_climb_from_another_machine_leaves_the_account_points`, `test_unindexed_climbs_widen_bounds_and_count_in_the_pooled_rate` | replaced by `test_a_climb_from_elsewhere_counts_only_through_the_pooled_rate` |
| `test_climbs_from_another_machine_alone_give_no_rate` | renamed `test_climbs_from_elsewhere_alone_give_no_rate` |
| `test_partial_interval_stays_evidence_but_does_not_enter_fit` | replaced by `test_a_partial_and_an_unpriced_interval_are_counted_and_left_out` |
| `test_public_usage_points_calibrates_five_same_epoch_climbs_from_whole_account_flow` | replaced by `test_five_intervals_are_needed_and_one_short_collects` |
| `test_public_usage_points_withholds_a_rate_after_three_disjoint_new_climbs` | replaced by `test_three_new_climbs_that_dont_overlap_make_the_window_changed` |
| `test_recent_jobs_are_summed_by_rows_and_profiled_as_local_only` | replaced by the profile tests |
| `test_usage_offers_interfaces_1_to_15_and_no_other` (test_page) | renamed `..._1_to_16_...` |

## Suites run

All as a non-root user with umask 022, bounded by `timeout`.

- Changed files on the final code, one at a time: test_points 62 passed (3.6 s),
  test_reports 104 (2.3 s), test_accounts 33 (4.4 s), test_doctor 40 (5.1 s), test_page
  133 (9.3 s), test_room 42 (1.4 s); also test_cost 12 (0.1 s), test_cli 15 (0.9 s).
- Whole `packages/usage` suite, default tiers, final code, `-n 4`: **2116 passed, 3 skipped
  in 27.4 s**.
- With the slow tier too (`-m "not browser"`, `-n 4`, before the last three changes):
  2138 passed, 10 failed, 6 skipped, 1 xfailed in 176 s. The 10 failures are all in
  `tests/test_bench.py`, timing budgets on a machine too slow for them: run serially, the
  start commit fails 12 of the same benches (some by more, for example a nothing-changed pass
  at 822 ms against 600) and the branch 9. The first-pass-after-upgrade bench also fails
  a schema comparison at the start commit itself. None touches points.
- Browser tests (`-m browser`, Chromium through a symlink folder as `PLAYWRIGHT_BROWSERS_PATH`):
  **188 passed in 864 s**. This ran before the last three changes (`grouped`'s `names`
  switch, the query built once in `account_sums`, the jobs note); the default suite was run
  again after them.
- `uv run --locked moxi-dev check --static` on the final code: exit 0 (tags, refs, names,
  ruff, renames, release, pronouns, machine, times, reads pass; 385 s). An earlier run
  found one `MX3` (a connection named `connection` in test_reports), fixed.
- `uv run --locked moxi-dev check --only lint`: exit 1, only deptry's known `_wmi` finding in
  `packages/moxi-dev/tests/test_kit.py`; usage's own lint passes.

Five runs of the report timing benches (`daily`, `terms` by model/day/month, the 6,000-
request agent), serial, each failing number in ms against its budget:

- start commit run 1: 357 < 300, 311 < 300, 308 < 300; 3 failed, 4 passed, 25 deselected in 80.36s (0:01:20)
- start commit run 2: 319 < 300, 309 < 300, 325 < 300, 234 < 150; 4 failed, 3 passed, 25 deselected in 79.75s (0:01:19)
- start commit run 3: 307 < 300, 321 < 300, 328 < 300, 327 < 300, 161 < 150; 5 failed, 2 passed, 25 deselected in 79.90s (0:01:19)
- start commit run 4: 320 < 300, 315 < 300, 318 < 300; 3 failed, 4 passed, 25 deselected in 80.22s (0:01:20)
- start commit run 5: 433 < 300, 313 < 300, 311 < 300, 168 < 150; 4 failed, 3 passed, 25 deselected in 82.39s (0:01:22)
- branch (GROUP_CONCAT in all reports) run 1: 312 < 300, 334 < 300, 348 < 300, 327 < 300, 169 < 150; 5 failed, 2 passed, 25 deselected in 77.04s (0:01:17)
- branch (GROUP_CONCAT in all reports) run 2: 441 < 300, 319 < 300, 460 < 300, 183 < 150; 4 failed, 3 passed, 25 deselected in 80.49s (0:01:20)
- branch (GROUP_CONCAT in all reports) run 3: 470 < 300, 330 < 300, 319 < 300, 320 < 300, 161 < 150; 5 failed, 2 passed, 25 deselected in 85.50s (0:01:25)
- branch (GROUP_CONCAT in all reports) run 4: 315 < 300, 474 < 300, 327 < 300, 161 < 150; 4 failed, 3 passed, 25 deselected in 82.44s (0:01:22)
- branch (GROUP_CONCAT in all reports) run 5: 311 < 300, 315 < 300, 345 < 300, 161 < 150; 4 failed, 3 passed, 25 deselected in 78.44s (0:01:18)
- branch (final) run 1: 313 < 300, 313 < 300, 320 < 300, 163 < 150; 4 failed, 3 passed, 25 deselected in 74.31s (0:01:14)
- branch (final) run 2: 338 < 300, 303 < 300, 315 < 300, 170 < 150; 4 failed, 3 passed, 25 deselected in 76.73s (0:01:16)
- branch (final) run 3: 305 < 300, 325 < 300, 308 < 300, 314 < 300, 170 < 150; 5 failed, 2 passed, 25 deselected in 73.40s (0:01:13)
- branch (final) run 4: 305 < 300, 416 < 300, 304 < 300, 315 < 300, 155 < 150; 5 failed, 2 passed, 25 deselected in 77.17s (0:01:17)
- branch (final) run 5: 418 < 300, 366 < 300, 413 < 300, 202 < 150; 4 failed, 3 passed, 25 deselected in 79.53s (0:01:19)

The start commit's numbers and the branch's overlap: the benches miss their budgets on this
machine either way. The first five branch runs had `GROUP_CONCAT` in every report's query;
it is now asked for by `account_sums` alone, so the other reports run the start commit's
SQL, and the second five are of that.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from 5c1efcae1554473647340c092f1562ed313a7598 .`
over the build commit: **exit 0**, no finding printed (its only output was uv's environment
build lines). A read of the diff for home paths, machine and user names, tokens, keys and
real model ids found none. The scan is run again over both commits before the push.

## Every line that pins or names interface 16

File:line, then the line (test_page.py:385 is the not-loading pin, 18):

```
packages/usage/CHANGELOG.md:17  interface 16 exports the new shapes, and interfaces 14 and 15 load with them; the
packages/usage/README.md:1747  # interface 16: modules.load("usage", interface=16)
packages/usage/README.md:1755  usage offers interfaces 1 to 16. Interface 2 is interface 1 plus those four: a limits
packages/usage/README.md:1783  Interface 16 gives usage points their present shape (see Usage points): a point is one
packages/usage/README.md:1789  `NormalizedTokenVector` are retired: what 14 added has 16's shape under 14 and 15 too,
packages/usage/src/moxi_usage/api.py:1  """usage's interfaces 1 to 16, the module other Moxi modules import (`moxi_usage.api`).
packages/usage/src/moxi_usage/api.py:39  and their result types, which now have interface 16's shape.
packages/usage/src/moxi_usage/api.py:43  Interface 16 gives the usage points their present shape: a point is one percent of one
packages/usage/src/moxi_usage/api.py:48  and 15 as well. A caller that reads usage points loads usage with `interface=16`.
packages/usage/src/moxi_usage/api.py:144  Usage points (under interface 16; `moxi_usage.points`):
packages/usage/src/moxi_usage/module.py:25  #: `signin_states` and `SigninResult`. Interface 16 gives the usage points their present
packages/usage/src/moxi_usage/module.py:46  16,
packages/usage/tests/test_page.py:377  def test_usage_offers_interfaces_1_to_16_and_no_other():
packages/usage/tests/test_page.py:380  assert module.INTERFACES == {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16}
packages/usage/tests/test_page.py:381  for interface in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16):
packages/usage/tests/test_page.py:385  assert not modules.load("usage", interface=18).ok
packages/usage/tests/test_page.py:386  # what interface 16 gives is the usage points' present shape
packages/usage/tests/test_points.py:934  def test_interface_16_loads_with_the_new_shapes():
packages/usage/tests/test_points.py:935  assert 16 in module.INTERFACES
packages/usage/tests/test_points.py:936  found = modules.load("usage", interface=16)
packages/usage/tests/test_room.py:523  assert module.INTERFACES == {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16}
packages/usage/tests/test_room.py:534  assert modules.load("usage", interface=16).ok
```

## Readings A to L

- **A** Interfaces 14 and 15 stay in `INTERFACES`; `module.py` and `api.py` say what 14 added
  has 16's shape under 14 and 15 too (README the same). Minor; forecloses nothing.
- **B** Absent classes use `input`, `cache_read`, `cache_write`, `cache_write_1h`, `output`
  (`cost.TOKEN_CLASSES`) for index and stored rows; `ProvenancedNumber` refuses any other
  name. Where a rule stood in, the two write names are dropped from absent, in
  `price_records` and in `account_sums`' rows. Minor; forecloses nothing.
- **C** `_groups_size`: an unpriced group holding tokens or unknown-count rows makes the sum
  unknown; one holding neither changes nothing. Minor.
- **D** `configured` is set for every sum (job, interval, burn) when a group's facts come
  from a `[[model]]` row with a price field: from the `provenance` layer of `account_sums`'
  rows and of `price_records`' facts. Minor.
- **E** Typical is the pooled rate, all complete movement over all complete size. A
  least-squares line through zero was not chosen: it weighs each interval by its size
  squared, so one large interval decides it, while the pooled ratio is the estimate when
  movement's noise grows with size, as a count's does. Conservative is the highest of the
  pooled rate widened by the summed quanta and each flowing climb's own rate widened by its
  quantum; optimistic is the lowest flowing climb's rate narrowed by its quantum (pooled if
  none). Each is clamped so conservative >= typical >= optimistic. Minor; a later fit can
  replace `_fit` alone.
- **F** `<synthetic>` rows are no model's tokens: they don't bring a `launch-failed` or
  `synthetic-error` run back in, and a job with only such rows has no recorded tokens. Minor.
- **G** `--since` sets the look-back from it to now, for the profile, for the runs with no end
  (by start) and for the clearing date (job end plus that length). Minor.
- **H** A label and harness with runs and no job keeps its row: `0 jobs`, `?`, and why. Minor.
- **I** A window of another length (Muse's) gets a table after 5h and 7d, headed by its
  minutes (`180m windows`), with only the accounts that have it. Minor.
- **J** An account with a reader and neither a reading nor a plan window gets stand-in 5h and
  7d windows from `windows.READERS`, state `no-window`, shown as `?` with `no reading and no
  plan window`, not `no such window`. A new calibration state name; forecloses nothing.
- **K** A stored epoch with an old allowance is read without a fault and the allowance
  ignored (`_epoch_plan`). Removing the allowance from config changes the plan's fingerprint,
  so a new epoch begins and the window's rate collects again: the CHANGELOG says so. Minor.
- **L** `DOCUMENTED_COUNTERS: Mapping[tuple[str, str], str] = {}` in `accounts.py`, keyed by
  harness and unit; the refusal reads it there and nowhere else. Minor.

Other decisions: harness names in text come from `moxi.harnesses.display_name` ("Claude
Code", "Codex"); `WindowCost` and `ProfileCost` carry `account_name`; rule names go into
`uncertainty` and are not printed in text marks; Antigravity's groups get state
`models-unnamed`; rates are worked out once per call per account window, in one
`account_sums` read each; `points jobs` reads windows from the stored readings and pulls no
limits; `account_sums`' rows add `absent_classes`, `unpriced_unknown_rows` and
`provenance`; the jobs text gives the unpriced model's fix once below the rows, as `points`
does. None is major or forecloses anything.

## Design misfits

- `MIN_QUANTA = 3` cannot bind with real climbs: `spend.climb_pairs` makes a climb only at
  3 percentage points (`CLIMB_POINTS`), so one complete interval already has 3. The
  tests reach it by patching `climb_pairs`.
- The calibration reads the last two days of readings only (as at the start commit). A 7d
  window seldom has five climbs in two days, so it collects for a long time. Not changed here.
- The brief's Antigravity test wants Claude, GPT and Gemini rows; real model ids are barred
  in tests, so three made-up models of two made-up providers stand in.
- The brief's text sample shows `Claude`; the harness display name is `Claude Code`.
- Antigravity and the stand-in windows needed calibration states the design doesn't name
  (`models-unnamed`, `no-window`).
- At the start commit `points` took about 140 s on the large index below; I did not
  profile the old code. The new one reads each window's intervals in one `account_sums` call.

## Speed

A made-up index of 200,000 claimed requests over 28 days on two codex accounts, 60 climbs in
each window (5h and 7d) inside the two days calibration reads, 300 queued runs; three runs
each, same machine, nothing else running:

| command | start commit | branch |
|---|---|---|
| `moxi usage points --no-pull --no-pass` | 139.9 s, 144.1 s, 149.5 s | 0.43 s, 0.42 s, 0.41 s |
| `moxi usage points jobs` | 0.14 s, 0.15 s, 0.17 s | 0.36 s, 0.35 s, 0.33 s |

`points jobs` is about 2.3 times slower, under a second. It now needs every account's rates,
which the old one didn't: a profile of one run (0.38 s) gives 0.11 s to the four windows'
`account_sums` (240 grouped reads), 0.06 s to `work_profiles` (of which `price_records`, 300
jobs, 0.05 s), 0.06 s to loading accounts and 0.07 s to importing `points`. Each rate is
worked out once per call. Building the query per span read the shown time zone 240 times
(0.08 s); `account_sums` now builds it once and sets only the range.

## The real commands in a scratch home

HOME, MOXI_HOME and every XDG folder in a fresh temporary folder (shown as `$SCRATCH`), data
written by a script on `tests/test_points.py`'s helpers, times counted back from the run.
Accounts: Work (codex, 5h ready, 7d collecting), Side (claude, collecting), Agy
(Antigravity, both groups), Open (opencode, no reader); the implicit Muse, Grok and Pi
accounts appear as usual. Runs: `check` on codex (two jobs, one run with no end), `review`
on claude (two jobs, one on `example-model-unpriced`, one launch that failed and is left
out). Prices of `example-model-a` and `-b` come from `[[model]]` rows, so figures are
`configured`.

`moxi usage points --no-pull --no-pass`:

```
5h windows
account  harness  plan  used  left  burn  fills  evidence
Work  Codex  Team  18.0 [measured]  82.0 [measured]  0.7/h [configured, estimate, local-only]  resets first  age 1m, reset 2026-12-22 11:16:50, provider pace 22.1%/h [measured]; ready: 5 intervals, 0 left out, 18.0 points of movement
Side  Claude Code  Team  27.0 [measured]  73.0 [measured]  collecting  collecting  age 1m, reset 2026-12-22 12:16:50, provider pace 21.0%/h [measured]; collecting: 2 intervals, 0 left out, 7.0 points of movement; needs 5 complete intervals and 3 percentage points of movement
Agy  Antigravity  Pro  20.0 [measured]  80.0 [measured]  models-unnamed  models-unnamed  age 1m, reset 2026-12-22 11:16:50, provider pace ? [measured]; models-unnamed: 0 intervals, 0 left out, 0.0 points of movement; Antigravity names no models for the group
Agy [3p]  Antigravity  Pro  45.0 [measured]  55.0 [measured]  models-unnamed  models-unnamed  age 1m, reset 2026-12-22 11:16:50, provider pace ? [measured]; models-unnamed: 0 intervals, 0 left out, 0.0 points of movement; Antigravity names no models for the group
Open  OpenCode  Team  ?  ?  ?  ?  no usage reader
Muse Code  Muse Code  incomplete  no such window
Grok Build  Grok Build  incomplete  no such window
Pi  Pi  incomplete  ?  ?  ?  ?  no usage reader

7d windows
account  harness  plan  used  left  burn  fills  evidence
Work  Codex  Team  12.0 [measured]  88.0 [measured]  collecting  collecting  age 1m, reset 2026-12-25 09:16:50, provider pace 6.0%/h [measured]; collecting: 0 intervals, 0 left out, 0.0 points of movement; needs 5 complete intervals and 3 percentage points of movement
Side  Claude Code  Team  41.0 [measured]  59.0 [measured]  collecting  collecting  age 1m, reset 2026-12-26 09:16:50, provider pace ? [measured]; collecting: 0 intervals, 0 left out, 0.0 points of movement; needs 5 complete intervals and 3 percentage points of movement
Agy  Antigravity  Pro  20.0 [measured]  80.0 [measured]  models-unnamed  models-unnamed  age 1m, reset 2026-12-24 09:16:50, provider pace ? [measured]; models-unnamed: 0 intervals, 0 left out, 0.0 points of movement; Antigravity names no models for the group
Agy [3p]  Antigravity  Pro  45.0 [measured]  55.0 [measured]  models-unnamed  models-unnamed  age 1m, reset 2026-12-24 09:16:50, provider pace ? [measured]; models-unnamed: 0 intervals, 0 left out, 0.0 points of movement; Antigravity names no models for the group
Open  OpenCode  Team  ?  ?  ?  ?  no usage reader
Muse Code  Muse Code  incomplete  ? [measured]  ? [measured]  no-window  ?  age ?, reset ?, provider pace ? [measured]; no-window: 0 intervals, 0 left out, 0.0 points of movement; no reading and no plan window
Grok Build  Grok Build  incomplete  ? [measured]  ? [measured]  no-window  ?  age ?, reset ?, provider pace ? [measured]; no-window: 0 intervals, 0 left out, 0.0 points of movement; no reading and no plan window
Pi  Pi  incomplete  ?  ?  ?  ?  no usage reader
[exit 0]
```

`moxi usage points jobs`:

```
check on Codex, 2 jobs: Work 5h typical 3.5 of 100 (range 3.2-3.8) [configured, estimate, local-only]; Work 7d ? (needs 5 complete intervals and 3 percentage points of movement); Side 5h ? (needs 5 complete intervals and 3 percentage points of movement); Side 7d ? (needs 5 complete intervals and 3 percentage points of movement); Agy 5h ? (Antigravity names no models for the group); Agy 7d ? (Antigravity names no models for the group); Agy [3p] 5h ? (Antigravity names no models for the group); Agy [3p] 7d ? (Antigravity names no models for the group); Open ? (no usage reader); Muse Code 7d ? (no reading and no plan window); Grok Build 7d ? (no reading and no plan window); Pi ? (no usage reader); 1 run has no end recorded
review on Claude Code, 2 jobs: ? (1 job used example-model-unpriced, which has no price)
note: example-model-unpriced has no price, so a figure it meant is unknown; add its published price to the model table (`moxi usage prices update`, or a `[[model]]` row in usage's config)
[exit 0]
```

`moxi usage points --no-pull --no-pass --usage-account work --json`:

```json
{
  "now": 1797931012.6407118,
  "accounts": [
    {
      "id": "work",
      "name": "Work",
      "harness": "codex",
      "plan": {
        "tier": "Team",
        "windows": [
          {
            "id": "codex",
            "name": "5h",
            "minutes": 300
          },
          {
            "id": "codex",
            "name": "7d",
            "minutes": 10080
          }
        ],
        "provider_plan_id": null,
        "source": "configured",
        "observed_at": null,
        "fingerprint": "192d4ca25f7d2d95acf3424db606ccf3b82b4d8174bbb797e404bf3bd16ced7b",
        "complete": true
      },
      "plan_epoch_id": 1,
      "windows": [
        {
          "limit_id": "codex",
          "name": "5h",
          "window_minutes": 300,
          "used_percent": 18.0,
          "resets_at": 1797938210.0,
          "reading_age_s": 62.64071178436279,
          "provider_percent_per_hour": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 22.114285714285714
          },
          "usage_points_used": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 18.0
          },
          "usage_points_left": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 82.0
          },
          "usage_points_left_conservative": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 82.0
          },
          "usage_points_left_optimistic": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 82.0
          },
          "burn_per_hour": {
            "provenance_labels": [
              "configured",
              "estimate",
              "local-only"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 0.7499999999999999
          },
          "burn_per_hour_conservative": {
            "provenance_labels": [
              "configured",
              "estimate",
              "local-only"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 1.3148148148148147
          },
          "burn_per_hour_optimistic": {
            "provenance_labels": [
              "configured",
              "estimate",
              "local-only"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 0.3944444444444444
          },
          "fills_at": {
            "provenance_labels": [
              "configured",
              "estimate",
              "local-only"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 1797938210.0
          },
          "fill_reason": "resets first",
          "calibration": {
            "state": "ready",
            "intervals": 5,
            "partial_intervals": 0,
            "quanta": 18.0,
            "span_s": 3000.0,
            "reasons": [],
            "unpriced_models": []
          }
        },
        {
          "limit_id": "codex",
          "name": "7d",
          "window_minutes": 10080,
          "used_percent": 12.0,
          "resets_at": 1798190210.0,
          "reading_age_s": 62.64071178436279,
          "provider_percent_per_hour": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 6.0
          },
          "usage_points_used": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 12.0
          },
          "usage_points_left": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 88.0
          },
          "usage_points_left_conservative": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 88.0
          },
          "usage_points_left_optimistic": {
            "provenance_labels": [
              "measured"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "value": 88.0
          },
          "burn_per_hour": {
            "provenance_labels": [
              "configured",
              "estimate",
              "local-only"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "unknown": [
              "value"
            ]
          },
          "burn_per_hour_conservative": {
            "provenance_labels": [
              "configured",
              "estimate",
              "local-only"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "unknown": [
              "value"
            ]
          },
          "burn_per_hour_optimistic": {
            "provenance_labels": [
              "configured",
              "estimate",
              "local-only"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "unknown": [
              "value"
            ]
          },
          "fills_at": {
            "provenance_labels": [
              "configured",
              "estimate",
              "local-only"
            ],
            "uncertainty": [],
            "absent_classes": [],
            "unknown": [
              "value"
            ]
          },
          "fill_reason": "burn is unknown: needs 5 complete intervals and 3 percentage points of movement",
          "calibration": {
            "state": "collecting",
            "intervals": 0,
            "partial_intervals": 0,
            "quanta": 0,
            "span_s": null,
            "reasons": [
              "needs 5 complete intervals and 3 percentage points of movement"
            ],
            "unpriced_models": []
          }
        }
      ],
      "usage_points_left": {
        "provenance_labels": [
          "measured"
        ],
        "uncertainty": [],
        "absent_classes": [],
        "value": 82.0
      },
      "deciding_window": "5h",
      "reason": null
    }
  ],
  "notes": [],
  "unpriced_models": []
}
```

`moxi usage points jobs --work check --json`, its profile (each cost on one line) and one
observation:

```
{
  "work": "check",
  "harness": "codex",
  "jobs": 2,
  "costs": [
    {"usage_account": "work", "account_name": "Work", "limit_id": "codex", "window": "5h", "window_minutes": 300, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 3.4859154929577465}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 6.111111111111112}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 1.8333333333333335}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 3.1690140845070425}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 5.555555555555556}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 1.666666666666667}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 3.8028169014084505}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 6.666666666666667}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "value": 2.0}}, "reason": null},
    {"usage_account": "work", "account_name": "Work", "limit_id": "codex", "window": "7d", "window_minutes": 10080, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "needs 5 complete intervals and 3 percentage points of movement"},
    {"usage_account": "side", "account_name": "Side", "limit_id": "plan", "window": "5h", "window_minutes": 300, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "needs 5 complete intervals and 3 percentage points of movement"},
    {"usage_account": "side", "account_name": "Side", "limit_id": "plan", "window": "7d", "window_minutes": 10080, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "needs 5 complete intervals and 3 percentage points of movement"},
    {"usage_account": "agy", "account_name": "Agy", "limit_id": "gemini", "window": "5h", "window_minutes": 300, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "Antigravity names no models for the group"},
    {"usage_account": "agy", "account_name": "Agy", "limit_id": "gemini", "window": "7d", "window_minutes": 10080, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "Antigravity names no models for the group"},
    {"usage_account": "agy", "account_name": "Agy", "limit_id": "3p", "window": "5h", "window_minutes": 300, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "Antigravity names no models for the group"},
    {"usage_account": "agy", "account_name": "Agy", "limit_id": "3p", "window": "7d", "window_minutes": 10080, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "Antigravity names no models for the group"},
    {"usage_account": "open", "account_name": "Open", "limit_id": null, "window": null, "window_minutes": null, "typical": {"typical": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "no usage reader"},
    {"usage_account": "muse", "account_name": "Muse Code", "limit_id": "allowance", "window": "7d", "window_minutes": 10080, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "no reading and no plan window"},
    {"usage_account": "grok", "account_name": "Grok Build", "limit_id": "credits", "window": "7d", "window_minutes": 10080, "typical": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["configured", "estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "no reading and no plan window"},
    {"usage_account": "pi", "account_name": "Pi", "limit_id": null, "window": null, "window_minutes": null, "typical": {"typical": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "low": {"typical": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "high": {"typical": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "conservative": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}, "optimistic": {"provenance_labels": ["estimate", "local-only"], "uncertainty": [], "absent_classes": [], "unknown": ["value"]}}, "reason": "no usage reader"},
  ],
  "unpriced_jobs": 0,
  "unpriced_models": [],
  "no_token_jobs": 0,
  "no_end_runs": 1,
  "left_out_runs": 0,
  "reason": null,
  "unknown": ["no_tokens_clear_at"],
}

observation (check-1): {"run_id": "check-1", "work": "check", "harness": "codex", "usage_account_id": "work", "model": "example-model-a", "started_at": 1797913010.0, "ended_at": 1797913610.0, "outcome": "done", "telemetry_state": "complete", "in_profile": true, "state": "complete", "unpriced_models": [], "absent_classes": [], "source_observations": [{"source_request_key": "k0", "source_generation": "g", "requested_at": 1797913020.0, "model": "example-model-a", "service_tier": null, "speed": null, "tokens": {"input": 236000, "cache_read": 200000, "cache_write": 16000, "cache_write_1h": 0, "output": 4000}, "completeness": "complete"}, {"source_request_key": "k1", "source_generation": "g", "requested_at": 1797913310.0, "model": "example-model-a", "service_tier": null, "speed": null, "tokens": {"input": 59000, "cache_read": 50000, "cache_write": 4000, "cache_write_1h": 0, "output": 1000}, "completeness": "complete"}]}
since: 1795339012.9298546; observations: 3
```

The allowance refused (`allowance = 500, unit = "credit"` added to Work's 5h window), from
`moxi usage points --no-pull --no-pass` and then `moxi usage accounts`:

```
moxi usage points: $SCRATCH/moxi/config/usage/config.toml: key 'usage_account': row 1 (id 'work') has plan window 1 ('5h') with an allowance in 'credit', which no documented codex provider counter counts; fix: remove allowance and unit from plan window 1 of usage account 'work', with its period and reset_anchor
[exit 2]
moxi usage: $SCRATCH/moxi/config/usage/config.toml: key 'usage_account': row 1 (id 'work') has plan window 1 ('5h') with an allowance in 'credit', which no documented codex provider counter counts; fix: remove allowance and unit from plan window 1 of usage account 'work', with its period and reset_anchor
[exit 2]
```

Doctor's points row (`moxi doctor usage`):

```
ok    usage  points  4 of 7 accounts have complete plans, 2 have no usage reader; 13 attributed requests and 21 attributed window readings (a window's rate collects until 5 complete intervals and 3 percentage points of movement)
```

### One job's cost by hand

`check-1` on Work's 5h window. Prices of `example-model-a` from the `[[model]]` row:
input $1.00, cache read $0.10, 5-minute cache write $1.25, output $5.00 per million.

- Row k0: 236,000 inclusive input = 20,000 fresh + 200,000 cache read + 16,000 cache write;
  4,000 output. 20,000 x 1.00 + 200,000 x 0.10 + 16,000 x 1.25 + 4,000 x 5.00 = 20,000 +
  20,000 + 20,000 + 20,000 = 80,000 per million = $0.080.
- Row k1, a quarter of k0: $0.020. The job: **$0.100**.
- The rate, from Work's five complete 5h intervals: movement 3 + 4 + 3 + 5 + 3 = 18; flow
  $0.080 + $0.096 + $0.080 + $0.240 (15 units of example-model-b at $0.012 and 15 of
  example-model-a at $0.004) + $0.072 = $0.568. Typical 18 / 0.568 = 31.690 points per dollar.
- Typical cost 0.100 x 31.690 = **3.169**, the profile's `low.typical` (3.1690140845...).
  Conservative: the highest of 23 / 0.568 = 40.5 and each climb's (d + 1) / s, the last
  4 / 0.072 = 55.56, so 5.556. Optimistic: the lowest (d - 1) / s, 4 / 0.240 = 16.67, so 1.667.
  `check-2` is $0.120, so 3.803; the median of the two, 3.486, prints as `typical 3.5
  of 100 (range 3.2-3.8)`.

## What a user of the old output sees

- `moxi usage points` text: before, one line per account and window, such as
  `Alpha  codex  Team  5h  20% used  capacity typical 937.61 usage points [estimate,
  local-only, model-blind], ...`; now a table per window length with used and left as
  percent-of-window points (`20.0 [measured]  80.0 [measured]`), burn per hour, fill time,
  the evidence and the calibration state.
- `moxi usage points jobs`: before `check: typical 5.00 usage points [local-only], 150 jobs,
  ...`; now `check on Codex, 150 jobs: Alpha 5h typical 0.5 of 100 (range 0.5-0.5) [...]; ...`.
- JSON: `capacity`, the class rates, the usage-points-per-percent rate, the bundle constants,
  version and fingerprint and `NormalizedTokenVector` are gone; a script reading them finds
  the keys missing. Figures are `ProvenancedNumber` objects, unknown values named in
  `unknown`.
- Python: interface 14's bundle names no longer import; the same three calls return the new
  shapes under 14, 15 and 16.
- Config: a plan window with `allowance` (any unit) now makes every usage command exit 2
  with the refusal above until it is removed; then a new plan epoch starts and the rate
  collects again from new climbs.
- The `model-blind` label is gone everywhere.

## Deploy steps

No store or schema change, no migration. Upgrade usage; anyone with an `allowance` in a plan
window removes `allowance` and `unit` (with `period` and `reset_anchor`), as the refusal
says. Rates rebuild from readings at each read. Nothing outside usage loads the old names. The
build that takes interface 17 adds 17 to the same pins listed above.

## Owed by the lead on Windows and macOS

`packages/usage/tests/test_points.py`, `test_reports.py`, `test_accounts.py`,
`test_doctor.py`, `test_page.py`, `test_room.py` (the only test files changed). The tests
use no path separators, line endings or file modes of their own.
