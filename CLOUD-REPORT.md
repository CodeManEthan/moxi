# Cloud report: levels on joins and check tickets, parked builds' checks

## Start

- Branch `claude/cloud-ul-b5-join-levels`, made from `28bfe4fa1e451fe4e1a09ac9a663bc8c1e49071f`
  with `git merge --no-ff -m "Merge the level records" d9973e79e3fa0ec900c95977156123641babfe8d`.
- Start commit: `c64a220b5a7f0143563e7ebd459b285ab048dfea`;
  `git rev-parse HEAD:packages/rounds` printed `70f595b83dd36bd7ee337c855206b00969081556`.
- One build commit on top of it, then this report as a second commit.
- The user's settings ask for a "Moxi startup tool" (`claude-app`); no such tool was
  available in this session, so it was not called.

## What was built, file by file

- `packages/rounds/src/moxi_rounds/joining.py`: the gate read gets the build's level
  (`levels.recorded`) in the same read as the gates (`_joins_level`). With a level on record,
  every `join` in the queue file and every `queue.join` carries `level`, `as_set` (as
  recorded, `keeps_urgent_place` included) and `rank`, with `urgent` false: first join,
  moved branch, finish again after an ejection or a leave, and the held path. With a level,
  `finish --urgent` writes no `urgent` queue event and no `queue.urgent`, and an old urgent
  mark is not read. No level: nothing changes (no new fields). Module docstring updated.
- `packages/rounds/src/moxi_rounds/check_line.py`: tickets carry `level_order` and `rank`.
  `order` is (lander first, level_order, -rank, -priority, line_n, n); `window_order`,
  `take` (a run's later ticket goes behind waiting whole checks of its own level, rank and
  priority) and `_raised` work at one level, rank and priority. New: `ticket_level`,
  `restand` (rewrite a ticket's level in place under the line's lock, keeping the other
  fields, and ending stored lane ownership), `step_out` (leave the line, giving up lane
  ownership) and `take_again`. `_wait` restarts its stall clock when `on_poll` gives back a
  new ticket file. `_standing` keeps level and rank for the holder record.
- `packages/rounds/src/moxi_rounds/checking.py`: `_LevelWatch` reads the level as each ticket
  is taken and, while waiting, at most every `LEVEL_READ_S` (30 s). It refuses a parked
  build's check before anything runs, is pushed or is asked. A waiting check whose build is
  parked leaves the line, waits out of it and takes a ticket again when the build is
  released. Its alert (`check_wait.Alert`) and stall clock both restart. A level or rank
  set otherwise rewrites the ticket. Hooked into `check()`, `_check_lock`,
  `_coordinated_fields` and `_coordinated_choose` (the restored ticket too), and into
  `_Held.level`. The `--lane` refusal now says `--here (or --urgent)`.
- `packages/rounds/src/moxi_rounds/precheck_owed.py`: `one_part` (`moxi rounds precheck`)
  refuses a parked build with the same words, and each part's ticket carries the level.
- `packages/rounds/src/moxi_rounds/cloud_check.py`: `refuse_elsewhere` says
  `--here (or --urgent)`.
- `packages/rounds/src/moxi_rounds/cli.py`: `check --here` is a second name of `--urgent`
  (`dest="urgent"`). Help and the module doc are updated, the `_systems_read` refusal list
  says `--here (or --urgent)`, and `check --first` / `line --first` help says "among
  tickets of its own level and rank". `finish --urgent` is untouched.
