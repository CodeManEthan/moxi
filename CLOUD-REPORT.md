effort: high

# Report: a doctor row's problem, and its fix in words and a command

Every point of the design is built. No point clashed with the code, none was left as the
code has it, and nothing outside packages/moxi had to change.

- Start commit: 7ec2729be9eb6c5a9ff412049d4983009bf1a812 (Merge branch 'unit-words').
  The start commit had no part of this work.
- Branch: claude/cloud-dw-b1-doctor-row-words. There is one build commit and then this
  report commit.

## What was built, file by file (all in packages/moxi)

- `src/moxi/doctor/__init__.py`
  - `Row` has nine fields: the six it had, then `problem`, `fix_words` and `fix_command`.
    The three new ones are keyword-only and default to None.
  - `Row.__new__` checks the fix through `_fix_parts`. It refuses `fix` with
    `fix_command` (`ValueError`), a string as the command (`TypeError`, "give a list of
    words") and an empty list (`ValueError`). It quotes the command once with
    `moxi.terminal.pasted_line`, imported inside the call and only when a command is
    given. When `fix` isn't given it writes it as `<words>. Run: <line>`, or as the one
    part it has.
  - `Row._held` is the one constructor that quotes nothing. It keeps the checks on the
    state and `needs`, refuses a held `fix_command` that isn't a string (`TypeError` that
    names `Row(...)`), drops `problem` on an `ok` or `off` row, and turns line breaks in
    `problem` and `fix_words` into spaces.
  - `_make` takes nine values ("Expected 9 arguments, got N") and goes through `_held`.
  - `_replace` follows the rules of point 3 and also goes through `_held`.
    `__replace__` is `_replace`.
  - `__getnewargs_ex__` is replaced by `__reduce__`, which returns `(Row._make,
    (tuple(row),))`. That makes copy, deepcopy and pickle at every protocol go through
    `_held`.
  - `record()` takes `problem`, `fix_words` and `fix_command`, with the same rules and
    refusals as `Row`. The file's entry always holds `text`, the whole `fix` and `at`.
    It holds `problem`, `fix_words` and `fix_command` (the list of words) only when they
    were given, so an entry without them is the same as today.
  - New helpers: `_fix_parts`, `_whole_fix` and `_one_line`.
  - Docs: the module docstring, the `Row` docstring (what a writer of a row is told, as
    in point 7) and the `record` docstring.
- `src/moxi/doctor/_run.py`
  - `_health_row` now ends `return value._replace(module=module, name=label)`.
  - `_check_records` builds each record's fix through a new `_record_fix`, which follows
    the table in point 5. A ready-made fix keeps the clear command in `_command_word`'s
    quoting; the other three cases use `pasted_line`. `_stored_text` is a new helper that
    reads a stored value of the wrong kind (or an empty string) as not given.
  - `as_json` leaves out `needs`, `problem`, `fix_words` and `fix_command` when they are
    None, and always keeps `fix`.
  - `line` prints `state  module  name  problem  detail  fix: ...`. The problem is left
    out when it is missing or equal to the detail.
- `README.md`: only the `moxi doctor [<module>...]` bullet changed.
- `CHANGELOG.md`: one new bullet directly under `## Unreleased`.
- `tests/test_doctor.py` and `tests/test_doctor_run.py`: see below.

No source file was needed beyond those the design foresaw. `_refusal_fix`, every
existing check's words, the units and the other build's files are untouched, and no
number was raised.

## Tests added (each tried red without its rule: removing `__reduce__`, reverting `_health_row`, or printing the problem twice turned 7 of them red)

tests/test_doctor.py:

