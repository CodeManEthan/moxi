effort: high

# Cloud report: the level views

## Start commit

`9994d643c27dd02ff5e5bdd4501ff9702dc71526` (Merge branch 'project-github-field'),
branch `claude/cloud-ul-b6-views` cut from it. One build commit, then this report.

## Built, file by file (all under packages/rounds)

- `src/moxi_rounds/levels.py`: the one place a view's words come from:
  `words(name, kind, rank, old_urgent=)` (`critical (kind red-main, rank 2)`, kind left
  out when none, rank when 0, no brackets when both; `normal (rank 2)`; `urgent (marked
  before levels)`), `is_plain` (no level and no urgent mark, or `as_set` side `plain`
  and rank 0, whatever the kind), `of_build`, `reading`, `plain_facts`, `facts_words`,
  `kept_words` (the config note's words, which `changed_notes` now uses, its text
  unchanged), and `items`, the index rows of a round's levels and standing `kind:KIND`
  rulings. Nothing reads a level's name: runs, side and keeps_urgent_place come from
  the record's `as_set`.
- `src/moxi_rounds/index.py`: `LEVEL` item kind fed by `levels.items`; `DERIVED` 42 to 43.
- `src/moxi_rounds/build_count.py`: `Build` keeps `level` (the open build's newest level
  line) and `urgent_by`, from the one read of each log it already makes;
  `level_of(logs)` answers `(round, stage)` from them, None for a round no log names.
- `src/moxi_rounds/queue_view.py`: member lines say the level after the tip where not
  plain (old urgent keeps `urgent (by NAME)`), `in batch N at LEVEL until it ends` where
  the batch was built at another level, `not taken until released` at the never level;
  the kind only where the round's level line names the member's level; `out_of_queue`
  and the new `ahead of the plain level, out of the queue:` list; `data()` for
  `--json` (`hold`, `members`, `out`). The `level_of` callback replaces `still_urgent`;
  `hold_lines` untouched.
- `src/moxi_rounds/cli.py`: `queue` passes `build_count.level_of(logs)` (no per-member
  log read any more), `--json` reads each queue file once and adds the three keys;
  `show` asks `showing.show(..., reads_queues=True)`; help texts and the `--json`
  refusal text say what the command does now.
- `src/moxi_rounds/showing.py`: per open build `level`, `level_changes`, `merge_queue`,
  `jobs`; round `builder_queue_unread`; text lines `level:`, `release:`, `changed by`,
  `merge queue:` (first that fits), `builder queue: job ...`, `builder queue: not read
  (...)`; history words for a `build.level` line that is not plain; `Shown.reads_queues`.
- `src/moxi_rounds/listing.py`: `levels:` and `kind ruled:` parts from the index, data
  keys `levels`, `kinds_ruled`; the count label `parked` is now `parked questions`.
- `src/moxi_rounds/next_step.py`: `level:` line below a group's head, `release:` line
  below `on hold:`; data keys `level`, `release` (present only when said).
- `README.md`: command table rows for next, queue, show, list; the closed-list example
  (`parked questions: 0`); next's release line; `queue --json` keys; a new **In the
  views** paragraph under Urgency levels and kinds.
- `CHANGELOG.md`: one entry at the top of `## Unreleased`, naming the list's changed
  label and every new JSON key.

Nothing orders, writes, adds a setting, an event or an interface number.
`joining.still_urgent` stays (other callers use it).

## Tests added (37 functions, 48 items with parameters)

- `tests/test_queue_view_levels.py` (new, 16): member lines, batch levels, the kind
  only where the round names the member's level, an unreadable round, levels of other
  names and ones no longer configured, the out-of-queue lists, no-callback behaviour,
  build_count's facts against the folded round (10 scenarios), `level_of` None cases,
  one read per log with two repos, `--json` shape with every earlier key equal, the
  hold's finishing batches, `--json` still refused with a change.
- `tests/test_show.py` (10): plain and kind-work builds show as before; each level's
  words, agreement, question, kept note and release; changes oldest first and a build
  lowered to plain; other names and a plain build with a rank; the merge queue line;
  an unreadable queue file; tied jobs; the launcher unread (3 cases); data without the
  flag reads neither queue; one read of each queue and none without an open build.
- `tests/test_list.py` (7): levels from the index with no log read; a stale row gives
  the same from the log; a kind ruling and its revoke; a plain round has no part; other
  names and a level gone from the config; a project's mark keeps the level; an ended
  round has neither part.
- `tests/test_next.py` (4): the level line and nothing for a plain build; release lines
  and each release run through the CLI; a stage's own mark and its release; other names.

### Red at the start commit, green at mine

