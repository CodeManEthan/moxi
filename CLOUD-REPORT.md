# Cloud report: exit dialog below a ▔ rule

Start commit: 61424a520d8fb6d65fe0d2223a5081c2475ac645 ("slots: the exit dialog may list a scheduled task").
Build commit: f48ded434 (one commit on top; the start commit is untouched).

## What was built (packages/slots only)

- `src/moxi_slots/screens.py`: new constant `TOP_RULE = "▔"` (exported in `__all__`
  next to `RULE`). `is_rule` takes a row of only `─` or only `▔`, at least the pane's
  width, as a full-width rule; a row mixing both is not one. `region` keeps its "last
  such row" rule, now over both kinds. The `─` path is unchanged. Module docstring and
  the reader's comments say the rule may be `─` or `▔`. `answer._region_rows` (the
  mismatch store) calls `is_rule`, so it follows unchanged code.
- `tests/fixtures/screens/claude-2.1.340-exit-scheduled-task-200x50.plain.txt`: the
  live 200x50 capture, written by script from the given row map (row 40 = 200 × U+2594,
  U+00A0 after "⎿ " in rows 10 and 11, row 4 neutral `~/project`, no U+2500). Named as
  the other versioned fixtures, `claude-<version>-<what>-<width>x<height>`.
- `tests/test_screens.py`: EXPECTED entries for the new fixture (full match, marked
  "Exit and stop tasks"); the start commit's `claude-exit-scheduled-task-120.plain.txt`
  now matches by itself (its only rule is a 120-wide `▔` row), so its expectation moved
  from "no screen" to a full match. Docstring notes the 2.1.340 capture is kept whole.
- `tests/test_answer.py`: `FakeDialog` takes `rule=` (default `─`); a `CapturedExit`
  fake serves a whole captured pane at its own width.
- `README.md`: screens matched below the last full-width rule, a row of `─` or `▔`;
  fixtures cover 2.1.289 to 2.1.340.
- `CHANGELOG.md`: the start commit's Unreleased entry says the top rule may be `─` or
  `▔`. Version not bumped (the Unreleased lines don't bump it).

## Tests added

test_screens.py
- `test_the_2_1_340_exit_capture_has_no_dash_rule_and_matches_below_its_top_rule`: the
  capture has no `─`, row 40 is 200 `▔`, and CLAUDE_EXIT_DIALOG fully matches with the
  marker on "1. Exit and stop tasks".
- `test_a_top_rule_narrower_than_the_pane_is_not_full_width`: same width rule for `▔`.
- `test_a_top_rule_holds_the_region_as_a_dash_rule_does`: same region either way.
- `test_the_last_rule_of_either_kind_starts_the_region`: last row of either kind wins.
- `test_a_row_of_both_rule_characters_is_not_a_rule`.
- `test_exit_dialog_below_a_top_rule_with_another_kind_is_not_a_full_match`
  (5 params: subagent, bare text, shells, scheduled, scheduled tasks).
- `test_the_2_1_340_exit_capture_with_a_subagent_listed_is_not_a_full_match`: the live
  capture with "subagent · noop" replacing or added beside the scheduled task fails.
- The two EXPECTED entries run through `test_the_matcher_over_each_fixture`.

test_answer.py
- `test_exit_dialog_below_a_top_rule_is_one_read_then_enter`: Enter only, ended.
- `test_exit_dialog_below_a_top_rule_with_a_subagent_row_sends_nothing`.
- `test_the_2_1_340_exit_capture_is_answered_with_enter_on_exit_and_stop_tasks`: the
  whole live capture driven through `drive` → outcome ended, keys ["Enter"].
- `test_a_mismatch_below_a_top_rule_saves_the_rows_below_it`.

None waits on real time, a process or a socket (the fake pane has its own clock), so no
five-times runs were needed.

## Suites run (as an unprivileged user)

- test_screens.py + test_answer.py: 116 passed, 0 failed, 0 skipped, 0.6 s.
- Whole slots suite (-n 4): 624 passed, 4 failed, 0 skipped, 68 s wall.
- moxi-dev check --only refs/names/ruff/renames/pronouns/machine/times: all exit 0.
- moxi-dev check --only lint: slots clean; overall exit 1 on moxi-dev only.

## Failures and causes (all sandbox / outside slots)

- test_live_slots.py: `test_remove_kills_only_idle_unoccupied_unheld_slots`,
  `test_remove_all_free_skips_and_says_why`, `test_the_teardown_refuses_while_a_slot_is_busy`:
  "timed out waiting for sleep in the home pane". They fail identically on the start
  commit (rerun there with my changes stashed). Cause: `respawn-pane ... "sleep 60"` runs
  via `/bin/sh -c`, and here `/bin/sh` is dash, which forks `sleep` instead of exec'ing
  it, so `pane_current_command` reads `sh`, never `sleep`.
- test_live_runs.py::`test_the_hook_reaches_a_state_dir_with_awkward_characters`: failed
  once under -n 4 and passed on a -n 2 rerun; it doesn't touch screens.
- lint (moxi-dev): deptry DEP001 `'_wmi' imported but missing` in packages/moxi-dev
  tests (a Windows-only module, on Linux); outside slots, untouched.

## Decisions left open

- `▔` is a rule for every ruled screen, not only the exit dialog, because the reader
  (`is_rule`/`region`) is shared by all screens and the mismatch store. Minor. It
  forecloses nothing: no other fixture holds `▔`. If a later Claude Code draws `▔`
  rows elsewhere (e.g. under a prompt box), a dialog above it would read as history, as
  with `─` today; a per-screen rule set would be the narrower alternative.
- New public name `TOP_RULE` in `screens.__all__`. Minor.

## Deploy / lead notes

- No config or settings change. Nothing outside packages/slots changed.
- The build commit's last line is `[skip ci]`; drop this report commit.

## Scan

`moxi publishing scan --ci --rev HEAD --from 61424a520d8fb6d65fe0d2223a5081c2475ac645 .`
first hit (exit 3) on the build commit message's `Claude-Session:` session-link line;
that line was taken out of my build commit (amended, matching the start commit's
trailer style) and the rescan exited 0 with no findings. My own read of the diff found
no home path, machine name, user name, token or key.
