# Report: build levels as declared events; a level ends an urgent mark

Start commit: 62b10f606dbd285d9f174c1478c2c3926502b0dd (present after the ci/ and claude/ fetch).
Branch: claude/cloud-ul-b3-level-marks. Build commit: 52374c73a98457707835734465997c94175df694.

Nothing of this stage was in the start commit: `build.level` was not a declared type
(levels.py and the tests wrote it by hand), `urgent_by`/`standing` ignored it.

## Files, and why each changed (packages/rounds)

- `src/moxi_rounds/events.py`: new type `build.level` beside `build.claimed` (fields
  stage, build, kind, level, as_set, rank, unblocks, reason, record, agreed, by; required
  stage, level, as_set, rank, by), with its comment; `kind` on `stage.start_set`;
  `level`, `as_set`, `rank` on `queue.join`; the comments of those two and of
  `queue.urgent` (the mark counts only while no `build.level` is on record).
- `src/moxi_rounds/state.py`: `"build.level": _kept` in `_HANDLERS`, beside `build.claimed`.
- `src/moxi_rounds/board.py`: `build.level` in `ACT_WORDS` ("level set") and in
  `EVENT_STEPS` (`steps.COMMISSION`), each on its own line after `build.claimed`'s.
- `src/moxi_rounds/queue_log.py`: constant `LEVEL` (+ `__all__`); private `_leveled`;
  `urgent_by` answers None once a `build.level` of the stage stands after the current
  build's commission (mark before or after it); `standing` gives `urgent` False then,
  also for an urgent join; docstrings of the module, `Standing` and `urgent_by`.
- `src/moxi_rounds/levels.py`: the one line `LEVEL = queue_log.LEVEL`.
- `README.md`: "Urgency levels and kinds": a paragraph on what a level on record holds
  and that no command writes one yet; "Joining": the urgent mark counts only while the
  build has no level on record.
- `CHANGELOG.md`: one bullet first under "## Unreleased".
- `tests/test_events.py`, `tests/test_board.py`, `tests/test_queue_join.py`,
  `tests/test_levels.py` (the build_levels test fitted there, beside `by_hand`).
- `tests/test_state.py`: no change needed: both its handler test and
  `NOT_APPLIED_HERE` follow `events.TYPES`, so `build.level` is covered (it passes).

## Tests added, and what each proves

test_events.py:
- list of types now holds `build.level` (the one changed expectation, as allowed).
- `test_a_level_set_passes_with_all_its_fields_and_with_the_required_ones_alone` (also with `keeps_urgent_place` in as_set).
- `test_a_level_set_refuses_a_field_it_does_not_list`.
- `test_a_level_set_without_a_required_field_is_refused` ×5 (stage, level, as_set, rank, by).
- `test_a_self_start_may_name_a_kind_and_passes_without_one` (and refuses an unknown field).
- `test_a_join_may_name_its_level_and_passes_without_one` (and refuses an unknown field).

test_state.py (existing, unchanged): every type has its handler; `build.level` changes only the history (via `NOT_APPLIED_HERE`).

test_board.py: new rows: `build.level` of B2 belongs to (`commission`, B2); its words are "level set".
The existing "no type is said by its name" test also covers it.

test_queue_join.py (lines through `log.append`, so the real check runs):
- `test_an_urgent_mark_names_who_made_it_until_a_level_is_set_after_it`
- `test_an_urgent_mark_written_after_a_level_counts_for_nothing`
- `test_a_level_of_another_stage_leaves_an_urgent_mark_as_it_is`
- `test_a_level_of_an_earlier_dropped_build_leaves_the_new_builds_mark_as_it_is` (level, operator drop, recommission with `existing=True`, mark → named)
- `test_a_build_that_joined_urgent_stands_urgent_until_a_level_is_set` (in the queue; `line()` words with and without ", urgent")
- `test_an_ejected_build_stays_urgent_only_while_it_has_no_level` (after a `queue.ejected`; `line()` with and without STAYS_URGENT)
- `test_a_build_finished_urgent_and_given_a_level_joins_plain_again[False|True]`: through `main`: `finish --urgent`; `show` says "(marked urgent by …)"; with a level line it does not; after leaving the queue, the plain `finish` joins `urgent` false; without a level it joins urgent true, as today.

test_levels.py: `test_a_level_appended_through_the_log_is_read_as_one_written_by_hand`.

A mutation check (`_leveled` forced False) made 5 of the new queue_join tests fail; restored.

## No code writes `build.level` or a join's `level`

`grep -rnE 'Entry\((queue_log\.|levels\.)?LEVEL|append\([^)]*LEVEL|"build\.level"' src` gives only
the constant (queue_log.py:43), the two board rows, the fold row and the EventType
declaration. `grep -nE '"level":' src/moxi_rounds/joining.py src/moxi_rounds/batching.py`
finds nothing. Only tests write these lines.