Run at the start commit with this branch's six changed test files copied in (`-n 4`):
56 items failed and the other 293 passed; `test_api.py`'s changed test, run the same
way, failed too. The stale-row and lowered-to-plain tests were run there again after
their last edit, and failed again. `test_with_no_callback_the_urgent_list_is_as_before_and_none_is_ahead`
passes at both by design: it holds that `lines()` without a callback lists old urgent
builds as before. Failing line of each:

```
test_list::test_the_open_rounds_of_every_project_are_listed_with_flow_and_counts -- tests/test_list.py:103: AssertionError: assert 'proj-a/a-rou...  parked: 0\n' == 'proj-a/a-rou...uestions: 0\n'
test_list::test_the_rounds_as_data_are_the_rounds_as_lines -- tests/test_list.py:121: AssertionError: assert [{'name': 'pr... 'open', ...}] == [{'name': 'pr... 'open', ...}]
test_list::test_a_project_named_keeps_the_rounds_to_its_own -- tests/test_list.py:165: AssertionError: assert ['proj-b/c-ro...   parked: 0'] == ['proj-b/c-ro...questions: 0']
test_list::test_a_dropped_round_is_listed_only_among_the_ended_with_how_and_when -- tests/test_list.py:204: AssertionError: assert 'proj-a/b-rou...  parked: 0\n' == 'proj-a/b-rou...uestions: 0\n'
test_list::test_a_stage_ready_past_its_days_is_listed_beside_a_held_job_and_a_hold -- tests/test_list.py:248: AssertionError: assert 'proj-a/a-rou...0   parked: 0' == 'proj-a/a-rou... questions: 0'
test_build_count::test_json_is_one_object_of_the_figures_and_starts_no_lander -- tests/test_build_count.py:660: AssertionError: assert ({'adds_up', '...t_since', ...} == {'adds_up', '...', 'new', ...}
test_list::test_a_project_whose_own_log_cant_be_read_is_named -- tests/test_list.py:373: AssertionError: assert 'proj-a/a-rou...1   parked: 0' == 'proj-a/a-rou... questions: 0'
test_list::test_the_list_says_each_build_that_is_not_plain_from_the_index_with_no_log_read -- tests/test_list.py:1098: AssertionError: assert '   levels: B2 critical (kind red-main, rank 2), B3 urgent (marked before lev
test_list::test_a_stale_row_gives_the_same_from_the_log -- tests/test_list.py:1116: AssertionError: assert LEVELS_PART in fresh (the line has no levels: part)
test_list::test_a_kind_ruling_that_stands_is_said_and_one_taken_back_is_not -- tests/test_list.py:1134: AssertionError: assert '   kind ruled: ruled   ' in 'proj-a/a-round   open   flow full   step none  
test_list::test_a_round_whose_builds_are_plain_has_no_levels_part -- tests/test_list.py:1151: KeyError: 'levels'
test_list::test_levels_of_other_names_and_one_no_longer_configured_read_by_their_names -- tests/test_list.py:1166: AssertionError: assert '   levels: B1 now (kind red-main), B2 usual (rank 2), B3 hotfix   ' in 'proj
test_list::test_a_stage_parked_by_its_projects_mark_keeps_its_level_in_the_list -- tests/test_list.py:1179: assert '   levels: B1 priority (kind ruled)   on hold: B1, B2, B3, B4, B5, B6 ' in "proj-a/a-round  
test_list::test_an_ended_round_has_neither_part -- tests/test_list.py:1188: AssertionError: assert False
test_next::test_next_says_a_level_below_the_head_and_nothing_for_a_plain_build -- tests/test_next.py:1552: KeyError: 'level'
test_next::test_next_says_how_a_stage_on_hold_is_released_and_each_release_works -- tests/test_next.py:1586: AssertionError: assert ['on hold: le...othing named'] == ['on hold: le...-reason TEXT']
test_references::test_the_index_body_lists_them_and_rows_are_derived_again -- tests/test_references.py:244: assert 42 == 43
test_next::test_a_stage_parked_by_its_own_mark_says_the_mark_and_its_release -- tests/test_next.py:1631: AssertionError: assert ['on hold: le...othing named'] == ['on hold: le...-reason TEXT']
test_show::test_a_round_just_opened_is_shown_with_what_it_is_for_and_its_flow -- tests/test_show.py:116: AssertionError: assert ['name', 'pro...'status', ...] == ['name', 'pro...'status', ...]
test_next::test_next_says_levels_of_other_names_and_a_level_no_longer_configured -- tests/test_next.py:1651: KeyError: 'level'
test_show::test_each_level_shows_its_words_its_agreement_and_what_releases_it -- tests/test_show.py:784: AssertionError: assert '    slices: ...ice not sized' == '    level: c...), agreed: C7'
test_show::test_a_plain_build_and_one_of_kind_work_at_the_plain_level_show_as_before -- tests/test_show.py:757: KeyError: 'level'
test_show::test_the_merge_queue_line_says_the_reading_the_queue_acts_on_where_it_differs -- tests/test_show.py:893: AssertionError: assert {'B1': [], 'B...'B4': [], ...} == {'B1': ['    ...normal'], ...}
test_show::test_a_launcher_that_cant_be_read_is_one_line_after_the_builds[none-None] -- tests/test_show.py:968: KeyError: 'builder_queue_unread'
test_show::test_each_change_shows_oldest_first_and_a_build_lowered_to_plain_says_why -- tests/test_show.py:821: ValueError: '    level: normal (kind work), agreed: C9' is not in list
test_show::test_a_queue_file_that_cant_be_read_is_said_on_its_builds_and_the_rest_shows -- tests/test_show.py:912: ValueError: not enough values to unpack (expected 1, got 0)
test_show::test_a_launcher_that_cant_be_read_is_one_line_after_the_builds[old-builder queue: not read (the launcher can't be read: it is older than interface 7)] -- tests/test_show.py:964: assert [] == ['builder que...interface 7)']
test_show::test_a_launcher_that_cant_be_read_is_one_line_after_the_builds[busy-builder queue: not read (the launcher can't be read: the launch log is busy)] -- tests/test_show.py:964: assert [] == ['builder que...log is busy)']
test_show::test_levels_of_other_names_and_a_plain_build_with_a_rank -- tests/test_show.py:848: AssertionError: assert '    level: now (kind red-main)' in ['  B1: proj-a on w-B1, base d45bece, tar
test_show::test_each_tied_launcher_job_says_the_level_the_launcher_walks_it_at -- tests/test_show.py:935: AssertionError: assert {'B1': [], 'B...'B4': [], ...} == {'B1': ['    ...unning'], ...}
test_show::test_one_read_of_each_queue_and_none_for_a_round_with_no_open_build -- tests/test_show.py:1014: AssertionError: assert {'queue': 0, 'launcher': 0} == {'queue': 1, 'launcher': 1}
test_show::test_data_without_the_flag_reads_neither_queue -- tests/test_show.py:985: KeyError: 'builder_queue_unread'
test_queue_view_levels::test_each_level_reads_with_its_kind_and_rank_and_the_never_level_says_it_waits -- tests/test_queue_view_levels.py:84: AttributeError: module 'moxi_rounds.levels' has no attribute 'reading'
test_queue_view_levels::test_a_member_in_a_batch_built_at_another_level_says_the_level_the_batch_keeps -- tests/test_queue_view_levels.py:84: AttributeError: module 'moxi_rounds.levels' has no attribute 'reading'
test_queue_view_levels::test_a_level_the_config_no_longer_has_reads_by_its_recorded_name -- tests/test_queue_view_levels.py:84: AttributeError: module 'moxi_rounds.levels' has no attribute 'reading'
test_queue_view_levels::test_levels_of_other_names_read_by_their_own_names -- tests/test_queue_view_levels.py:84: AttributeError: module 'moxi_rounds.levels' has no attribute 'reading'
test_queue_view_levels::test_a_build_out_of_the_queue_ahead_of_the_plain_level_is_listed_after_the_urgent_ones -- tests/test_queue_view_levels.py:84: AttributeError: module 'moxi_rounds.levels' has no attribute 'reading'
test_queue_view_levels::test_an_old_urgent_build_whose_round_cant_be_read_or_has_a_level_now_is_not_urgent -- tests/test_queue_view_levels.py:84: AttributeError: module 'moxi_rounds.levels' has no attribute 'reading'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[raised] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[lowered] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_kind_is_the_rounds_only_where_its_level_line_names_the_members_level -- tests/test_queue_view_levels.py:84: AttributeError: module 'moxi_rounds.levels' has no attribute 'reading'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[dropped and again] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[again with a kind] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[landed] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[finished] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[urgent before a level] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[urgent after a level] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[no level] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_a_round_no_log_names_and_no_logs_at_all_give_none -- tests/test_queue_view_levels.py:307: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_the_facts_build_count_keeps_are_those_the_folded_round_gives[urgent alone] -- tests/test_queue_view_levels.py:292: AttributeError: module 'moxi_rounds.build_count' has no attribute 'level_of'
test_queue_view_levels::test_a_round_that_cant_be_read_costs_the_kind_and_nothing_else -- tests/test_queue_view_levels.py:92: TypeError: lines() got an unexpected keyword argument 'level_of'
test_queue_view_levels::test_a_plain_member_and_one_of_kind_work_at_the_plain_level_read_as_before -- tests/test_queue_view_levels.py:84: AttributeError: module 'moxi_rounds.levels' has no attribute 'reading'
test_queue_view_levels::test_the_queue_reads_each_log_once_and_says_each_members_level_from_it -- tests/test_queue_view_levels.py:360: AssertionError: assert '  1. proj-a/a-round B1 at abc123abc123, critical (kind red-main, rank 2), in
test_queue_view_levels::test_json_says_the_hold_of_a_batch_let_finish_first -- tests/test_queue_view_levels.py:422: AttributeError: module 'moxi_rounds.queue_view' has no attribute 'data'
test_queue_view_levels::test_json_gives_the_hold_the_members_and_the_builds_out_with_every_figure_kept -- tests/test_queue_view_levels.py:389: AssertionError: assert {'adds_up', '...t_since', ...} == {'adds_up', '...', 'new', ...}
test_queue_view_levels::test_json_is_still_refused_with_a_change_and_starts_no_lander -- tests/test_queue_view_levels.py:433: KeyError: 'members'
test_api::test_the_calls_hold_what_the_rounds_hold -- tests/test_api.py:152: AssertionError: the rounds row lacks levels and kinds_ruled
```

