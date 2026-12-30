# b2-build: finished-rounds-told, stage B2 (cloud build)

Branch `claude/cloud-build-frd-b2`, base df140c5f06b19bce6e0499a415069aa06b610766 (fetched by hash; the `ci/queue-537f9e3a1f7e-1157` ref was gone). Both slices are built, in the brief's order, each in its own commit. All runs below were on the cloud sandbox (Linux, 4 cores, Python 3.12), as user `checker`, at `-n 2`, one run at a time.

## S1: the pick on a switch

Commit 3aeed6c1c (`rounds: a switch carries the lead's pick, and the waiting lists show it`).

What it built:
- `switches.Switch.pick` (`on`, `off` or None), with `pick_pending` (open, no answer standing, no pick, not an install step, `needs = "lead"`) and `pick_said` (`the lead's pick: on`, or `the lead's pick: still pending`). The fold reads `pick` from `switch.recorded`, `switch.changed` and a report row in `verdict.recorded`; a row or a restatement with no pick keeps the pick on record. `Switch.data()` and `from_body` carry it. `obligation`, `owner`, `state`, `step` and the answers read no pick, so it turns nothing on, closes nothing and changes neither the owner nor an answer.
- `switches.record(..., pick=, require_pick=)` and `switches.restate(..., pick=)`. `require_pick` (the typed command) adds a gate that refuses a new switch with `needs = "lead"` and no pick unless a ruling that stands answers its id already; the refusal prints the same command with `--pick on|off` added, each value quoted for the platform's shell (`fix_step.quoted`). A pick other than `on` or `off` is a usage error.
- `cli.py`: `moxi rounds switch ... --pick on|off`, for a new switch and for `switch ROUND N<n>`; the lines printed after it give the pick, or that it is pending, for a switch that waits on an answer.
- `events.py`: `pick` on `switch.recorded` and `switch.changed`; the comment on `verdict.recorded`'s rows. No new event type, so `state.py` and `board.EVENT_STEPS` are unchanged. Readers ignore fields they don't know (`events.py`'s docstring), so an older rounds reads the new events, and the new rounds reads the old ones as switches with no pick (test below).
- `report_block.py`: the `[[switch]]` table's optional `pick` (`PICKS`); `verdicts.lists` writes it into the event's row where given.
- `index.py`: the switch body carries `pick`; `DERIVED` 50 to 51 (52 after S2).
- `listing.py`: `list --waiting` gives `the lead's pick: on|off` or `still pending` under each switch that waits on the operator's on or off; `--json`, `waiting()` and `operator_items()` give `pick` (`_switches_data`). `SwitchRow.data()`, which the page reads, keeps its fixed shape: the page's `SWITCH` shape refuses an extra field, and no page file changes (see the decisions).
- `api.py`: `pick` among the switch fields of `operator_items()`, and the docstrings.
- `connector.py`: `open_questions` gives each switch item `pick` (in the item schema's properties, not required) and the line `the lead's pick: on` or `still pending` before `your answer: on or off`.
- `showing.py`: `show` gives the pick, or that it is pending, with the answer of an unanswered lead switch; `--json` has `pick` through `Switch.data()`.

Tests: new `tests/test_switch_pick.py` (17): `test_a_new_switch_an_agent_can_turn_on_needs_a_pick_and_the_refusal_adds_it`, `test_the_printed_command_with_its_pick_records_the_switch`, `test_a_step_only_the_operator_does_needs_no_pick`, `test_a_switch_whose_answer_was_given_before_it_was_recorded_needs_no_pick`, `test_the_api_records_without_a_pick_as_an_older_caller_does`, `test_a_pick_is_said_again_and_changes_no_answer_owner_or_state`, `test_a_pick_that_is_neither_on_nor_off_is_refused`, `test_an_answer_stands_whatever_the_pick_says`, `test_an_older_log_folds_to_the_same_switches_with_no_pick`, `test_a_report_row_carries_the_pick_into_its_event_and_the_switch`, `test_a_report_row_with_no_pick_keeps_the_pick_on_record`, `test_a_report_row_with_a_pick_that_is_neither_is_refused`, `test_the_waiting_list_gives_the_lead_s_pick_for_an_unanswered_landed_switch` (the done-when's first half), `test_an_answer_before_landing_and_a_person_only_step_carry_no_pick_line` (an answer given before landing, approved but still off, a person-only step), `test_the_index_body_and_the_api_carry_the_pick`, `test_the_switch_view_says_the_pick_or_that_it_is_pending`, `test_open_questions_gives_the_pick_beside_the_question`.
Changed, as the pinned sets and the new requirement ask: `test_switch_cli.py` (its `record` helper passes `--pick on`), `test_switch_surfaces.py` (the API item has `pick`), `test_switch_how.py` (`FIELDS` has `pick`), `test_switch_shown.py` (the facts of an unanswered legacy switch say the pick is pending), `test_report_block.py` (`FILL` gives the row's `pick`), `test_references.py` (`DERIVED`).
The Landed, Installed, Still off and On sends are unchanged: `test_switch_landing.py`, `test_notice_timer.py`, `test_notice_passes.py`, the `test_finish*.py` files and `test_landed.py` stand unchanged and pass.

Runs:
- 13 switch, report, references, events and state files after the code: 814 passed, 14 red, every one an expected change (the typed command now wants a pick, and the pinned sets above); after those changes, 20 files (those and the connector, API, list, verdict, index and finished-list files): 1209 passed in 63 s.
- The whole rounds suite at S1's code (before the page fix below): 13192 passed, 72 failed, 7 skipped in 28:45. 68 of the reds are `test_rule.py`, red at the base too (`git stash`: the same 68 fail there, `moxi rounds: error: unrecognized arguments: Q1` from the typed `rule ROUND Q1`, an environment matter of this sandbox, not mended). The other 4 were `test_page.py` (`test_counted_is_what_the_summary_counts_and_the_board_still_fits_its_shape`, `test_the_feed_is_the_board_s_day_acts_counted_items_and_open_builds_in_its_shape`, `test_every_record_fits_its_shape`, `test_the_operators_switches_ride_under_waiting_and_their_record_resolves`), green at the base: the page's shape refused `pick`. Mended by keeping `pick` out of `SwitchRow.data()`; then test_page with the pick, surfaces, list, API and open_questions files: 237 passed.
- ruff, `moxi-dev check --only names` and `--only refs` on rounds: clean.

What S2 must know: the index body and the listing go through `listing._switches`; `SwitchRow.data()` is the page's shape, so a new body field must be popped there.

## S2: switches of ended rounds

Commit ee7cea103 (`rounds: an ended round takes the answer and the mark for its landed switches`).

What it built:
- `switches.takes_settling(name, switch_id, what)`, the one gate of what an ended round still takes for a switch. It is B1's `_takes_mark` widened in place, not a second rule beside it: the round takes new work; or the switch is an install step (B1's case, unchanged); or it is an open switch of the round's landed work. `switches.mark` runs it as before (`"a mark"`), and `ruling.rule` now runs it, for a switch's answer `N<n>=on|off`, where it ran `ending.takes_new_work(name, "a new ruling")`. Every other ruling, a kind given with `--build-kind`, a new switch (`record`), a restatement (`restate`), a question and a build stay refused on an ended round as before.
- `switches.of_landed_work(state, one)`: an install step; a switch whose stage has a landing on record (`finished.landed_stages`, new, from B1's `_landed`: a `finish.done` after a merge action that put the build on its target, or a `queue.landed` with its landing); or a switch with no stage that is due (`is_due`) once the round has a landing. A switch whose stage never landed, or that left the plan (state `left`, not open), takes neither an answer nor a mark there.
- The answer in an ended round sets `Ruled.ended`, so `moxi rounds rule` notes that the round was closed or dropped and stays as it ended. Nothing reopens: the write is the one `ruling.recorded` (or `switch.marked`) event and the round's status and `ending.how` stay.
- The connector's `answer` tool and the page's answers go through `pageacts`, which calls `ruling.rule`, so they take the same answer with no change of their own.
- `index.py`: the switch body carries `landed` (`of_landed_work`); `DERIVED` 51 to 52. `listing._settles`: `list --waiting`, `waiting()`, `operator_items()` and so `open_questions` list a switch of an ended round while it is open and of landed work (`landed` in its body), and read the core for its key as for an open round's; once answered off, marked, or answered on (then the lead's step), it leaves the operator's lists as any switch does. `SwitchRow.data()` pops `landed` with the other internal fields.
- README: the command row gives `--pick`; the Switches part gets "The lead's pick" and a paragraph on ended rounds. CHANGELOG: two entries under Unreleased.

Tests: new `tests/test_switch_ended.py` (19, most for a dropped and a closed round both): `test_the_landed_switches_of_an_ended_round_stay_in_the_waiting_list`, `test_an_answer_in_an_ended_round_is_recorded_and_reopens_nothing`, `test_an_answer_off_settles_a_keyless_switch_and_it_leaves_the_list`, `test_a_mark_in_an_ended_round_is_recorded_and_reopens_nothing`, `test_the_connector_s_answer_is_recorded_in_an_ended_round` (the lead is told, through a comms stub), `test_open_questions_lists_the_landed_switch_of_an_ended_round`, `test_a_switch_whose_stage_never_landed_takes_no_answer_or_mark`, `test_an_ended_round_admits_no_other_switch_or_ruling_on_the_way`, `test_a_switch_settled_already_takes_no_second_answer_there`, `test_a_switch_that_left_the_plan_stays_as_it_was`. Changed: `test_references.py` (`DERIVED`). B1's `test_an_install_step_is_marked_in_a_closed_round_and_reopens_nothing` stands unchanged and passes.

Runs:
- `test_switch_ended.py` alone: 19 passed (after one fixture fix: the round needed a lead for the connector's answer to be recorded and told).
- 20 files around it (the switch files, test_switch_pick, test_switch_ended, test_references, test_install_step, test_page, test_connector_answer, test_finished_list, test_finished, test_drop, test_index, test_ready_list): 752 passed in 57 s.
- The whole rounds suite at S2's code: 13215 passed, 68 failed, 7 skipped in 27:49; the 68 are `test_rule.py`, red at the base as said under S1, and nothing else is red.
- The rounds browser tests in Chromium (`-m browser`), in two parts: `-k "test_browser_page or test_browser_rounds or test_browser_round"` 181 passed in 9:19, and the rest (`test_browser_acts`, `test_browser_answers`, `test_browser_home_*`) 47 passed in 2:32. No page file changed, so no render test was added.
- ruff, `moxi-dev check --only names`, `refs`, `pronouns`, `machine`, `times` on rounds: clean. `moxi-dev check --only lint packages/rounds`: lint pass (import rules, deptry). `moxi-dev check --static` (with a local `main` set to the base): exit 0, every step passing or not run.

## Each place that writes a switch, and what it does without a pick

- `moxi rounds switch` (typed, `switches.record` with `require_pick`): refuses a new `--needs lead` switch with no pick while no answer stands for it, printing the same command with `--pick on|off`; a `--needs operator` switch goes ahead with none.
- `switches.record` called from code (`require_pick` False): records with no pick, as every caller before did; the lists say the pick is pending.
- `moxi rounds switch ROUND N<n>` (`switches.restate`): `--pick` is optional; without it the pick on record stays.
- A build report's `[[switch]]` rows, through `moxi rounds verdict` (`verdicts.record`): `pick` is optional; a row without one is read as before and never stops a verdict, a hand-in or a finish; a new switch from it has no pick, and a restated one keeps its pick.
- The install step a finish records (`switches.install_entry`) and the install sweep's (`install_steps`): no pick, none asked (it is no choice).

## Decisions the design left open

- D1 (minor, forecloses nothing): the pick is required only in the typed command, `moxi rounds switch`, as the commission's sentence refusal sits in the typed command; `switches.record` takes `require_pick` and its other callers (tests, code) record as before. A report row's pick is optional, so an older builder's report stops nothing.
- D2 (minor, forecloses nothing): "a new unanswered feature choice" is read as `needs = "lead"` with no answer standing for its id: the only switch whose open step is the operator's answer (`ANSWER_OWED`). A `--needs operator` step, which the operator does, needs no pick but takes one.
- D3 (minor, forecloses nothing): the page files are unchanged. The page's strict `SWITCH` shape refuses a new field, so `SwitchRow.data()` (what the page reads) leaves `pick` and `landed` out and the listing's data adds `pick`. The page shows no pick; if the lead wants it there, that is one line in `page.py`'s `SWITCH` and the page's own wording: a question for the lead, as the note says.
- D4 (minor, forecloses nothing): "landed work" for a switch with no stage is a switch that is due (`is_due`: every stage of the plan finished) once the round has a landing. In a dropped round with a stage left unfinished such a switch is not due, so it stays as it was there.
- D5 (minor): `index.DERIVED` goes up once for each slice (51, 52), so the rows are made again once for each.
- D6 (minor): the wording is mine: `the lead's pick: on`, `the lead's pick: still pending`, and the refusal `a new switch an agent can turn on carries the lead's pick, on or off: what the lead recommends the operator answers`.

For B3 (named, not built here): the bullet's switch wording and anything said "at delivery"; `moxi rounds finished` still gives an open switch as B1 wrote it (`finished._switch_said`), without the pick; the page shows no pick (D3).

Switches: none added (the pick is on by its nature, and the ended-round answers are on as built). Deploy steps: none; the index rows are made again on their own after the upgrade.

## The cloud session

- The notes copy: `/home/user/moxi-notes`, beside the moxi checkout, 780M and 37820 files; how long its clone took can't be told from here. Files read: `notes/designs/finished-rounds-told/cloud-prompt-b2.md`, `brief-b2-build-1.md` (whole), `note-b2.md` (whole), `design.md` (sections 4 and 6 and the data block's B2, R9, E3 and the traces), `design-records.md#v3-stages`, `lead-notes.md#fold-v3` (L14), `b1-build.md` (its decisions and S2's parts), `slices-b2.txt`. Files I was sent to that were not there: none; the brief's `b2-build.md` is written here as this file.
- Not possible here, which a builder on the lead's computer does:
  - the moxi rounds commands (claim, next, check, merge-target, finish, switch) and the round store; no switch was added, so none needed recording;
  - mini-2 and mac-1, so no Windows or macOS run (owed below);
  - the commit skill's `moxi repo rules` and its Commit-Check trailer: the commits end with `[skip ci]` instead;
  - the module-shaping skill: I read CONTRIBUTING.md instead, kept the new surface in the modules that own it (`switches`: `pick`, `pick_pending`, `pick_said`, `of_landed_work`, `takes_settling`; `finished.landed_stages`; `report_block.PICKS`), and put each new `__all__` entry in its sorted place;
  - Firefox and WebKit runs and a render set.
- Installed or worked around: `/etc/uv/uv.toml` with `native-tls`, the `checker` user, uv and the CA bundle copied, `tini` from apt, `safe.directory` (about 1 min together); the Chromium symlinks for Playwright revision 1248 to the preinstalled 1243 (1 min); a first baseline of the whole suite was stopped by me at 14%, as it read the tree I was editing and would have held the one pytest run for 30 minutes (so the base was checked file by file with `git stash` where a red showed: about 1 min); `git branch -f main` to the base, locally only and never pushed, so `--static` had a base (seconds); the `test_rule.py` reds, red at the base, not mended.
- Times (UTC): first command 20:57:48; last push 22:37Z (this report). Of the wall time about 80 minutes were test and check runs: the two whole suites (28:45 and 27:49), the browser parts (11:51), `--static` (3:47) and the targeted runs (about 6 minutes).
- My token count, taken 22:37Z from this session's transcript (`/root/.claude/projects/-home-user/<session>.jsonl`), once per message id: input_tokens 333, cache_read_input_tokens 33422568, cache_creation_input_tokens 245745, output_tokens 81373, requests 176.

## Hand-in

state: done
left: none
owed: Windows run of the changed tests on mini-2: `uv run --locked python -m pytest packages/rounds/tests/test_switch_pick.py packages/rounds/tests/test_switch_ended.py packages/rounds/tests/test_switch_cli.py packages/rounds/tests/test_switch_surfaces.py packages/rounds/tests/test_switch_how.py packages/rounds/tests/test_switch_shown.py packages/rounds/tests/test_report_block.py packages/rounds/tests/test_references.py packages/rounds/tests/test_page.py -n 2`
owed: macOS run of the same on mac-1: `uv run --locked python -m pytest packages/rounds/tests/test_switch_pick.py packages/rounds/tests/test_switch_ended.py packages/rounds/tests/test_switch_cli.py packages/rounds/tests/test_switch_surfaces.py packages/rounds/tests/test_switch_how.py packages/rounds/tests/test_switch_shown.py packages/rounds/tests/test_report_block.py packages/rounds/tests/test_references.py packages/rounds/tests/test_page.py -n 2`
owed: Firefox and WebKit runs of the rounds browser tests, as the lead's computer runs them: `uv run --locked python -m pytest packages/rounds -m browser -n 2` in each browser
owed: the scoped check of the tip: `moxi rounds check moxi/finished-rounds-told B2 --wait`, then the finish, which the lead queues

Both slices are built and committed: S1 in 3aeed6c1c, S2 in ee7cea103, on `claude/cloud-build-frd-b2`; nothing of the brief is left in the tree uncommitted. The done-when holds in tests: `test_the_waiting_list_gives_the_lead_s_pick_for_an_unanswered_landed_switch` and `test_the_landed_switches_of_an_ended_round_stay_in_the_waiting_list` give the lead's pick in `list --waiting`, and `test_an_answer_in_an_ended_round_is_recorded_and_reopens_nothing` records an answer in a dropped and a closed round without reopening it. No switch was added and there is no deploy step. The only reds in the whole suite are `test_rule.py`'s 68, red at the base as well. A question for the lead, if wanted: whether the page should show the pick (D3).