- `packages/rounds/README.md`: "Urgency levels and kinds" (what joins and tickets carry; a
  parked build's check), the check line's order and `line --first`, the window paragraph,
  "Joining", the `check` and `line --first` rows, and the `--urgent` list item under Lanes.
- `packages/rounds/CHANGELOG.md`: one bullet, first under "## Unreleased".
- `packages/moxi-dev/renames.tsv`: six `keep` rows for test lines that use a `"round"` key
  (the renames check flagged them; packages/moxi-dev/README.md allows `keep` rows).

Nothing in `src/` writes `build.level`: `grep -rn --include=*.py "levels\.LEVEL\|queue_log\.LEVEL\b" src/`
finds only `levels.py:33 LEVEL = queue_log.LEVEL`. Not touched: batching.py, queue_ci.py,
lander.py, queue_view.py, queue_file.py, levels.py, queue_log.py, events.py, state.py,
marking.py, showing.py, api.py.

## Tests (all in packages/rounds/tests)

All tests below fail on the start commit's source, except where it says "passes on both".
I checked this by running them with `packages/rounds/src` stashed back to the start
commit: 76 failed, 37 errors. The errors are fixture errors in `test_check_parked.py`,
since `checking.LEVEL_READ_S` doesn't exist there.

Joins (`test_queue_join.py`):
- `test_a_build_with_a_level_joins_with_it_in_the_queue_and_the_round_log`: first join, both stores
- `test_a_build_with_a_level_joins_with_it_after_its_branch_moved`: moved branch
- `test_a_build_with_a_level_joins_with_it_after_an_ejection_and_after_a_leave`: finish again after an ejection or a leave
- `test_a_build_with_a_level_keeps_it_through_a_split_and_a_finish_again_writes_nothing`: reading I
- `test_a_held_build_with_a_level_finished_again_joins_with_it`: the held path
- `test_a_build_marked_urgent_then_given_a_level_joins_by_the_level_alone[joining, waiting]`: no `urgent`, no `queue.urgent`; `Joined.urgent` false
- `test_finish_urgent_on_a_build_with_a_level_says_no_urgent_place`: reading J
- `test_a_build_with_no_level_joins_as_it_did_before_levels[plain, old-urgent]`: exact keys as before (passes on both)

Order (`test_check_slots.py`):
- `test_the_line_stands_by_lander_level_rank_priority_line_number_and_ticket_number`: the order
- `test_a_missing_or_malformed_level_or_rank_stands_at_the_plain_level_rank_0` (40 cases): reading A
- `test_a_line_with_no_level_sorts_as_it_did_before_levels`: 300 random lines against the old `order`/`window_order` (passes on both)
- `test_first_raises_a_ticket_among_its_own_level_and_rank_alone`: `--first` scope
- `test_a_runs_later_part_goes_behind_whole_checks_of_its_own_level_rank_and_priority`: `take`
- `test_the_window_holds_a_whole_check_unless_its_level_rank_and_priority_stand_first` (16 cases): `_raised`, reading B
- `test_a_rewritten_ticket_keeps_what_others_wrote_and_ends_its_lanes_ownership`: reading D
- `test_a_plain_ticket_rewritten_at_the_plain_level_is_left_as_it_is`
- `test_a_run_that_steps_out_and_back_in_keeps_its_raise_and_its_runs_place`: reading G
- `test_a_first_ticket_taken_again_goes_to_the_end_of_its_level`: reading G
- `test_a_place_keeps_the_level_and_rank_its_ticket_had_last`: holder record

Tickets and `--first` (`test_check.py`):
- `test_a_waiting_checks_ticket_carries_its_builds_level_and_rank[no-level, old-urgent, priority, low, normal]` (no-level and old-urgent pass on both)
- `test_check_first_stands_first_among_its_own_level_and_rank_alone`

Alert (`test_check_wait.py`):
- `test_the_alert_counts_none_of_the_time_out_of_the_line_and_starts_again`: the stall notice doesn't count time out of the line (patched clock)

`--here` (`test_lane_check.py`, `test_system_check.py`):
- `test_here_and_urgent_each_keep_the_check_here_with_the_same_output`
- `test_here_and_urgent_are_each_refused_beside_lane[--here, --urgent]`: the `check` refusal and `cloud_check.refuse_elsewhere`
- `test_here_and_urgent_are_each_refused_beside_systems_by_both_names[--here, --urgent]`: the `_systems_read` list
- Changed expectation: `test_urgent_with_lane_and_a_step_with_lane_are_refused`. It pins the refusal words, now `--here (or --urgent) keeps the check on this machine`.

Parked builds and the waiting check (new `test_check_parked.py`; `LEVEL_READ_S` is patched
to 0.05 s and `LINE_POLL_S` to 0.02 s, so no test waits 30 real seconds):
- `test_a_parked_builds_check_is_refused_with_nothing_run[check, full, step, lane, no-wait, if-due, here, first]`: reading F
- `test_the_verb_refuses_a_parked_builds_check`
- `test_the_refusal_names_the_builds_own_level`: the level's own name; a level named "parked" that runs batched is not refused
- `test_a_level_that_runs_lets_the_check_run_and_a_release_ends_the_refusal`
- `test_if_due_answers_with_a_run_at_the_tip_before_the_refusal`: reading E
- `test_a_parked_builds_check_by_ci_pushes_and_reads_nothing`
- `test_a_parked_builds_check_in_a_cloud_session_asks_for_nothing[check, if-due, again]`
- `test_here_and_urgent_are_refused_for_a_check_in_a_cloud_session[--here, --urgent]`
- `test_a_parked_builds_precheck_is_refused_with_no_ticket`: `one_part`
- `test_each_part_of_an_owed_precheck_carries_the_builds_level[priority, old-urgent, none]`: `part_place`
- `test_a_parts_ticket_carries_the_builds_level_as_it_waits`
- `test_a_wait_with_lanes_carries_the_builds_level`: `_coordinated_choose`
- `test_a_waiting_check_leaves_the_line_while_parked_and_comes_back[shipped, renamed]`: the ticket file is gone, the other waiter takes the place, and the check comes back and runs once
- `test_a_waiting_check_with_lanes_gives_its_lanes_up_while_parked`: ownership and polls are given up
- `test_between_two_parts_of_a_precheck_a_parked_build_waits_and_is_not_refused`: reading E
- `test_a_waiting_checks_ticket_moves_with_its_builds_level_and_rank`: rewrite in place
- `test_a_read_of_the_level_that_fails_keeps_the_level_read_last`: reading H
- `test_the_time_out_of_the_line_starts_no_stall_clock`: the line's stall clock. It fails with "check line stalled for 21600 s" when `_wait`'s clock reset is removed (checked by hand).
- `test_a_check_that_holds_its_place_runs_to_its_end_though_its_build_is_parked`
- `test_no_build_level_line_reads_no_level_config`

Owed by the lead on Windows and macOS: every file above that this change adds or changes:
`test_check_parked.py` (new), `test_queue_join.py`, `test_check_slots.py`, `test_check_wait.py`,
`test_check.py`, `test_lane_check.py`, `test_system_check.py`. None of them depends on
Linux; they use the packages' own fixtures, patched clocks and sleeps.

## Suites run (Linux sandbox, Python 3.12.3, umask 022, as a non-root user)

- At the start commit, the named suites (queue_join, check_slots, check_wait, check,
  lane_check, system_check, precheck_owed, lane_polling, lane_coordination): 729 passed,
  1 skipped, 63 s.
- After the build, the same suites plus test_check_parked: 849 passed, 1 skipped, 104 s
  (`-n 3`). Before the new tests were added, the existing tests passed as at the start
  (729 passed, 1 skipped). The only expectation changed is the pinned refusal words above.
- The whole packages/rounds suite, once (`-n 4`): 8754 passed, 68 failed, 5 skipped, 673 s.
  All 68 failures are in `tests/test_rule.py`. They fail the same way on the start commit's
  source (68 failed, 99 passed, run with my `src` stashed), with "unrecognized arguments: Q1"
  from argparse. That points at this sandbox's Python 3.12.3 argparse with the `rule`
  verb's optional positional, not at this change.
- Timing tests, five times under `-n 2` (`test_check_parked.py` plus the new waiting tests
  in `test_check.py`, `test_check_wait.py`, `test_lane_check.py` and `test_system_check.py`):
  45 passed each time, in 54.6 s (cold), 16.6, 16.2, 15.9 and 16.5 s.
- One existing test, `test_check_slots.py::test_a_raise_from_another_process_reaches_a_part_that_holds_its_place`,
  failed once in the start-commit run above. The test fence refused an `os.mkdir` of
  `check.line` "outside the test's tmp", after the test had gone on. With this change it
  passed in the full suite and five times more in a row.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads all pass).
