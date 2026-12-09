# Cloud report: exit dialog accepts a scheduled task (slots)

## Start commit
`7b8491c9dd51f0e08a6d0833e2d9593ba053274f` (present after the ci/ fetch; used as given).

## What was built (packages/slots only)
- `src/moxi_slots/screens.py`: `CLAUDE_EXIT_DIALOG`'s `Items.kinds` is now
  `("shell", "monitor", "scheduled task")` (unmarked list, added as written). The comment
  above the table now says shells, monitors and scheduled tasks may be listed. No other
  change: same key (Enter alone), same option, no Stay path, no new held word.
- Parser: unchanged. `_items_why` takes the kind as the text before the first `" · "`
  (`text.split(sep, 1)[0]`), so `scheduled task` is read whole; the comparison is exact
  tuple membership, so `scheduled` or `scheduled tasks` do not pass.
- `tests/fixtures/screens/claude-exit-scheduled-task-120.plain.txt`: new fixture, the
  captured bottom rows verbatim (a 120-wide row of U+2594 on top, the neutral
  "3,13,23,33,43,53 * * * * · Run the hourly sweep…" item text). No Claude Code version
  was given, so the name carries none.
- `tests/test_screens.py`, `tests/test_answer.py`: tests below; the table pin in
  `test_the_four_screens` updated.
- `README.md`: the line on the exit dialog now says "while background shells, monitors
  or scheduled tasks run". `CHANGELOG.md`: one Unreleased entry. Version not bumped
  (the package's Unreleased section carries other unreleased entries at 0.1.2).

## Tests added
- `test_screens.py::test_exit_dialog_with_a_scheduled_task_is_a_full_match_on_its_first_option`:
  the fixture's rows below a full-width `─` rule fully match `CLAUDE_EXIT_DIALOG`, the
  marked row is the option row, and it is "❯ 1. Exit and stop tasks".
- `test_screens.py::test_exit_dialog_with_an_unknown_kind_beside_a_scheduled_task_is_not_a_full_match`:
  the fixture with its row replaced by `subagent · ...`, and with a `subagent` row added
  beside the scheduled task, is present but not a full match, why "the item row 'subagent...".
- `test_screens.py::test_exit_dialog_item_of_another_kind_is_not_a_full_match`: two new
  parameters, `scheduled · x` and `scheduled tasks · x`, pin that the kind matches whole.
- `test_screens.py` EXPECTED: the new fixture by itself is expected to match nothing (see
  "Lead must know").
- `test_answer.py::test_exit_dialog_with_a_scheduled_task_row_is_one_read_then_enter`:
  the fake pane with a scheduled-task row is answered with one Enter on option 1 and ends.
- `test_answer.py::test_exit_dialog_with_a_scheduled_task_and_a_subagent_row_sends_nothing`:
  a subagent row beside it gives `mismatch` and no key.
- With the table change reverted, the 5 new/updated tests fail and the rest pass.

## Suites run (as an unprivileged user, sandbox setup per the brief; tini not installed, not needed)
- `pytest -q -n 4 tests/test_screens.py tests/test_answer.py`: 100 passed, 0.66 s.
- Whole slots suite, `pytest -q -n 4`: 606 passed, 6 failed, 0 skipped, 68 s wall.
  - 3 fail identically on the untouched start commit (`git stash`):
    `test_live_slots.py::test_remove_kills_only_idle_unoccupied_unheld_slots`,
    `::test_remove_all_free_skips_and_says_why`, `::test_the_teardown_refuses_while_a_slot_is_busy`,
    all "timed out waiting for sleep in the home pane" (`pane_current_command` never reads
    `sleep` in this container's tmux). Sandbox, not this change.
  - 3 are load-timing flakes under `-n 4` on this 4-CPU container:
    `test_live_launch.py::test_a_missing_cwd_or_unknown_program_fails_and_never_starts`,
    `test_live_runs.py::test_a_hook_that_cannot_start_leaves_a_line_for_the_doctor`,
    `::test_a_kill_by_sighup_is_recorded_with_its_signal`. They passed on the start
    commit's run and pass alone twice in a row with this change (3 passed, ~1.4 s). None
    touches screens.
- `moxi-dev check --only {refs,names,ruff,renames,pronouns,machine,times,lint} packages/slots`:
  all exit 0.

## Scan
`moxi publishing scan --ci --rev HEAD --from 7b8491c9d... .` first exited 3 with one hit:
the build commit's message carried a `Claude-Session:` session link ("message line 16,
session-link"). The line was dropped from the build commit (it keeps
`Co-Authored-By`), both commits were remade, and the scan then exited 0. My own read of
the diff found no home path, machine or user name, token or key.

## Decisions left open
- Fixture name without a Claude Code version (minor; forecloses nothing; rename when the
  version is known). README's "fixtures cover 2.1.289 to 2.1.326" left as is.
- Kind tuple order: kept the table's order and appended (the tuple is not sorted or
  marked) (minor).

## Lead must know before the local checks
- MAJOR: the brief says the row above the captured dialog is U+2594 (`▔`). slots' rule
  is `─` (U+2500) only (`RULE`, `is_rule`), and every exit fixture so far (2.1.296, 2.1.314)
  draws `─` above the dialog. The captured bottom rows alone therefore hold no region, and
  `find(SCREENS, ...)` returns None for them (pinned in EXPECTED). The scheduled-task
  tests put the capture below a `─` rule, as the existing fixtures and the `dialog()`
  helper do. If the live pane has a `─` rule somewhere above the `▔` row (the region is
  everything below the last `─`, so the `▔` row is harmless), this change is the whole fix,
  as the design says. If the live pane has no `─` rule above the dialog, the exit still
  ends `no-dialog` for "no full-width rule on screen", and reading `▔` as a rule is a
  separate change this stage was told not to make. Worth one full-pane capture to settle.
- Nothing carries the stopped scheduled task to the next session (no code does).