| test | what it proves |
|---|---|
| `test_the_three_fields_default_to_none_after_the_six_of_today` | The field order, the None defaults, and that `problem` can't be given by position. |
| `test_a_fix_in_words_and_a_command_writes_the_whole_fix` | Words and a command give `<words>. Run: <line>`. |
| `test_a_fix_in_words_alone_is_the_words` | Words alone become the whole fix. |
| `test_a_fix_that_is_a_command_alone_is_the_line` | A command alone becomes the whole fix. |
| `test_a_row_with_no_fix_has_none` | With neither part, `fix` is None. |
| `test_the_command_is_quoted_for_this_systems_shell` | The line equals `pasted_line`'s, and the test spells out both the POSIX and the PowerShell form. |
| `test_a_ready_made_fix_and_a_command_are_refused` | `fix` with `fix_command` is a `ValueError`. |
| `test_a_ready_made_fix_takes_words_above_it_and_stays_as_given` | `fix` with `fix_words` is taken, and `fix` stays as given. |
| `test_a_problem_stands_beside_a_ready_made_fix` | A problem can sit beside a ready-made fix. |
| `test_a_string_command_is_a_type_error_and_an_empty_one_a_value_error[row/record]` | Both refusals, in `Row(...)` and in `record()`. A refused record writes nothing. |
| `test_record_refuses_a_ready_made_fix_with_a_command` | `record()` refuses `fix` with `fix_command`. |
| `test_a_problem_is_kept_on_warn_and_fail_and_dropped_on_ok_and_off[4 states]` | Kept or dropped as the state says, in `Row`, `_replace(state=...)` and `_make`. |
| `test_a_rebuilt_row_drops_its_problem_when_it_turns_ok` | `_replace(state="ok")` drops the problem. |
| `test_a_line_break_in_the_problem_and_the_words_becomes_a_space` | Line breaks become spaces in `Row`, `_replace` and `_make`. |
| `test_nothing_is_quoted_twice[None/words]` | A command with a space, a quote and a `$` keeps the same `fix_command` and `fix` through every way of rebuilding (listed below the table). |
| `test_a_ready_made_fix_and_its_words_rebuild_whole` | The same ways of rebuilding keep a ready-made fix with words above it. |
| `test_each_way_of_rebuilding_keeps_the_refusals` | A bad state or misplaced `needs` is refused, and an `ok` row's problem dropped, through copy, deepcopy, pickle, `_replace` and `_make`. |
| `test_replace_keeps_a_field_that_is_not_named` | `_replace` keeps every field it isn't given. |
| `test_replace_of_the_fix_drops_both_parts` | `_replace(fix=...)` drops both parts. |
| `test_replace_of_the_fix_keeps_words_named_beside_it` | Words named in the same call are kept. |
| `test_replace_refuses_a_ready_made_fix_with_a_command` | `_replace` refuses `fix` with `fix_command`. |
| `test_replace_of_a_part_writes_the_fix_again` | Changing a part writes `fix` again from the parts. |
| `test_replace_of_the_words_leaves_a_ready_made_fix` | New words leave a ready-made `fix` as it is. |
| `test_replace_of_the_command_takes_a_ready_made_fix_s_place` | A new command replaces a ready-made `fix`. |
| `test_replace_takes_a_held_line_and_no_list` | A list is a `TypeError` naming `Row(...)`, in `_replace` and in `_make`. |
| `test_a_record_without_the_new_keys_is_written_as_before` | Without the new keys, the entry is exactly today's. |
| `test_a_record_holds_the_problem_the_words_the_command_and_the_whole_fix` | The entry for words and a command, words only, a command only, and a ready-made fix with words and a problem. |
| `test_a_row_or_record_without_a_command_loads_nothing_more` | Runs in a subprocess: a `Row` without a command, and a `record()` with problem or words but no command, load no module beyond the plain ones and not `moxi.terminal`. |

The ways of rebuilding in `test_nothing_is_quoted_twice` are `_replace(detail=...)`,
copy, deepcopy, `__replace__`, `copy.replace` (where the Python has it), pickle at each
protocol from 2 up, `_make` from its values, and `_make` from its own JSON, as a list
and as an object.

