effort: high

# Cloud report: a kind for self-started builds

Start commit: `e698c236bd20aa979f68034dadf0f677ff549229` ("Merge branch 'ui-pro-hooks'").
Branch: `claude/cloud-ul-b16-start-kind`. Build commit: `219eb1e04749ecfbd2f6c8adc3385a9c7fa51f07`.

## What was built, file by file (all in packages/rounds)

- `src/moxi_rounds/start_kinds.py` (new): the choice of a self-started build's kind.
  `ahead(state, stage)` reads the start kind set ahead (`stage.start_set`);
  `choose(state, stage, name=, project=, settings=, env=)` tries, in order, the start
  kind set ahead, the round's kind, the setting `start_kind` (the project's, else
  `defaults.start_kind`), and gives a `Chosen` (kind, unblocks, reason, `came_from`
  `stage`/`round`/`config`, `passed_over`). A kind is passed over when it is not
  configured, when the round's own level stands apart (round's kind only), when its
  level is not configured, or when a guard of `kind_guards.refusals` refuses it (the first
  reason is kept; a guard that raises is a reason too). `words(...)` gives the line the
  block and the told line carry. Nothing reads a kind or level name: everything goes by
  the configured tables.
- `level_asks.py`: `placed`/`kind_placed` take `wait_reads_below`; with it, a `wait`
  answer is read as `below`. The module text says the self-start reads it so.
- `commissioning.py`: the placing gate chooses the kind for a self-start, under the
  commission's lock, when no kind was given; a chosen kind skips the guard refusals and
  the other-level check (they were already the reasons to pass a kind over) and is placed
  with `wait_reads_below`. `build.commissioned` records `kind_from` and, when not empty,
  `passed_over` (also with no kind). `_at_another_level` is now public
  `other_level_unmet` (used by the mark); the private `_level_of` gave way to
  `commission_block.level_of`. Module text: a paragraph on the kind at the self-start.
- `commission_block.py`: public `level_of(event)`; the block's level part carries, after
  the level line and the parked line, the kind's words line (`start_kinds.words`).
- `briefing.py`: the block lines read the level with `commission_block.level_of`.
- `events.py`: `stage.start_set` takes `unblocks`, `reason`, `record`;
  `build.commissioned` takes `kind_from`, `passed_over`.
- `settings.toml`: `[defaults.start_kind]` (string, `work`); the `start_when_ready` doc
  names the start kind.
