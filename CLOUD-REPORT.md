# Cloud report: a build report that changes a switch's `how` says so

effort: high

## Before the local checks

- Nothing in the task text had to be left out. No file outside the named ones was
  needed. No interface number, dependency or version changed. No deploy step.
- The start commit had none of this: `_restated` replaced `how` with nothing said, and
  nothing in `show` or `verdict` spoke of it. All of it is built here.
- A `how` can never hold a line break on record: `moxi rounds switch --how` refuses one
  (`switches._line`), and a report's `how` is a one-line key (`datablock.line`). So the
  printed command is proven to give back a text with a line break at the shell level
  (the argv the shell hands over), not through the verb. `--how` also strips leading
  and trailing white space, so a restored text that had some comes back without it.
  Neither is changed here.
- The 68 failures of `tests/test_rule.py` in the full suite are this sandbox's: the same
  68 fail at the start commit in a clean worktree (68 failed, 102 passed). Each is
  `moxi rounds: error: unrecognized arguments: Q1`, where the test gives the
  positional after the options. The venv's Python here is 3.12.3; I judge the cause to
  be that interpreter's argparse, not checked further.

## Start commit

`2bd5ace0227373e32633bdb0eef88db33030fa82` (Merge branch 'git-call-loadout-sessions',
2026-12-24), on branch `claude/cloud-rsw-b1-switch-how-said`.

## What was built, file by file (packages/rounds)

- `src/moxi_rounds/switches.py`
  - `HowChange` (frozen dataclass): `id`, `before`, `now`, `report`, `n` (the line of
    the verdict's event), with `data()`.
  - `Switch.replaced: HowChange | None = None`: the change a report made to `how`
    that stands, its `before` being the earlier text to keep in sight.
  - The fold moved into `_fold(state)`, which returns the switches and every change of
    a `how` a report's row made; `of_round` returns the first part as before.
    `hows_changed(state, n)` gives the changes of the verdict event at line `n`, each
    with the text the switch held just before that row.
  - Both ways a row meets a switch (by id, by the key of an open one) go through one
    inner `restated`, which records the change when the row's `how` differs from the
    one on record by more than white space (`_same_words`: the texts split on white
    space compare equal), and sets or clears `replaced`.
  - The earlier text kept: the `how` a `switch.recorded` or `switch.changed` event
    gave last; for a switch whose first `how` came from a report row, that first one.
    A `switch.changed` with a `how` clears `replaced`; one with only `stage` or `needs`
    keeps it. A later report that gives the earlier words back clears it.
  - `how_line(name, switch_id, how, *, shell=None)`: `moxi rounds switch NAME N<n>
    --how TEXT`, each word quoted by the package's own `fix_step.quoted` (POSIX
    `shlex.quote`; PowerShell single quotes on Windows, an apostrophe doubled).
  - Module docstring: a paragraph on a `how` a report changed. `__all__` gains
    `how_line`, `HowChange`, `hows_changed`.
- `src/moxi_rounds/verdicts.py`: `Recorded.hows`, filled for a build or step report
  from `switches.hows_changed(after, verdict.n)`; module docstring says the verdict is
  recorded and the result names each such switch.