tests/test_doctor_run.py:

| test | what it proves |
|---|---|
| `test_health_keeps_the_problem_and_the_fix_in_parts_under_its_own_name` | A `HEALTH` row keeps all three fields under the doctor's module and name. It uses a new `parted` target in `HEALTHS`. |
| `test_a_records_command_is_its_rows_command_and_its_words_name_the_clear` | Table line 1, with words, and the record's problem reaches the row. |
| `test_a_records_command_without_words_says_to_clear_it_afterwards` | Table line 1 without words. A record with no problem gives a row with none. |
| `test_a_records_words_alone_end_by_naming_the_clear_and_give_no_command` | Table line 2, for the case of a stale lock. |
| `test_a_records_ready_made_fix_reads_as_today_with_its_words_above` | Table line 3. The clear command keeps `_command_word`'s quoting, for a key with a space. |
| `test_a_record_with_no_fix_has_the_clear_command_as_its_command` | Table line 4. |
| `test_a_stored_value_of_the_wrong_kind_is_read_as_not_given` | Wrong-kind values (a string command, a number as the problem, a list as the words, a list holding a non-string, an empty list and empty words) are read as not given, `fix` stands, and `moxi doctor` finishes. |
| `test_json_writes_the_problem_and_the_fix_s_parts_only_on_a_row_that_carries_them` | The JSON with and without the fields. |
| `test_the_text_line_shows_the_problem_before_the_detail` | The text line with and without a problem, and a problem equal to the detail printed once. |

### Existing tests whose claim changed

- `test_doctor.py::test_a_row_made_from_a_sequence_keeps_the_refusals` now uses nine
  values and pins "Expected 9 arguments, got 6" and "... got 5". It also adds the
  state's refusal through `_make`.
- `test_doctor_run.py::test_json_writes_needs_only_on_a_row_that_carries_it` compared
  the JSON object with `marked._asdict()`, which now has the three new keys as None.
  It now compares with that dict minus those keys, which is the same claim.

No test was removed, loosened or skipped. `test_a_newer_record_replaces_the_older`, which
pins the file's entry, passes unchanged.

## Suites run (Python 3.12, as user `builder`, umask 022)

| suite | result | wall time |
|---|---|---|
| packages/moxi, tests/test_doctor.py, tests/test_doctor_run.py and tests/test_terminal_pasted.py | 273 passed | 9 s |
| packages/moxi, whole suite, part A (test_a* to test_f*) | 1441 passed, 13 skipped | 20 s |
| packages/moxi, whole suite, part B (test_g* to test_s*) | 2605 passed, 114 skipped | 65 s |
| packages/moxi, whole suite, part C (test_t* to test_z*) | 3335 passed, 74 skipped | 30 s |
| usage tests/test_doctor.py | 48 passed | 9 s |
| sessions tests/test_doctor.py | 29 passed | 8 s |
| repo tests/test_records.py | 13 passed | 20 s |
| services tests/test_alerts.py | 53 passed | 4 s |
| ui tests/test_checks.py | 30 passed | 18 s |
| ui tests/test_page.py | 5 passed | 13 s |

There were no failures. The skips in moxi are the suite's own platform and system skips.

Five runs under `-n 2` of the two added tests that wait on a process or a worker thread
(`test_a_row_or_record_without_a_command_loads_nothing_more` and
`test_health_keeps_the_problem_and_the_fix_in_parts_under_its_own_name`): 2 passed in
each run, 0.73 to 0.76 s.

Static checks, from the repo root:

- `uv run --locked moxi-dev check --static`: exit 0. Every step passed.
- `uv run --locked moxi-dev check --only lint`: exit 1. The only finding is the known
  deptry `_wmi` finding in packages/moxi-dev/tests/test_kit.py, which belongs to this
  sandbox and not to this work. Ruff, import-linter and deptry are clean for moxi.

## Scan