- `uv run --locked moxi-dev check --only lint`: one finding, exit 1:
  `packages/moxi-dev/tests/test_kit.py:868:12: DEP001 '_wmi'`. That is the known sandbox
  issue and not in a file of this change. The rounds lint passes.

## Readings A–J: what was decided

- **A** (minor, forecloses nothing): `level_order` is the build's level order less the plain
  level's order (from the configured table, for the recorded level). A missing or malformed
  value stands at 0: anything but a finite int or float, and a bool counts as malformed.
  `rank` must be an int and not a bool, else 0. A ticket at plain/0/0 leaves both out.
- **B** (minor): `_raised` is true only when the ticket's (level, rank, priority) stands
  before every live ticket or place of the window's runs and before plain/0/0. The holder
  record keeps level and rank through `_standing`.
- **C** (minor, forecloses nothing): `line --first` passing stays as it was. A raise sets
  priority one above the line's highest, and since order reads level and rank first, it
  takes effect among the ticket's own level and rank. Barring a pass across levels would
  take `_passable` refusing to pass a ticket whose `_stands` comes before the passer's.
- **D** (minor): a rewrite (`restand`) ends the stored lane ownership of the ticket's lanes.
  The new ticket takes no lane from a stored owner; ownership is earned again at the next
  poll.