## An older rounds with a log holding the new lines (run, not read)

A `git worktree` of the start commit in a temporary folder, its own `moxi_rounds` on
PYTHONPATH (confirmed: its queue_log has no `LEVEL`), a throwaway probe test in that
worktree using its fixtures; the worktree was removed with `git worktree remove --force`
by its full path and pruned.
- Log: commission, check, verdict, `finish --urgent` (`queue.urgent` + `queue.join`),
  then a hand-written `build.level`. `moxi rounds show` exits 0; the history lists it
  as `8 … lead  build.level  B1` (type and stage); the build still reads urgent:
  `queue: queued at …, urgent (marked urgent by builder)`, `urgent_by` = builder,
  `still_urgent` True.
- Then a leave and a hand-written `queue.join` with `urgent` false and `level`,
  `as_set`, `rank`: `show` exits 0, lists it as `queue.join  B1`, ignores the three
  fields, and reads the standing as "queued at …, urgent" (the old mark still counts);
  `next` exits 0 with the same.
So an older rounds reads the log and keeps treating the build as urgent; no refusal.

## Suites run (umask 022, as an ordinary user, UV_PYTHON=3.12)

- Touched tests (test_queue_join, test_events, test_board, test_state, test_levels, test_keep_sorted): 496 passed, 22 s.
- Whole packages/rounds suite, `-n 4`: 8288 passed, 68 failed, 5 skipped, 728 s.
  All 68 failures are in tests/test_rule.py (`moxi rounds: error: unrecognized
  arguments: Q1` from argparse). The same 68 fail at the start commit with my change
  stashed (68 failed, 99 passed), so they are this sandbox's (its Python 3.12.3 argparse),
  not this change's.
- Browser tests (`-m browser`, `-n 2`, PLAYWRIGHT_BROWSERS_PATH to a folder of symlinks naming build 1248): 139 passed, 338 s.
- Five runs under `-n 2` of the new queue_join tests (their fixture runs a check subprocess): 8 passed each time (3.1–4.0 s).
- `moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames, release, pronouns, machine, times, reads pass), 351 s.
- `moxi-dev check --only lint`: exit 1 only for the known deptry `_wmi` finding in packages/moxi-dev/tests/test_kit.py; nothing in rounds.
- After a final comment edit: refs, ruff, names, pronouns, machine each exit 0.

## Readings followed (decisions)

- Required on `build.level`: stage, level, as_set, rank, by; the rest optional. Minor; forecloses nothing (the writer will refuse a change with neither reason nor record).
- `build` holds the commission's `build` id, as `build.claimed` does. Minor; no reader uses it.
- `build.level` is `_kept` in the fold. Minor.
- Board: `steps.COMMISSION`, words "level set". Minor.
- `LEVEL` lives in queue_log.py (in `__all__`, after `URGENT`: that `__all__` is unmarked and in definition order, so added "as it is written"); levels.py takes it from there. Minor.
- `Standing.urgent` is False once a level is on record, also for an urgent join. Minor; it is what keeps `next`/`show` from saying "it stays urgent".
- A `stage.start_set` with only `kind` gives the self-start nothing; the comment says the self-start reads only the builder and the brief. Minor.
- `show` names `build.level` by type and stage in the history (checked by the run above for the old code; the new code is the same there). Minor.
None turned out wrong against the code.

## What didn't fit, for the lead

- joining.py's module docstring still says a marked build "joins as an urgent member at
  every join … until it lands or is dropped (`queue_log.urgent_by`)". With a level on
  record that is no longer the whole story; joining.py was off limits, so it is left for
  the stage that changes joining.
- A member already in the queue file as urgent stays urgent there (queue view's member
  line and the lander read the queue file, not the round's log) until it leaves; only
  the round-log readers (`urgent_by`, `standing`, `still_urgent`, "urgent, out of the
  queue") drop the mark now. That matches "the lander as today" until the lander-by-level
  stage lands; no command can write a level yet.
- `STAYS_URGENT` ("until it lands or is dropped") is shown only while the mark counts, so it was left as it is (tests pin it).
- Known and left: with a level on record, `finish --urgent` still joins urgent and writes `queue.urgent`.

## Owed by the lead on Windows and macOS

tests/test_events.py, tests/test_board.py, tests/test_queue_join.py, tests/test_levels.py
(and tests/test_state.py, unchanged but covering the new type). Nothing in the new tests
depends on Linux.

## Deploy steps

None: no config, setting, store migration, log format version or interface number.

## Scan

`moxi publishing scan --ci --rev HEAD --from 62b10f606dbd285d9f174c1478c2c3926502b0dd .`:
exit 0, no findings printed (only uv's deprecation warnings about `native-tls`). My own
read of `git diff 62b10f606..HEAD` found no home path, machine or user name, token or key.