- `src/moxi_rounds/cli.py` (`_verdict`, what prints the verdict's output): after the
  waiting items, for each change:

  ```
  switch N1: this report changed its how
    was: OLD
    now: NEW
    to put the old one back: moxi rounds switch proj-a/a-round N1 --how 'OLD'
  ```
- `src/moxi_rounds/showing.py`: each switch's `--json` row gains `how_replaced`
  (`{"before", "now", "report", "n"}` for an open switch so changed, else `None`; a
  closed switch always `None`). `show` prints one line under such a switch, after its
  facts: `how before: OLD   replaced by: REPORT` (`replaced_line`). The module and
  `_switches` docstrings say so.
- `README.md` (Switches, where a row restates a switch) and `CHANGELOG.md` (a bullet at
  the top of Unreleased).
- `tests/test_switch_how.py` (new, 25 tests).

## Tests added (tests/test_switch_how.py) and what each proves

Part 1, the verdict:
- `test_a_row_by_its_id_that_changes_how_is_a_change_with_the_old_and_new_text`: by
  id, the change has the old and new text and the report; the newest `how` stands.
- `test_a_row_by_the_key_of_an_open_switch_that_changes_how_is_a_change_of_it`: by key.
- `test_a_row_with_the_same_words_or_no_how_is_no_change[the-same-text|no-how|an-empty-how|white-space-alone]`:
  by id and by key, none of these is a change, and none leaves a line.
- `test_a_new_switch_a_row_records_is_no_change`, `test_a_change_is_given_only_for_the_verdict_that_made_it`.
- `test_the_command_run_through_a_posix_shell_gives_back_the_exact_text`: the printed
  command, run through `sh` with `moxi` as a function printing its argv split on NUL,
  hands over the exact text with `'`, `"`, a line break, `$HOME`, a backquote and a
  backslash in it. Starts a process.
- `test_the_windows_command_quotes_the_text_as_powershell_reads_it_verbatim`: the
  `win32` form read by a PowerShell single-quote reader in the test gives the same
  words (no PowerShell here to run it).
- `test_the_verdict_names_a_switch_whose_how_a_row_changed[by-its-id|by-the-key-of-an-open-switch]`:
  through `moxi rounds verdict` on a commissioned build in a real git repo: the output
  block, the verdict recorded, the newest `how` on the switch.
- `test_the_verdict_says_nothing_of_a_how_said_again_in_the_same_words[the-same-text|white-space-alone]`:
  the verdict is recorded and says nothing. (A report row must carry `how`, so "no
  how" is proven at the fold level above.)

Part 2, the record:
- `test_one_report_leaves_the_earlier_text_and_the_report_under_the_switch`.
- `test_two_reports_keep_the_text_the_verb_gave_and_name_the_last_report`.
- `test_with_no_verb_the_first_text_on_record_is_the_earlier_one`.
- `test_a_report_that_gives_the_earlier_words_back_leaves_no_line`.
- `test_a_restatement_with_the_verb_ends_the_line_and_is_the_earlier_text_after`.
- `test_a_change_of_stage_or_needs_alone_keeps_the_line`.
- `test_a_closed_switch_shows_no_line`.
- `test_show_json_carries_the_same_facts`: through `showing.as_json`.
- `test_a_log_whose_how_no_report_changed_reads_as_before`: the fields are the start
  commit's plus `how_replaced` (None) and the lines are exactly the switch's own.
- `test_a_log_whose_how_a_report_changed_reads_as_before_but_for_the_line`.
- `test_show_through_the_write_path_names_the_report_until_the_verb_restates_it`:
  `moxi rounds verdict`, `show`, `moxi rounds switch N1 --how`, `show` again.

### Red at the start commit, green here

The file run against the start commit's source in a scratch worktree outside the repo:
23 failed, 2 passed. The 2 that pass there are the two "says nothing" CLI cases, which
the start commit's code also satisfies. The failing line of each:

| test | failing line at the start commit |
|---|---|
| row by its id | `:86` AttributeError: no attribute `hows_changed` |
| row by the key | `:96` AttributeError: no attribute `hows_changed` |
| same words or no how (4 cases) | `:111` AttributeError: no attribute `hows_changed` |
| new switch a row records | `:119` AttributeError: no attribute `hows_changed` |
| only for the verdict that made it | `:127` AttributeError: no attribute `hows_changed` |
| POSIX shell | `:138` AttributeError: no attribute `how_line` |
| Windows form | `:178` AttributeError: no attribute `how_line` |
| one report | `:193` KeyError: `how_replaced` |
| two reports | `:205` KeyError: `how_replaced` |
| no verb | `:215` KeyError: `how_replaced` |
| earlier words back | `:225` KeyError: `how_replaced` |
| restatement ends the line | `:233` KeyError: `how_replaced` |
| stage or needs alone | `:245` KeyError: `how_replaced` |
| closed switch | `:253` KeyError: `how_replaced` |
| `--json` | `:265` KeyError: `how_replaced` |
| no report changed it | `:280` AssertionError: the field set lacks `how_replaced` |
| changed, but for the line | `:293` AssertionError: the lines lack `how before: ...` |
| verdict names it (2 cases) | `:379` AssertionError: the output lacks `switch N1: this report changed its how ...` |
| write path | `:412` AssertionError: `    how before: ...   replaced by: report.md` not in the `show` output |

## Suites run (umask 022, as an ordinary user, UV_PYTHON=3.12)

- `tests/test_switch_how.py`: 25 passed, 3.5 s.
- Switch and verdict files (`test_switch_how`, `test_switches`, `test_switch_shown`,
  `test_switch_report`, `test_switch_cli`, `test_switch_surfaces`, `test_verdict`,
  `test_show`, `test_keep_sorted`): 288 passed, 20.7 s.
- The whole suite of packages/rounds, once, `-n 4`: 11313 passed, 68 failed, 5
  skipped, 1255 s (20 min 55 s). Every failure is in `tests/test_rule.py`, the same 68
  as at the start commit (see the top).
- Five runs under `-n 2` of the test that starts a process (with the Windows form
  beside it): 2 passed each time, 1.25 s, 1.57 s, 2.28 s, 1.30 s, 1.54 s.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads pass), 718 s.
- `uv run --locked moxi-dev check --only lint`: exit 1, from deptry's known `_wmi`
  finding in `packages/moxi-dev/tests/test_kit.py:960` alone; rounds' lint passes.

## The scan

`moxi publishing scan --ci --rev HEAD --from 2bd5ace0227373e32633bdb0eef88db33030fa82 .`
over the build commit: exit 0, no output but uv's own lines. My own read of
`git diff 2bd5ace02..HEAD` found no home path, machine name, user name, token or key
(the `$HOME` in a test string is a literal the test quotes). The scan is run again
over both commits before the push.

## Decisions the text left open

- minor, forecloses nothing: where several reports changed a `how`, the report named
  is the last one that changed it (whose text stands now), not the first that replaced
  the earlier text.
- minor, forecloses nothing: the line sits under the switch's facts, as
  `how before: TEXT   replaced by: REPORT`. The round's note and page
  (`rendering.py`, which calls `showing.switch_facts`) do not carry it, since that
  module was outside the named files.
- minor, forecloses nothing: `how_replaced` is in every switch's `--json` row, `None`
  where there is nothing to say, as the other per-switch keys `show` adds are. Page
  data (`Switch.data()`) is unchanged.
- minor, forecloses nothing: a later report that gives the earlier words back (white
  space aside) ends the line, as a restatement with the verb does.
- minor, forecloses nothing: a change by id is named in the verdict's output whatever
  the switch's state, the closed included; `show` gives the line for an open one only.

## Owed

Every test file added or changed, on Windows and macOS: `packages/rounds/tests/test_switch_how.py`
(the POSIX shell test is skipped where there is no `sh`; the PowerShell form is checked
only by the test's own reader).