### Tests whose claim changed (existing tests edited, none removed or loosened)

- `test_list.py`: `test_the_open_rounds_of_every_project_are_listed_with_flow_and_counts`,
  `test_a_project_named_keeps_the_rounds_to_its_own`,
  `test_a_dropped_round_is_listed_only_among_the_ended_with_how_and_when`,
  `test_a_stage_ready_past_its_days_is_listed_beside_a_held_job_and_a_hold`,
  `test_a_project_whose_own_log_cant_be_read_is_named` (the label is `parked questions:`);
  `test_the_rounds_as_data_are_the_rounds_as_lines` (row data has `levels`, `kinds_ruled`).
- `test_api.py::test_the_calls_hold_what_the_rounds_hold` (the rounds row has `levels`,
  `kinds_ruled`).
- `test_build_count.py::test_json_is_one_object_of_the_figures_and_starts_no_lander`
  (a repo's keys add `hold`, `members`, `out`).
- `test_show.py::test_a_round_just_opened_is_shown_with_what_it_is_for_and_its_flow`
  (the round's keys add `builder_queue_unread`).
- `test_references.py::test_the_index_body_lists_them_and_rows_are_derived_again`
  (`DERIVED` is 43).

## Lines that change for plain builds

Compared with the start commit, for a build with no level and no urgent mark, or one
standing at the plain level with rank 0 whatever its kind:

1. `moxi rounds list`: `parked: N` reads `parked questions: N` (every round, open or
   ended).
2. `moxi rounds show`: one `    builder queue: job ID (STEP) STATE` line under each open
   build for each launcher job tied to it (no level said for a plain build), and
   `builder queue: not read (REASON)` after the builds where the launcher is installed
   but can't be read.

Nothing else: `queue`'s member and out-of-queue lines, `next`, `show`'s level, merge
queue and history lines are byte-for-byte as before for plain builds (the history keeps
`build.level  B1` for a plain line). Outside plain builds' lines: the `queue --json`
refusal text (`--json only reads the queue, and --resume and --drop-undelivered change
it`) and the help texts of `queue`, `queue --json` and `show`.

## Proof

A throwaway Moxi home (HOME, MOXI_HOME and the XDG folders in a fresh temporary
folder, `<tmp>` below), one project `proj-a` with `land = "queue"`, one round on flow
full with five builds: B1 plain; B2 critical (kind red-main, rank 2), agreed C2, and
in a running batch built at the plain level; B3 parked by its level; B4 priority (kind
ruled) and held by the project's mark; B5 marked urgent before levels. The queue file
holds B2, B4 and B5. The lander and launcher are stubbed out (none started, the
launcher read as not installed), and a pointer's words come from the tests' comms
stand-in. Run with the final code; in the lines the publishing scan reads as a round
pointer (`round` before the round's name) the name `proj-a/levels` is written `ROUND`:

```
(config: land = queue for proj-a, in the throwaway home)
$ moxi rounds show proj-a/levels   (exit 0)
round ROUND   open   flow full (design, verify-design, build, verify-build, finish, retro)
description: the level views
lead: none
folder: <tmp>/notes/rounds/levels
step: build of B1, ready
close waits for: step build of B1, ready; step build of B2, ready; step build of B3, ready; step build of B4, ready; step build of B5, ready; step check of B1, waiting; step check of B2, waiting; step check of B3, waiting; step check of B4, waiting; step check of B5, waiting; step verify-build of B1, waiting; step verify-build of B2, waiting; step verify-build of B3, waiting; step verify-build of B4, waiting; step verify-build of B5, waiting; step fix of B1, not-due; step fix of B2, not-due; step fix of B3, not-due; step fix of B4, not-due; step fix of B5, not-due; step finish of B1, waiting; step finish of B2, waiting; step finish of B3, waiting; step finish of B4, waiting; step finish of B5, waiting; step retro, not-due; stage B1, not finished; stage B2, not finished; stage B3, not finished; stage B4, not finished; stage B5, not finished; build of B1, open; build of B2, open; build of B3, open; build of B4, open; build of B5, open
done when: the round's builds land and its pages show them
skipped: verify-design, by C1 (record comms:1)
design: v1, frozen 2026-12-25 05:38 by scout, sha256 eb622989fd96ea4778c5108ebe9d7563e7f45b9c9991bd83776c307276bd8c61
standing: none
stage B1: proj-a on w-b1
stage B2: proj-a on w-b2
stage B3: proj-a on w-b3
stage B4: proj-a on w-b4
stage B5: proj-a on w-b5
on hold: B3 (level parked, record comms:4); B4 (project's mark, record comms:2)

builds: 5
  B1: proj-a on w-b1, base b04e689, target main, builder coder; empty
    worktree: <tmp>/moxi/data/rounds/worktrees/proj-a/w-b1
    scratch: <tmp>/moxi/cache/rounds/scratch/proj-a/w-b1/9ae711cd3d3999b4
    slices: one slice not sized
    why: all of w-b1 was on main at its commission
    the lead drops it: moxi rounds drop proj-a/levels B1 --by lead --record PTR
  B2: proj-a on w-b2, base b04e689, target main, builder coder; empty
    worktree: <tmp>/moxi/data/rounds/worktrees/proj-a/w-b2
    scratch: <tmp>/moxi/cache/rounds/scratch/proj-a/w-b2/76eecbb6eff9d2bd
    level: critical (kind red-main, rank 2), agreed: C2
      changed by lead at 2026-12-25 05:38 to critical (kind red-main, rank 2): the target is red, record comms:5, agreed: C2
    merge queue: in batch lev-7 at normal until it ends
    slices: one slice not sized
    why: all of w-b2 was on main at its commission
    the lead drops it: moxi rounds drop proj-a/levels B2 --by lead --record PTR
  B3: proj-a on w-b3, base b04e689, target main, builder coder; empty
    worktree: <tmp>/moxi/data/rounds/worktrees/proj-a/w-b3
    scratch: <tmp>/moxi/cache/rounds/scratch/proj-a/w-b3/c4cd8b7dee9f0f30
    level: parked
    release: moxi rounds mark proj-a/levels B3 --level LEVEL --reason TEXT
      changed by planner at 2026-12-25 05:38 to parked, record comms:4
    slices: one slice not sized
    why: all of w-b3 was on main at its commission
    the lead drops it: moxi rounds drop proj-a/levels B3 --by lead --record PTR
  B4: proj-a on w-b4, base b04e689, target main, builder coder; empty
    worktree: <tmp>/moxi/data/rounds/worktrees/proj-a/w-b4
    scratch: <tmp>/moxi/cache/rounds/scratch/proj-a/w-b4/88794fc17959b550
    level: priority (kind ruled)
      changed by lead at 2026-12-25 05:38 to priority (kind ruled): ruled a priority round
    slices: one slice not sized
    why: all of w-b4 was on main at its commission
    the lead drops it: moxi rounds drop proj-a/levels B4 --by lead --record PTR
  B5: proj-a on w-b5, base b04e689, target main, builder coder; empty
    worktree: <tmp>/moxi/data/rounds/worktrees/proj-a/w-b5
    scratch: <tmp>/moxi/cache/rounds/scratch/proj-a/w-b5/047e1c46f6c28837
    level: urgent (marked before levels)
    slices: one slice not sized
    why: all of w-b5 was on main at its commission
    the lead drops it: moxi rounds drop proj-a/levels B5 --by lead --record PTR

waiting items: none

switches: none

decisions: none

questions: none

rulings: 1
  C1: skip:verify-design
    record: comms:1   kind: process   by: planner   at: 2026-12-25 05:38   rules: skip:verify-design

verdicts: none

repairs: none

history: 16 events
  1  2026-12-25 05:38:32  planner  round.opened
  2  2026-12-25 05:38:32  scout  design.frozen  v1
  3  2026-12-25 05:38:32  planner  ruling.recorded  C1
  4  2026-12-25 05:38:32  planner  build.commissioned  B1
  5  2026-12-25 05:38:32  planner  build.commissioned  B2
  6  2026-12-25 05:38:32  planner  build.commissioned  B3
  7  2026-12-25 05:38:32  planner  build.commissioned  B4
  8  2026-12-25 05:38:32  planner  build.commissioned  B5
  9  2026-12-25 05:38:32  planner  stage.parked  B1: released, record comms:3
  10  2026-12-25 05:38:33  planner  stage.parked  B2: released, record comms:3
  11  2026-12-25 05:38:33  planner  stage.parked  B3: released, record comms:3
  12  2026-12-25 05:38:33  planner  stage.parked  B5: released, record comms:3
  13  2026-12-25 05:38:33  planner  build.level  B3: parked, record comms:4
  14  2026-12-25 05:38:33  lead  build.level  B2: critical (kind red-main, rank 2), reason the target is red, record comms:5
  15  2026-12-25 05:38:33  lead  build.level  B4: priority (kind ruled), reason ruled a priority round
  16  2026-12-25 05:38:33  coder  queue.urgent  B5

$ moxi rounds list   (exit 0)
proj-a/levels   open   flow full   step build of B1, ready   design: none   levels: B2 critical (kind red-main, rank 2), B4 priority (kind ruled), B5 urgent (marked before levels)   on hold: B3 (level parked, record comms:4); B4 (project's mark, record comms:2)   open questions: 0   parked questions: 0

$ moxi rounds next proj-a/levels   (exit 0)
round ROUND   flow full   stage B1   step build   by builder, tier second
reads: nothing named
write: the work, committed on w-b1 in <tmp>/moxi/data/rounds/worktrees/proj-a/w-b1
briefs: moxi rounds brief proj-a/levels B1 --role build --slices FILE
briefs: moxi rounds brief proj-a/levels B1 --role merge
waits: nothing

round ROUND   flow full   stage B2   step build   by builder, tier second
level: critical (kind red-main, rank 2)
reads: nothing named
write: the work, committed on w-b2 in <tmp>/moxi/data/rounds/worktrees/proj-a/w-b2
briefs: moxi rounds brief proj-a/levels B2 --role build --slices FILE
briefs: moxi rounds brief proj-a/levels B2 --role merge
waits: nothing

round ROUND   flow full   stage B3   step build   by builder, tier second
on hold: level parked, record comms:4
release: moxi rounds mark proj-a/levels B3 --level LEVEL --reason TEXT
reads: nothing named
write: the work, committed on w-b3 in <tmp>/moxi/data/rounds/worktrees/proj-a/w-b3
briefs: moxi rounds brief proj-a/levels B3 --role build --slices FILE
briefs: moxi rounds brief proj-a/levels B3 --role merge
waits: nothing

round ROUND   flow full   stage B4   step build   by builder, tier second
level: priority (kind ruled)
on hold: project's mark, record comms:2
release: moxi rounds mark proj-a/levels B4 --release --record PTR
reads: nothing named
write: the work, committed on w-b4 in <tmp>/moxi/data/rounds/worktrees/proj-a/w-b4
briefs: moxi rounds brief proj-a/levels B4 --role build --slices FILE
briefs: moxi rounds brief proj-a/levels B4 --role merge
waits: nothing

round ROUND   flow full   stage B5   step build   by builder, tier second
level: urgent (marked before levels)
reads: nothing named
write: the work, committed on w-b5 in <tmp>/moxi/data/rounds/worktrees/proj-a/w-b5
briefs: moxi rounds brief proj-a/levels B5 --role build --slices FILE
briefs: moxi rounds brief proj-a/levels B5 --role merge
waits: nothing
queue: not read (the launcher is not installed)
warning: proj-a/levels plans 5 stages that are builds (B1, B2, B3, B4, B5); a part of the work that stands on its own can be a child round, run as a round of its own
  fix: plan it in design.md as a [[stage]] with round = "<project>/<slug>", then moxi rounds fold proj-a/levels
warning: B1 declares no slices, and its one slice has no sized brief: size the brief before a worker gets it
  fix: moxi rounds mark proj-a/levels B1 --brief FILE
warning: B2 declares no slices, and its one slice has no sized brief: size the brief before a worker gets it
  fix: moxi rounds mark proj-a/levels B2 --brief FILE
warning: B3 declares no slices, and its one slice has no sized brief: size the brief before a worker gets it
  fix: moxi rounds mark proj-a/levels B3 --brief FILE
warning: B4 declares no slices, and its one slice has no sized brief: size the brief before a worker gets it
  fix: moxi rounds mark proj-a/levels B4 --brief FILE
warning: B5 declares no slices, and its one slice has no sized brief: size the brief before a worker gets it
  fix: moxi rounds mark proj-a/levels B5 --brief FILE

$ moxi rounds queue --repo proj-a   (exit 0)
queue of proj-a
lander: none running
critical hold: proj-a/levels B2 (in batch lev-7); other batches wait
batch lev-7 on mmmmmmmmmmmm: 1 member(s), CI not read yet
stack: 1/1 batches running; members wait at batches_at_once
  1. proj-a/levels B2 at abc123abc123, critical (kind red-main, rank 2), in batch lev-7 at normal until it ends
  2. proj-a/levels B5 at abc123abc123, urgent (by coder)
  3. proj-a/levels B4 at abc123abc123, priority (kind ruled)
not completed: 5 builds in 1 round: 5 started, 0 not started
started: 2 building, 0 being fixed, 0 in checks, 3 waiting to land, 0 quiet
since Dec 24 23:38: 5 new, 0 landed, 0 dropped (0 + 5 - 0 - 0 = 5)
  started since: 5, by planner 5

$ moxi rounds queue --repo proj-a --json   (exit 0)
{
  "hold": {
    "round": "proj-a/levels",
    "stage": "B2",
    "batch": "lev-7",
    "finishing": []
  },
  "members": [
    {
      "position": 1,
      "round": "proj-a/levels",
      "stage": "B2",
      "tip": "abc123abc1230000000000000000000000000000",
      "state": "in batch",
      "batch": "lev-7",
      "level": "critical",
      "kind": "red-main",
      "rank": 2,
      "runs": "alone",
      "old_urgent": false,
      "batch_level": null
    },
    {
      "position": 2,
      "round": "proj-a/levels",
      "stage": "B5",
      "tip": "abc123abc1230000000000000000000000000000",
      "state": "queued",
      "batch": null,
      "level": null,
      "kind": null,
      "rank": 0,
      "runs": "batched",
      "old_urgent": true,
      "batch_level": null
    },
    {
      "position": 3,
      "round": "proj-a/levels",
      "stage": "B4",
      "tip": "abc123abc1230000000000000000000000000000",
      "state": "queued",
      "batch": null,
      "level": "priority",
      "kind": "ruled",
      "rank": 0,
      "runs": "batched",
      "old_urgent": false,
      "batch_level": null
    }
  ],
  "out": []
}
```

## Timing (50 rounds of 8 builds, 150 queue members, best of five)

The same throwaway home made for each tree; each run a fresh process, the lander and
launcher stubbed out. `main` is the CLI call alone, `process` the whole process.

| command | start: main | start: process | mine: main | mine: process |
|---|---|---|---|---|
| `moxi rounds queue` | 0.051 s | 544 ms | 0.052 s | 567 ms |
| `moxi rounds list` | 8.309 s | 8854 ms | 8.100 s | 8658 ms |

All runs:

```
start queue run1 main 0.051 s, 157 lines process 544ms
start queue run2 main 0.079 s, 157 lines process 798ms
start queue run3 main 0.052 s, 157 lines process 545ms
start queue run4 main 0.054 s, 157 lines process 570ms
start queue run5 main 0.052 s, 157 lines process 560ms
start list run1 main 8.309 s, 50 lines process 8854ms
start list run2 main 8.414 s, 50 lines process 8950ms
start list run3 main 8.650 s, 50 lines process 9268ms
start list run4 main 8.897 s, 50 lines process 9447ms
start list run5 main 9.040 s, 50 lines process 9767ms
mine  queue run1 main 0.053 s, 157 lines process 567ms
mine  queue run2 main 0.067 s, 157 lines process 696ms
mine  queue run3 main 0.093 s, 157 lines process 962ms
mine  queue run4 main 0.052 s, 157 lines process 639ms
mine  queue run5 main 0.057 s, 157 lines process 609ms
mine  list run1 main 8.452 s, 50 lines process 9068ms
mine  list run2 main 8.515 s, 50 lines process 9212ms
mine  list run3 main 8.810 s, 50 lines process 9368ms
mine  list run4 main 8.243 s, 50 lines process 8978ms
mine  list run5 main 8.100 s, 50 lines process 8658ms
```

## Suites

The whole rounds suite on the final tree, in four parts of the sorted test files (250
files), each `pytest -q -n 4`, umask 022:

| part | files | passed | failed | skipped | wall |
|---|---|---|---|---|---|
| 1 | 59 | 3151 | 0 | 1 | 451 s |
| 2 | 65 | 2831 | 0 | 0 | 290 s |
| 3 | 62 | 2830 | 0 | 2 | 461 s |
| 4 | 64 | 2707 | 68 | 2 | 248 s |
| sum | 250 | 11519 | 68 | 5 | 1450 s |

The 68 failures are all in `tests/test_rule.py`, and the same 68 fail at the start
commit (see Notes for the lead). An earlier full run, before the last three fixes, had
three more failures, each fixed since: `test_api.py::test_the_calls_hold_what_the_rounds_hold`
(its pin of the rounds row, a claim that changed), `test_kind_guards.py::test_only_the_commands_that_set_a_kind_import_the_guards`
(`levels.py` imported `kind_guards` for its prefix; it reads `corrections.KIND` now) and
my own `test_list.py::test_a_stale_row_gives_the_same_from_the_log` (it counted a read
the stale path doesn't make, so it passed or failed by order; it counts
`log.parse_round` now).

Run 5 times each under `-n 2`, all green each time: the new and changed level tests of
`test_queue_view_levels.py`, `test_list.py`, `test_api.py` and `test_kind_guards.py` (77
items, 13 to 22 s), and those of `test_show.py` and `test_next.py` (42 items, 20 to 22 s).
None of them waits on time or a process; the repeat is for the stale-row test's order.
The files touched by the last fixes, run whole after them: 746 passed (14 files), then
`test_list.py`, `test_show.py` and `test_api.py` again, 175 passed.

## Checks

- `uv run --locked moxi-dev check --static` from the repo root: exit 0 (tags, refs,
  names, ruff, release, pronouns, machine, times, reads, starts pass), 288 s.
- `uv run --locked moxi-dev check --only lint` from the repo root: exit 1, only the
  known deptry finding `tests/test_kit.py:960:12: DEP001 '_wmi'` in moxi-dev; every
  rounds contract kept, no rounds dependency issue.
- Both ran before a last one-line edit to a test (`assert LEVELS_PART in fresh` in
  `test_list.py`); `ruff check` of that file and of `src/moxi_rounds` after it: pass.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
9994d643c27dd02ff5e5bdd4501ff9702dc71526 .`, run on the build commit `b53480c1ec36a084ca5058c9e96437c05f29b188`
before this report was written: exit 0, no output. My own read of `git diff
9994d643..HEAD` found no home path, machine name, user name or token. The same scan is
run again on the report commit before the push.

## Choices (the least-change reading, with how much each weighs)

- Heavy: `show`'s merge queue line, `level:` lines and `release:` line are printed only
  for a build whose level is shown (not plain, or changed since commission); a plain
  build adds none, which keeps rule 2. A plain line's history entry keeps the old words
  (`build.level  B1`), also for a build lowered back to plain, whose change shows
  under its `level:` line instead.
- Heavy: `queue`'s ahead list uses the round's level now (from build_count's one read);
  without a callback (any caller other than the CLI) the ahead list is empty and the
  urgent list is every ejected or left old urgent member, as before.
- Medium: a member's or batch's level that is None reads as the configured plain
  level's name; a launcher job's level is plain when it names the configured plain
  level.
- Medium: `mark ROUND B<n> --park` on a stage with an open build is a level hold, not a
  stage mark, so the tests of a stage's own mark write a `stage.parked` line directly.
- Medium: the list's `levels:` part leaves out a build at the level that never runs:
  the `on hold:` part already says it (rule 5).
- Light: `show --json`'s `merge_queue` is `{unread, member, said}`; `jobs` each add
  `level`, `levels_read`, `level_plain`; `level` stays null only with no level and no
  urgent mark (a plain one with a level line has `plain: true`).
- Light: `asked the user as Q<n>` is said only while that question is open.
- Light: the `--json` refusal text was reworded because "prints only the figures" is
  no longer true; the refusal itself is unchanged.
- Light: `levels.items` reads the `kind:` prefix from `corrections.KIND`, so no new
  module imports `kind_guards` (its test holds that only the commands that set a kind
  do).

## Deploy steps

None beyond installing the new version. The index's `DERIVED` went to 43, so each
round's row is derived again from its log at its first read; nothing else is migrated,
and no config, setting or service changes.

## Notes for the lead

- `tests/test_rule.py`: 68 of its 170 items fail here at the start commit and at mine
  alike (`moxi rounds: error: unrecognized arguments: Q1`); this sandbox's Python is
  3.12.3, whose argparse reads these arguments differently. Not touched.
- The known `_wmi` deptry finding in moxi-dev's `test_kit.py` fails the lint step.
- `list`'s ~8 s at 50 rounds is the same before and after; the time is outside the
  levels part.