- **E** (minor): the refusal is made once, at the start of `check()` (and in `one_part`),
  never in `_look`. A build parked between two pre-check parts is waited out, not refused.
  With `--if-due`, a run recorded at the tip, or a finished build, answers first.
- **F** (minor): the refusal covers check, `--full`, `--step`, CI, cloud and lane, because
  it comes before every branch of `check()`. `--systems` is not refused (it never reaches
  `check()`). `moxi rounds precheck` refuses with the same words.
- **G** (minor): a ticket taken again is a new ticket at the end of its level and rank. It
  keeps a hand-raised `priority`/`priority_by`, and `line_n` only where the run's first
  ticket gave one (its `kept_n`).
- **H** (minor): a failed read keeps the level read last and is tried again
  `LEVEL_READ_S` later. It never ends a wait. The read uses the check's own `wait_s` for the
  round lock.
- **I** (minor): the finish again of a member already waiting at its tip writes nothing
  about its level. `Joined.urgent` is true only for an urgent member with no level.
- **J** (minor): `finish --urgent` on a build with a level is not refused and has no
  effect. The position line doesn't say urgent.

Also decided, and worth a look:
- `--here`/`--urgent` came out of argparse's mutually exclusive group, so one option can
  have two names. The refusal beside `--lane` now comes from `checking.check`, with the new
  words and exit 2, instead of from argparse. This is minor and can be reverted.
- The restored ticket in `_coordinated_once` (the no-wait cycle) is not re-leveled. Only
  `_coordinated_choose`'s restored ticket is. That cycle ends at once anyway (minor).
- A `wait=False` run whose build is parked after the start is not waited out of line,
  since it never waits.
- The alert is restarted by resetting its fields from `checking` (`_alert_again`), so
  `check_wait.py` is unchanged.

## For the lead: showing it on Linux, Windows and macOS

The automated form, on each system from the repo root:
`uv run --locked pytest packages/rounds/tests/test_check_parked.py -k "leaves_the_line or gives_its_lanes_up"`.

By hand, in a scratch home:
1. Make an empty scratch folder and point Moxi at it for this shell only: `MOXI_HOME`, and
   `MOXI_ROUNDS_HOME` where you place rounds' folders apart (`export ...` on Linux and
   macOS; `$env:MOXI_HOME = "..."` in PowerShell).
2. Make a project with a git repo, open a round, and commission two builds, B1 and B2.
   Give each some work and a declared check that sleeps about 20 s, for example
   `python -c "import time; time.sleep(20)"`.
3. Hold the machine's check lock: `moxi rounds line --hold REPO --name hold -- python -c "import time; time.sleep(90)"`.
4. In two more shells: `moxi rounds check ROUND B1` and `moxi rounds check ROUND B2`. Both
   say they wait, and the line folder (`check.line/` beside `check.lock` in rounds' lock
   folder) holds two tickets.
5. Append one line to the round's log (`round.jsonl` in the round's folder). Use the next
   `n` after the log's last line:
   `{"v": 1, "n": N, "at": "<now, ISO>", "actor": "lead", "type": "build.level", "stage": "B1", "level": "parked", "as_set": {"runs": "never", "lands_while_paused": false, "side": "after"}, "rank": 0, "by": "lead"}`
6. Within 30 s, B1's shell says `ROUND B1 is parked, so its check waits out of this machine's check line, reading its level every 30 s`.
   Its ticket file is gone from `check.line/`, and once the hold ends, B2 takes the place.
7. Append a second line the same way, with `"level": "normal"` and
   `"as_set": {"runs": "batched", "lands_while_paused": false, "side": "plain"}`.
   Within 30 s, B1 says it `is at level normal, rank 0 now, so its check takes a ticket in the line again`.
   A ticket file appears for it, and its check runs once, after B2's.

## Scan, push, deploy

- Scan and push results are in the final message of this session. The scan is run on
  both commits before any push.
- Deploy: nothing to deploy. No interface number, setting, event type or store version
  changed.

## Anything that didn't fit

- No `moxi rounds mark --level` exists yet. The refusal's fix names it as the brief asks.