`moxi publishing scan --ci --rev HEAD --from 7ec2729be9eb6c5a9ff412049d4983009bf1a812 .`:
the exit code and output are given in the final message of the session. It is run after
this report is committed. My own read of the diff found no home path, machine name, user
name, token or key.

## Decisions

1. **`fix` beside `fix_words` stays the ready-made text** (minor, forecloses nothing).
   I built it so that `Row(fix="/x/shell.log", fix_words="Read the shell's log")` keeps
   `fix` as the path, and the words are only in `fix_words`.
   - For a person: the text output and `--json`'s `fix` show the path without the words.
     A page that draws `fix_words` shows them above it.
   - A reader tells this from a fix in parts by `fix != fix_words`. `_replace` uses the
     same test to keep a ready-made `fix` when only the words change.
2. **`_replace` takes a held line and no list** (minor). I built `_replace(fix_command=...)`
   to take the line as the row holds it. A list is a `TypeError` that says to give the
   words to `Row(...)`.
   - For a person: nothing visible.
   - A caller that wants a new command from words builds a new `Row`.
3. **No `$`, `~` or placeholder is refused at run time** (minor). The core refuses only
   what points 1 and 2 name: a string, an empty list, and `fix` with a command.
   - For a person: a real path that holds `$` or `~` still shows its finding, quoted so
     that nothing acts.
4. **A stored value of the wrong kind is read as not given** (minor). I built it so that
   a record's `fix_command` that isn't a non-empty list of strings, or a `problem` or
   `fix_words` that isn't a non-empty string, counts as absent. `fix` then stands as
   before, and the doctor never fails on a record's content.
   - For a person: a record edited by hand still shows its row, with the stored `fix`.
   - An empty string counts as not given, as an empty `fix` already did.
5. **A record whose `problem` equals its text prints both** (minor). The detail ends in
   `(at <time>)`, so it never equals the problem, and the text line prints the problem
   and then the detail.

## Choices (where the text left a point open; I took the reading that changes least)

- `_replace(fix=None, fix_words="...")` writes `fix` from the named words, as
  `Row(fix_words=...)` would. `_replace(fix=None)` alone gives no fix.
- `_replace(fix="x", fix_command=None)` is allowed. Only two values that aren't None
  are refused together.
- On a ready-made row, `_replace(fix_command=None)` keeps the ready-made `fix`. Only a
  command that isn't None takes its place.
- In `Row(...)`, words of the command that aren't strings go through `str()`, as
  `pasted_line` does with them. In `record()` the stored list is of strings, so the
  doctor reads it back.
- Line breaks that become spaces: `\r\n` gives one space. Each of `\n \r \v \f \x1c
  \x1d \x1e \x85 \u2028 \u2029` gives one space. This uses no import, which keeps
  `moxi.doctor` light.
- A record with a valid command builds its fix from its parts and ignores its stored
  `fix`. `record()` writes the stored `fix` from those same parts.

## Deploy steps

There are none: no config, setting or store migration. Records already on disk have
none of the new keys, and they read and print exactly as before.

## Owed, not run here (open, for the lead)

- One live paste of a quoted `fix_command` in PowerShell on Windows.
- One live paste of a quoted `fix_command` in a macOS shell.
- The changed test files, tests/test_doctor.py and tests/test_doctor_run.py, run on
  Windows and macOS. They compare with `pasted_line` for the same words, or give both
  systems' forms, so they are written to pass there.

## For the lead before the local checks

- The repo page's `runnable` takes the text after the last `: moxi `. A stored fix in
  parts reads `<words>. Run: moxi ...`. The doctor's row for a record with a command
  reads `<words>, then clear this record: moxi doctor --clear .... Run: <the record's
  command>`. In both, the last `: moxi ` starts the record's own command when that
  command starts with `moxi`.
- `copy.replace` doesn't exist in Python 3.12, so the test calls `row.__replace__()`
  and uses `copy.replace` only where the Python has it.