- `settings.py`: `start_kind` is a round key; the check refuses a `start_kind` that names
  no configured kind (`defaults` only when set, a project's when its table has it).
- `starting.py`: `set_start` takes `kind`, `unblocks`, `reason`, `record` (refusals for
  bad combinations; the kind's guards, the other-level reason, the pointer and the level
  question at the mark); the told line ends with where the build went in (`_goes_in`); a
  kind whose level never runs is commissioned parked and told once (`PARKED`,
  `PARKED_KEY`), and queued after its release; a start cut off before its tell is told by
  the next pass with the same words, or the level it stands at once a level mark came
  after. Module text on the kind, parked kinds and what the lead gives ahead.
- `cli.py` (only the module text on marks, `_declare_mark`, `_mark`, `_mark_start`,
  `_mark_park`): `--start-kind`; help of `--start-clear`, `--unblocks`, `--reason`,
  `--record`; a `--start-*` mark beside `--kind`, `--level`, `--rank`, `--step`, `--tags`
  or `--done-when` is refused; `--park`/`--release` refuse `--start-kind`; the mark prints
  the kind and its level, and the level question's line when one was put or is open.
- `README.md`: command table row, a paragraph after the self-start with the told-line
  forms, a sentence in the urgency section, the kind at commission, the config check
  list, the settings table row.
- `CHANGELOG.md`: one entry at the top of Unreleased.

## Tests added and what each proves

New file `tests/test_start_kind.py` (36 tests, 53 items):

- order: `test_a_start_kind_wins_over_the_rounds_kind_and_records_its_reason`,
  `test_the_rounds_kind_wins_over_the_setting`,
  `test_a_projects_own_start_kind_wins_over_the_default`,
  `test_the_shipped_start_kind_is_work_at_its_own_rank`,
  `test_a_kind_set_after_the_pass_read_is_the_one_the_commission_uses` (the kind is read
  under the commission's lock, not from the pass's read).
- passed over: `..._whose_target_went_green_...`, `..._whose_ruling_was_taken_back_...`,
  `..._that_must_name_what_it_unblocks_...`, `test_a_kind_gone_from_config_is_passed_over_and_shown_by_name`,
  `test_a_guard_that_cant_read_another_round_passes_the_kind_over` (never refused).
- none left: `test_with_none_left_the_build_has_no_kind_and_no_level_line`,
  `test_a_kinds_table_without_work_loads_passes_the_check_and_gives_no_kind`,
  `test_with_no_kinds_table_nothing_is_chosen_and_nothing_said` (no kinds table: the
  build is as before).
- levels that ask: `test_a_start_kind_whose_level_asks_is_commissioned_with_one_question`
  (below, wait, reason), `test_under_target_red_a_red_target_gives_the_level_at_once`,
  `test_under_a_value_with_no_ready_answer_the_build_goes_below_with_the_question`
  (below, target-red, wait), `test_under_reason_the_rounds_kind_with_no_reason_goes_below`,
  `test_a_yes_given_before_asks_nothing_and_a_standing_no_gives_the_lower_level`,
  `test_a_yes_on_record_asks_nothing_at_the_mark_or_the_start`,
  `test_under_wait_a_commission_by_hand_is_refused_and_the_self_start_goes_below` (the
  hand commission is unchanged; only the self-start reads `wait` as `below`).
- told line and parking: `test_the_command_in_the_told_line_is_accepted_and_moves_the_level`
  (runs the told command through `main`), `test_a_kind_that_parks_is_told_once_and_queued_only_after_its_release`,
  `test_a_parked_start_cut_off_before_its_tell_is_told_by_the_next_pass`,
  `test_a_start_cut_off_is_told_with_the_same_words_or_the_level_it_stands_at`,
  `test_a_start_cut_off_after_a_level_mark_says_the_level_it_stands_at`.
- the mark: `test_the_start_kind_goes_with_the_other_start_marks_and_each_keeps_the_rest`
  (also: a start mark with no kind writes no kind fields),
  `test_a_start_kind_mark_that_cant_be_one_is_refused` (5),
  `test_a_start_kind_its_guards_refuse_writes_nothing` (5),
  `test_a_start_kind_at_another_level_than_the_rounds_needs_a_reason`,
  `test_a_question_due_at_the_mark_needs_a_pointer`,
  `test_a_stage_with_only_a_start_kind_stays_on_the_ready_list`,
  `test_every_start_mark_beside_another_mark_is_refused` (8 other flags, each with three
  start-flag sets; the other marks alone still pass).
- config: `test_a_start_kind_naming_no_kind_is_refused_by_the_check`,
  `test_levels_and_kinds_of_other_names_choose_mark_and_park_alike` (no name is read).

Changed tests (claim kept unless said): `test_self_start.py`, `test_driving.py` (told
lines now carry the kind's end), `test_commission_kind.py` (claim changed: a self-started
build now has a level line), `test_events.py` (new fields), `test_settings.py`,
`test_project_settings.py` (new key), `test_kind_guards.py` (the list of files that
import the guards).

### Every new and changed test is red at the start commit

Run with the source at the start commit (src stashed; a copy of the new file with a stub
for `start_kinds`): 66 failed, 726 passed. Every one of the 53 new items and the 13
changed tests failed; the failing line of each (file:line | error):

```
test_commission_kind::test_a_kind_after_the_self_start_names_the_mark | tests/test_commission_kind.py:407 | ValueError: not enough values to unpack (expected 1, got 0)
test_driving::test_the_ready_line_is_today_s_with_drive_off_and_names_the_driver_with_it_on[False] | tests/test_driving.py:694 | AssertionError: assert 'proj-a/a-rou...ueued --brief' == 'proj-a/a-rou...--reason TEXT'
test_driving::test_the_ready_line_is_today_s_with_drive_off_and_names_the_driver_with_it_on[True] | tests/test_driving.py:694 | AssertionError: assert 'proj-a/a-rou...ecks, landing' == 'proj-a/a-rou...--reason TEXT'
test_events::test_a_commission_may_name_its_kind_level_and_rank_and_passes_without_them | tests/test_events.py:179 | ValueError: build.commissioned holds no field named kind_from, passed_over
test_events::test_a_self_start_may_name_a_kind_and_passes_without_one | tests/test_events.py:148 | ValueError: stage.start_set holds no field named reason, record, unblocks
test_kind_guards::test_only_the_commands_that_set_a_kind_import_the_guards | tests/test_kind_guards.py:372 | AssertionError: assert ['commissioni..., 'ruling.py'] == ['commissioni...'starting.py']
test_project_settings::test_an_empty_config_gives_a_round_the_defaults | tests/test_project_settings.py:33 | AssertionError: assert {'flow': 'ful...': False, ...} == {'flow': 'ful...': False, ...}
test_self_start::test_a_body_given_ahead_is_queued_after_the_commission_with_the_block_first | tests/test_self_start.py:198 | AssertionError: assert 'proj-a/a-rou...rief-build.md' == 'proj-a/a-rou...--reason TEXT'
test_self_start::test_a_queued_start_cut_off_at_its_tell_is_told_and_not_queued_twice | tests/test_self_start.py:664 | AssertionError: assert 'proj-a/a-rou...rief-build.md' == 'proj-a/a-rou...--reason TEXT'
test_self_start::test_a_stage_whose_after_finished_is_commissioned_once_and_its_lead_told | tests/test_self_start.py:151 | AssertionError: assert 'proj-a/a-rou...ueued --brief' == 'proj-a/a-rou...--reason TEXT'
test_settings::test_an_empty_config_reads_every_default | tests/test_settings.py:239 | AssertionError: assert {'flows': {},... 'full'], ...} == {'flows': {},... 'full'], ...}
test_settings::test_moxi_config_shows_every_key_at_its_default_with_no_file | tests/test_settings.py:245 | AssertionError: assert ['flows', 'le...ree_dir', ...] == ['flows', 'le...ree_dir', ...]
test_settings::test_the_schema_declares_each_key_with_its_type | tests/test_settings.py:233 | AssertionError: assert {'flows': 'ta...: 'list', ...} == {'flows': 'ta...: 'list', ...}
test_start_kind::test_a_guard_that_cant_read_another_round_passes_the_kind_over | tests/test_start_kind.py:291 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_kind_gone_from_config_is_passed_over_and_shown_by_name | tests/test_start_kind.py:264 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_kind_set_after_the_pass_read_is_the_one_the_commission_uses | tests/test_start_kind.py:188 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_kind_that_parks_is_told_once_and_queued_only_after_its_release | tests/test_start_kind.py:519 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_kinds_table_without_work_loads_passes_the_check_and_gives_no_kind | tests/test_start_kind.py:344 | KeyError: 'passed_over'
test_start_kind::test_a_parked_start_cut_off_before_its_tell_is_told_by_the_next_pass | tests/test_start_kind.py:553 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_projects_own_start_kind_wins_over_the_default | tests/test_self_start.py:129 | moxi.config.ConfigError: <tmp>/config.toml: key 'defaults.start_kind': is not a setting of this module; fix: rem
test_start_kind::test_a_question_due_at_the_mark_needs_a_pointer | tests/test_start_kind.py:685 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_rounds_kind_that_must_name_what_it_unblocks_is_passed_over | tests/test_start_kind.py:253 | KeyError: 'passed_over'
test_start_kind::test_a_rounds_kind_whose_ruling_was_taken_back_is_passed_over | tests/test_start_kind.py:238 | KeyError: 'passed_over'
test_start_kind::test_a_stage_with_only_a_start_kind_stays_on_the_ready_list | tests/test_start_kind.py:698 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_cut_off_after_a_level_mark_says_the_level_it_stands_at | tests/test_start_kind.py:597 | AssertionError: assert False
test_start_kind::test_a_start_cut_off_is_told_with_the_same_words_or_the_level_it_stands_at | tests/test_start_kind.py:583 | assert False
test_start_kind::test_a_start_kind_at_another_level_than_the_rounds_needs_a_reason | tests/test_start_kind.py:673 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_its_guards_refuse_writes_nothing[given0-no kind nonesuch; the kinds are:] | tests/test_start_kind.py:663 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_its_guards_refuse_writes_nothing[given1-lands each build by its own finish] | tests/test_start_kind.py:663 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_its_guards_refuse_writes_nothing[given2-kind ruled needs the operator's ruling] | tests/test_start_kind.py:663 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_its_guards_refuse_writes_nothing[given3-kind unblocks names what it unblocks] | tests/test_start_kind.py:663 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_its_guards_refuse_writes_nothing[given4-nowhere] | tests/test_start_kind.py:663 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_mark_that_cant_be_one_is_refused[given0] | tests/test_start_kind.py:648 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_mark_that_cant_be_one_is_refused[given1] | tests/test_start_kind.py:648 | TypeError: set_start() got an unexpected keyword argument 'reason'
test_start_kind::test_a_start_kind_mark_that_cant_be_one_is_refused[given2] | tests/test_start_kind.py:648 | TypeError: set_start() got an unexpected keyword argument 'unblocks'
test_start_kind::test_a_start_kind_mark_that_cant_be_one_is_refused[given3] | tests/test_start_kind.py:648 | TypeError: set_start() got an unexpected keyword argument 'record'
test_start_kind::test_a_start_kind_mark_that_cant_be_one_is_refused[given4] | tests/test_start_kind.py:648 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_naming_no_kind_is_refused_by_the_check | tests/test_start_kind.py:729 | assert ('defaults.start_kind' in "moxi: <tmp>/config.toml: key 'defaults.start_kind': is not a setting of this m
test_start_kind::test_a_start_kind_whose_level_asks_is_commissioned_with_one_question[below-priority] | tests/test_start_kind.py:376 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_whose_level_asks_is_commissioned_with_one_question[reason-critical] | tests/test_start_kind.py:376 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_whose_level_asks_is_commissioned_with_one_question[wait-priority] | tests/test_start_kind.py:376 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_start_kind_whose_target_went_green_is_passed_over | tests/test_start_kind.py:206 | AssertionError: assert 2 == 0
test_start_kind::test_a_start_kind_wins_over_the_rounds_kind_and_records_its_reason | tests/test_start_kind.py:138 | AssertionError: assert 2 == 0
test_start_kind::test_a_yes_given_before_asks_nothing_and_a_standing_no_gives_the_lower_level | tests/test_start_kind.py:449 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_a_yes_on_record_asks_nothing_at_the_mark_or_the_start | tests/test_start_kind.py:464 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_every_start_mark_beside_another_mark_is_refused[other0] | tests/test_start_kind.py:717 | AssertionError: ['--start-kind', 'low']
test_start_kind::test_every_start_mark_beside_another_mark_is_refused[other1] | tests/test_start_kind.py:717 | AssertionError: ['--start-kind', 'low']
test_start_kind::test_every_start_mark_beside_another_mark_is_refused[other2] | tests/test_start_kind.py:717 | AssertionError: ['--start-kind', 'low']
test_start_kind::test_every_start_mark_beside_another_mark_is_refused[other3] | tests/test_start_kind.py:717 | AssertionError: ['--start-kind', 'low']
test_start_kind::test_every_start_mark_beside_another_mark_is_refused[other4] | tests/test_start_kind.py:717 | AssertionError: ['--start-kind', 'low']
test_start_kind::test_every_start_mark_beside_another_mark_is_refused[other5] | tests/test_start_kind.py:717 | AssertionError: ['--start-kind', 'low']
test_start_kind::test_every_start_mark_beside_another_mark_is_refused[other6] | tests/test_start_kind.py:717 | AssertionError: ['--start-kind', 'low']
test_start_kind::test_every_start_mark_beside_another_mark_is_refused[other7] | tests/test_start_kind.py:717 | AssertionError: ['--start-kind', 'low']
test_start_kind::test_levels_and_kinds_of_other_names_choose_mark_and_park_alike | tests/conftest.py:529 | moxi.config.ConfigError: <tmp>/config.toml: key 'defaults.start_kind': is not a setting of this module; fix: rem
test_start_kind::test_the_command_in_the_told_line_is_accepted_and_moves_the_level | tests/test_start_kind.py:507 | ValueError: '--reason' is not in list
test_start_kind::test_the_rounds_kind_wins_over_the_setting | tests/test_start_kind.py:117 | KeyError: 'kind'
test_start_kind::test_the_shipped_start_kind_is_work_at_its_own_rank | tests/test_start_kind.py:117 | KeyError: 'kind'
test_start_kind::test_the_start_kind_goes_with_the_other_start_marks_and_each_keeps_the_rest | tests/test_start_kind.py:615 | AssertionError: assert 2 == 0
test_start_kind::test_under_a_value_with_no_ready_answer_the_build_goes_below_with_the_question[below] | tests/test_start_kind.py:426 | KeyError: 'kind'
test_start_kind::test_under_a_value_with_no_ready_answer_the_build_goes_below_with_the_question[target-red] | tests/test_start_kind.py:426 | KeyError: 'kind'
test_start_kind::test_under_a_value_with_no_ready_answer_the_build_goes_below_with_the_question[wait] | tests/test_start_kind.py:426 | KeyError: 'kind'
test_start_kind::test_under_reason_the_rounds_kind_with_no_reason_goes_below | tests/test_start_kind.py:441 | KeyError: 'kind'
test_start_kind::test_under_target_red_a_red_target_gives_the_level_at_once | tests/test_start_kind.py:404 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_under_wait_a_commission_by_hand_is_refused_and_the_self_start_goes_below | tests/test_start_kind.py:489 | TypeError: set_start() got an unexpected keyword argument 'kind'
test_start_kind::test_with_no_kinds_table_nothing_is_chosen_and_nothing_said | tests/test_start_kind.py:25 | AttributeError: start_kinds.choose is not at the start commit
test_start_kind::test_with_none_left_the_build_has_no_kind_and_no_level_line | tests/test_start_kind.py:311 | KeyError: "rounds declares no setting 'defaults.start_kind'"
```

## Pinned test lines, old to new

```
test_self_start.py:148-151  "--step build --queued --brief")
                         -> "--step build --queued --brief" + GOES_IN)
test_self_start.py:195-198  == f"{ROUND} B2 is commissioned and queued: brief {done.brief}"
                         -> == (f"{ROUND} B2 is commissioned and queued: brief " f"{done.brief}{GOES_IN}")
test_self_start.py:660-664  same as 195-198
  GOES_IN = "; it goes in at normal, kind work: the configured start kind; change it with
             moxi rounds mark {ROUND} B2 --kind KIND --reason TEXT"
test_driving.py:692-694     told.text == (driven if drive else today)
                         -> told.text == (driven if drive else today) + goes_in   (the same end)
test_commission_kind.py:407 assert lines(round_log) == []
                         -> [line] = lines(round_log); (line["kind"], line["level"]) == ("work", "normal")
test_kind_guards.py:372     ["commissioning.py", "level_asks.py", "marking.py", "ruling.py"]
                         -> [... , "start_kinds.py", "starting.py"]
test_settings.py DEFAULTS/TYPES   + "defaults.start_kind": "work" / "string"
test_project_settings.py:47       + "start_kind": "work"
```

Test whose claim changed: `test_commission_kind.py::test_a_kind_after_the_self_start_names_the_mark`
(it said a self-started build writes no level line; it now writes one, kind `work`, level
`normal`, which is why `finish --urgent` is refused for it and `mark --level` is the way).

## The told line, each form, and the block's new line

Told line (to the lead), the ready / queued / driven line followed by:

- kind chosen: `; it goes in at LEVEL, kind KIND: SAID[ (passed over: ...)]; change it with moxi rounds mark ROUND B<n> --kind KIND --reason TEXT`
- kind whose level asks, question open: `; it goes in at LEVEL while Q<n> is open, kind KIND: SAID; change it with ...`
- no kind left: `; it goes in at PLAIN, the plain level, with no kind (passed over: kind K, SAID: WHY; ...); give it one with moxi rounds mark ROUND B<n> --kind KIND --reason TEXT`
- a level marked after the commission (cut-off start told later): `; it stands at LEVEL now[, kind KIND]`
- no kinds table: nothing added (as before).
- parked kind (told once, nothing queued): `ROUND B<n> is commissioned and parked: its commission block is in FILE, and nothing builds it until a lead releases it; kind KIND: SAID; change it with ...`

SAID is `the start kind set ahead`, `the round's kind` or `the configured start kind`; WHY is
the guard's reason, `it is not configured` or `it has no configured level`.

Block: after `level: LEVEL, kind KIND, rank N` (and the parked line, when parked) a new line
`kind KIND: SAID[ (passed over: ...)]; change it with moxi rounds mark ROUND B<n> --kind KIND --reason TEXT`,
or, with no kind, `no kind (passed over: ...); give it one with ...` and no level line.

Mark output: `ROUND B<n>   self-start: builder ..., not queued, kind KIND (LEVEL)` (level left
out for a kind not configured), then, when the level asks, `asked the operator as Q<n>; ...`
or `the operator's question is open: Q<n>; ...`, or `agreed: R; ...` for a yes on record.

## Suites

Whole rounds suite at the build commit, 21 parts of 12 files, each `uv run --locked pytest -q -n 4`:

| files | result | wall |
|---|---|---|
| test_answering.py .. test_browser_home_questions.py | 602 passed in 42.92s | 44 s |
| test_browser_page.py .. test_check_cap_live.py | 352 passed in 37.91s | 38 s |
| test_check_choice.py .. test_check_lock_settings.py | 960 passed in 203.72s (0:03:23) | 204 s |
| test_check_measure.py .. test_check_temp.py | 711 passed, 1 skipped in 73.30s (0:01:13) | 74 s |
| test_check_wait.py .. test_closing.py | 587 passed in 35.15s | 35 s |
| test_commission.py .. test_cut_notices.py | 499 passed in 65.10s (0:01:05) | 66 s |
| test_datablock.py .. test_export.py | 914 passed in 46.92s | 47 s |
| test_failures.py .. test_fold.py | 486 passed in 34.64s | 35 s |
| test_folders.py .. test_keep_sorted.py | 299 passed in 15.17s | 16 s |
| test_kind_guards.py .. test_level_mark.py | 432 passed in 36.37s | 37 s |
| test_levels.py .. test_next.py | 501 passed in 29.01s | 29 s |
| test_notice_owed.py .. test_page_gather.py | 496 passed, 2 skipped in 43.39s | 44 s |
| test_page_name.py .. test_questions.py | 774 passed in 42.55s | 43 s |
| test_queue_batch.py .. test_queue_merge_faults.py | 538 passed in 131.88s (0:02:11) | 132 s |
| test_queue_read.py .. test_rebuild.py | 510 passed in 80.09s (0:01:20) | 81 s |
| test_references.py .. test_retest_real_pytest.py | 402 passed in 35.56s | 36 s |
| test_retesting.py .. test_setting_keys.py | 68 failed, 368 passed in 50.77s | 51 s |
| test_settings.py .. test_stages.py | 624 passed in 36.12s | 37 s |
| test_stall_scan.py .. test_switch_cli.py | 571 passed, 1 skipped in 32.77s | 33 s |
| test_switch_how.py .. test_times.py | 471 passed in 15.81s | 16 s |
| test_timing.py .. test_write.py | 428 passed, 1 skipped in 18.02s | 19 s |

Total: **11525 passed, 68 failed, 5 skipped**, 1117 s of wall time summed over the parts. The 68 failures are all `tests/test_rule.py` (see below).

The new and changed test files alone (`test_start_kind`, `test_self_start`, `test_commission_kind`, `test_driving`, `test_events`, `test_settings`, `test_project_settings`, `test_kind_guards`): 793 passed in 24 s.

No test added waits on time, a process or a socket, so there are no five-times runs.

Checks:

- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, release,
  pronouns, machine, times, reads, starts pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, only from moxi-dev's
  `tests/test_kit.py:960:12: DEP001 '_wmi'` (known, not this change); rounds' lint
  (contracts, dependencies) passes.

## Failures and causes

- `tests/test_rule.py`: 68 failures ("unrecognized arguments: Q1" from argparse). The same
  68 fail at the start commit with none of this work present, so they come from the
  sandbox's Python/argparse, not from this change.
- Nothing else failed in the full run.

## Proof (outside the repo, throwaway home)

`/opt/tools/proof.py`, outside the checkout: HOME, MOXI_HOME, XDG_*, MOXI_ROUNDS_HOME,
MOXI_PROJECTS_HOME and GIT_CONFIG_GLOBAL point into a fresh temp folder; a git repo, two
rounds (`proj-a/kinded`, round kind `low`; `proj-a/plain`, no round kind), comms faked.
It marks start kinds, finishes B1 of each, runs the self-start pass, prints each told
line, block, the commission and level lines, then runs the told command and a second pass.
Exit 0. Output (temp root shown as `<tmp>`):

```
not asked: publishing asks: Keep this repo's history publishable (clean commit messages, no private text)? (suggested: yes); to set it later: moxi publishing clean-history enable <tmp>/repo
not asked: publishing asks: Ask for approval before agents push to some branches? (suggested: no); to set it later: moxi publishing approval enable <tmp>/repo --branch PATTERN
proj-a
  root        <tmp>/repo
  kind        project
  lead        none
  associated  none
  created     2026-12-25 04:34
proj-a
  root        <tmp>/repo
  kind        project
  lead        none
  associated  none
  notes root  <tmp>/notes
  created     2026-12-25 04:34

===== mark --start-kind, in the round with a kind (low): B2 work, with a body ahead
proj-a/kinded B2   self-start: builder the round lead, not queued, kind work (normal)
proj-a/kinded B2   self-start: builder the round lead, queued, body <tmp>/body.md   sha256: 8d487c3cc47b, kind work (normal)

===== mark --start-kind, in the round with no kind: B2 fast, then fast leaves config
proj-a/plain B2   self-start: builder the round lead, not queued, kind fast (priority)

===== B1 of each round finishes

===== starting.start_ready: each line the self-start says
proj-a/kinded B2 is commissioned and queued: brief <tmp>/rounds-home/cache/rounds/scratch/proj-a/k-b2/485f90bbd9ad9719/brief-build.md; it goes in at normal, kind work: the start kind set ahead; change it with moxi rounds mark proj-a/kinded B2 --kind KIND --reason TEXT
proj-a/kinded B3 is commissioned and ready to start: its commission block is in <tmp>/rounds-home/cache/rounds/scratch/proj-a/k-b3/c473cde21f551efc/commission.txt; start its builder, or queue it with mark --step build --queued --brief; it goes in at low, kind low: the round's kind; change it with moxi rounds mark proj-a/kinded B3 --kind KIND --reason TEXT
proj-a/plain B2 is commissioned and ready to start: its commission block is in <tmp>/rounds-home/cache/rounds/scratch/proj-a/p-b2/a4f62f0f0582c4ea/commission.txt; start its builder, or queue it with mark --step build --queued --brief; it goes in at normal, kind work: the configured start kind (passed over: kind fast, the start kind set ahead: it is not configured); change it with moxi rounds mark proj-a/plain B2 --kind KIND --reason TEXT
proj-a/plain B3 is commissioned and ready to start: its commission block is in <tmp>/rounds-home/cache/rounds/scratch/proj-a/p-b3/080119db073f494c/commission.txt; start its builder, or queue it with mark --step build --queued --brief; it goes in at normal, kind work: the configured start kind; change it with moxi rounds mark proj-a/plain B3 --kind KIND --reason TEXT

===== proj-a/kinded B2: queued, commission.txt
[the block's first line, naming the project, stage and flow, left out here]
repo proj-a   branch k-b2   base 574c149   target main
level: normal, kind work, rank 0
kind work: the start kind set ahead; change it with moxi rounds mark proj-a/kinded B2 --kind KIND --reason TEXT
worktree <tmp>/rounds-home/data/rounds/worktrees/proj-a/k-b2
scratch  <tmp>/rounds-home/cache/rounds/scratch/proj-a/k-b2/485f90bbd9ad9719
         (logs and probes only: rounds removes it when the build ends; never remove it yourself)
you run three commands, from the worktree: moxi rounds claim (first), moxi rounds next, moxi rounds finish
a question for the operator: tell your lead
a setting you add that is off by default, or a step the work needs after landing before it runs as built, is a switch: record it when you add it, moxi rounds switch proj-a/kinded (--key MODULE:KEY | --what TEXT) --how TEXT --needs lead|operator --stage B2
finish: merge into main, by builder, after its verification is recorded publishable by the checker.
        You do not record a verdict or mark a finding.
done when: tests
reads: nothing named
rulings this build follows: none
slices: none
[the line of the skipped step left out here]

===== proj-a/kinded B3: ready, commission.txt
[the block's first line, naming the project, stage and flow, left out here]
repo proj-a   branch k-b3   base 574c149   target main
level: low, kind low, rank 0
kind low: the round's kind; change it with moxi rounds mark proj-a/kinded B3 --kind KIND --reason TEXT
worktree <tmp>/rounds-home/data/rounds/worktrees/proj-a/k-b3
scratch  <tmp>/rounds-home/cache/rounds/scratch/proj-a/k-b3/c473cde21f551efc
         (logs and probes only: rounds removes it when the build ends; never remove it yourself)
you run three commands, from the worktree: moxi rounds claim (first), moxi rounds next, moxi rounds finish
a question for the operator: tell your lead
a setting you add that is off by default, or a step the work needs after landing before it runs as built, is a switch: record it when you add it, moxi rounds switch proj-a/kinded (--key MODULE:KEY | --what TEXT) --how TEXT --needs lead|operator --stage B3
finish: merge into main, by builder, after its verification is recorded publishable by the checker.
        You do not record a verdict or mark a finding.
done when: tests
reads: nothing named
rulings this build follows: none
slices: none
[the line of the skipped step left out here]

===== proj-a/plain B2: ready, commission.txt
[the block's first line, naming the project, stage and flow, left out here]
repo proj-a   branch p-b2   base 574c149   target main
level: normal, kind work, rank 0
kind work: the configured start kind (passed over: kind fast, the start kind set ahead: it is not configured); change it with moxi rounds mark proj-a/plain B2 --kind KIND --reason TEXT
worktree <tmp>/rounds-home/data/rounds/worktrees/proj-a/p-b2
scratch  <tmp>/rounds-home/cache/rounds/scratch/proj-a/p-b2/a4f62f0f0582c4ea
         (logs and probes only: rounds removes it when the build ends; never remove it yourself)
you run three commands, from the worktree: moxi rounds claim (first), moxi rounds next, moxi rounds finish
a question for the operator: tell your lead
a setting you add that is off by default, or a step the work needs after landing before it runs as built, is a switch: record it when you add it, moxi rounds switch proj-a/plain (--key MODULE:KEY | --what TEXT) --how TEXT --needs lead|operator --stage B2
finish: merge into main, by builder, after its verification is recorded publishable by the checker.
        You do not record a verdict or mark a finding.
done when: tests
reads: nothing named
rulings this build follows: none
slices: none
[the line of the skipped step left out here]

===== proj-a/plain B3: ready, commission.txt
[the block's first line, naming the project, stage and flow, left out here]
repo proj-a   branch p-b3   base 574c149   target main
level: normal, kind work, rank 0
kind work: the configured start kind; change it with moxi rounds mark proj-a/plain B3 --kind KIND --reason TEXT
worktree <tmp>/rounds-home/data/rounds/worktrees/proj-a/p-b3
scratch  <tmp>/rounds-home/cache/rounds/scratch/proj-a/p-b3/080119db073f494c
         (logs and probes only: rounds removes it when the build ends; never remove it yourself)
you run three commands, from the worktree: moxi rounds claim (first), moxi rounds next, moxi rounds finish
a question for the operator: tell your lead
a setting you add that is off by default, or a step the work needs after landing before it runs as built, is a switch: record it when you add it, moxi rounds switch proj-a/plain (--key MODULE:KEY | --what TEXT) --how TEXT --needs lead|operator --stage B3
finish: merge into main, by builder, after its verification is recorded publishable by the checker.
        You do not record a verdict or mark a finding.
done when: tests
reads: nothing named
rulings this build follows: none
slices: none
[the line of the skipped step left out here]

===== proj-a/kinded: build.commissioned and build.level lines
{"actor": "proof", "as_set": {"lands_while_paused": false, "runs": "batched", "side": "plain"}, "at": "2026-12-25T04:34:38Z", "branch": "k-b2", "build": "485f90bbd9ad9719", "builder": "lead-1", "kind": "work", "kind_from": "stage", "level": "normal", "n": 8, "rank": 0, "reason": "plain work, not low", "repo": "proj-a", "self_start": true, "stage": "B2", "target": "main", "type": "build.commissioned", "v": 1}
{"actor": "proof", "as_set": {"lands_while_paused": false, "runs": "batched", "side": "plain"}, "at": "2026-12-25T04:34:38Z", "build": "485f90bbd9ad9719", "by": "proof", "kind": "work", "level": "normal", "n": 9, "rank": 0, "reason": "plain work, not low", "stage": "B2", "type": "build.level", "v": 1}
{"actor": "proof", "as_set": {"lands_while_paused": false, "runs": "batched", "side": "after"}, "at": "2026-12-25T04:34:38Z", "branch": "k-b3", "build": "c473cde21f551efc", "builder": "lead-1", "kind": "low", "kind_from": "round", "level": "low", "n": 12, "rank": 0, "repo": "proj-a", "self_start": true, "stage": "B3", "target": "main", "type": "build.commissioned", "v": 1}
{"actor": "proof", "as_set": {"lands_while_paused": false, "runs": "batched", "side": "after"}, "at": "2026-12-25T04:34:38Z", "build": "c473cde21f551efc", "by": "proof", "kind": "low", "level": "low", "n": 13, "rank": 0, "stage": "B3", "type": "build.level", "v": 1}

===== proj-a/plain: build.commissioned and build.level lines
{"actor": "proof", "as_set": {"lands_while_paused": false, "runs": "batched", "side": "plain"}, "at": "2026-12-25T04:34:38Z", "branch": "p-b2", "build": "a4f62f0f0582c4ea", "builder": "lead-1", "kind": "work", "kind_from": "config", "level": "normal", "n": 6, "passed_over": [{"from": "stage", "kind": "fast", "why": "it is not configured"}], "rank": 0, "repo": "proj-a", "self_start": true, "stage": "B2", "target": "main", "type": "build.commissioned", "v": 1}
{"actor": "proof", "as_set": {"lands_while_paused": false, "runs": "batched", "side": "plain"}, "at": "2026-12-25T04:34:38Z", "build": "a4f62f0f0582c4ea", "by": "proof", "kind": "work", "level": "normal", "n": 7, "rank": 0, "stage": "B2", "type": "build.level", "v": 1}
{"actor": "proof", "as_set": {"lands_while_paused": false, "runs": "batched", "side": "plain"}, "at": "2026-12-25T04:34:39Z", "branch": "p-b3", "build": "080119db073f494c", "builder": "lead-1", "kind": "work", "kind_from": "config", "level": "normal", "n": 8, "rank": 0, "repo": "proj-a", "self_start": true, "stage": "B3", "target": "main", "type": "build.commissioned", "v": 1}
{"actor": "proof", "as_set": {"lands_while_paused": false, "runs": "batched", "side": "plain"}, "at": "2026-12-25T04:34:39Z", "build": "080119db073f494c", "by": "proof", "kind": "work", "level": "normal", "n": 9, "rank": 0, "stage": "B3", "type": "build.level", "v": 1}

===== run the command the line names: moxi rounds mark proj-a/plain B3 --kind KIND --reason TEXT, with KIND low and TEXT, as operator
moxi rounds mark proj-a/plain B3 --kind low --reason it can wait --as operator
proj-a/plain B3: level low (kind low, rank 0)

===== proj-a/plain B3's level now
{"by": "operator", "kind": "low", "level": "low", "rank": 0, "reason": "it can wait"}

===== a second pass says nothing more
[]

(throwaway home: moxi-proof-uys33f8u, under the system temp folder)
```

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from e698c236bd20aa979f68034dadf0f677ff549229 .` on the build commit: exit 0, no output. The diff was also read by eye for a home path, a machine name, a user name, a token or a key: none.

With this report committed, the scan first hit 8 times, all in this report: the quoted
blocks' first lines (read as pointers) and their skipped-step lines (read as tags). Those
lines are left out of the quoted blocks above; the scan of both commits then gave exit 0.

## Choices

- `--ran`, `--saw`, `--until` beside a `--start-*` mark are not refused: the brief named
  the marks of a level, step, tags and done-when; those three were left as they were.
  Light; it forecloses nothing (adding them to the refusal list is one line).
- `wait` reads as `below` for every self-start commission (`self_start=True`), whatever
  the kind's source. Light.
- `stage.start_set` writes `unblocks`, `reason`, `record` only when given, and only while a
  kind stands; older lines read as before.
- A yes on record prints `agreed: R; ...` at the mark; the question a self-start puts at
  commission keeps the build's own origin, as a hand commission does.
- A parked self-start is a new `Start` outcome `PARKED`; nothing is queued and no done
  file is written until it is released.
- With no kinds table nothing is chosen and nothing is said, so rounds with no kinds
  configured see no change at all.
- A start kind whose red target went green is passed over at the start, not refused at the
  mark when it was red then.

## Notes for the lead

- `finish --urgent` is now refused for a self-started build with a kind (it has a level on
  record); `mark --level` is the way. Said in the CHANGELOG and README.
- `defaults.start_kind = "work"` ships; a config whose kinds table has no `work` passes the
  check (the default is not checked) and self-starts with no kind, as the test shows.

## Deploy

Nothing beyond landing: no interface number, no migration. A config that sets
`start_kind` must name a configured kind (`moxi config rounds check`).

## Source files not foreseen

- `tests/test_kind_guards.py`: it pins the list of files that import `kind_guards`;
  `start_kinds.py` and `starting.py` now import it (the guards decide what is passed over
  and what the mark refuses). Claim unchanged.

## Test files added or changed (for Windows/macOS runs)

- added: `packages/rounds/tests/test_start_kind.py`
- changed: `packages/rounds/tests/test_self_start.py`, `test_driving.py`,
  `test_commission_kind.py`, `test_events.py`, `test_settings.py`,
  `test_project_settings.py`, `test_kind_guards.py` (all under `packages/rounds/tests/`)
