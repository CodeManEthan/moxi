# Cloud report: turns stops writing the Codex terminal-shell line

effort: high

Start commit: `521877ea56c48fec7ef0985555e4f3dfd814d24e`, checked out as branch
`claude/cloud-acp-b32-codex-config-line`. Build commit: `cac65b22d0e6dc04effcf6d6758bc8f65aa60ec8`.

## What the start commit already had

The plain-shell check, the hosts that set nothing of `features.unified_exec_tty`, and the
removal code for a recorded line (`_take_switch`, `take_switches`, the record file) were
already there. Writing the line (`follow_guard`), asking Codex (`codex_tty`) and the install
listener were still there. This build removes those parts and changes when the removal runs.

## What was built, file by file (all in packages/turns)

- `src/moxi_turns/codex_user.py`: `removal_guard`, `ask_switch`, `follow_guard`,
  `_write_switch`, `_unjudged`, `UNJUDGED`, `_config_file` and `_codex_here` are gone. New
  constants `SWITCH_TABLE`, `SWITCH_FEATURE` and `SWITCH_LINE` replace `codex_tty`'s.
  `take_switches` now returns `(took, left)`. It goes through every file on record, so a
  file that fails doesn't stop the others. A gone file's record is dropped. A file that
  doesn't parse keeps its record and gets a `left` line. Each removal line names the file
  and the line, and says to put it back if the user wrote it. `switch_row` asks Codex
  nothing and doesn't check whether Codex is installed. It warns when a recorded file still
  holds the line or can't be read, names the file, and gives the fix `moxi install turns`.
  Otherwise it returns None. The module docstring was updated to match.
- `src/moxi_turns/harness_setup.py`: `on_install`, `on_uninstall` and `_said` are gone.
  `_codex_step` runs `take_switches` after the hook step, whatever the guards and whether
  or not Codex is installed. It prints each removal. It fails, naming each file left, only
  where Codex is installed. `teardown` removes the hook, then every recorded line, and fails
  when a file is left. The docstring was updated.
- `pyproject.toml`: the `moxi.installs` entry for turns and its comment are gone.
- `src/moxi_turns/module.py`: the `guards.removal` install question now says "while it is
  on, a Codex Moxi started can't open a plain shell, and programs that need a terminal still
  open in one". This was checked against the README and `guards/plain_shell.py`.
- `src/moxi_turns/codex_tty.py`: deleted.
- `src/moxi_turns/acp/profiles.py`: `Profile.prompt_guard` is gone. No profile set it.
- `src/moxi_turns/acp/host.py`: the per-prompt `prompt_guard` recheck in `_send_blocks` is
  gone. So is `_process_launch`, which only that recheck read: 10 lines in all.
- `README.md`: the bullets on runs you start by hand now describe a line on turns' record.
  They say how install removes it, what stays, the indistinguishable `false` case, a file
  that doesn't parse, uninstall, and the doctor row. A new bullet says how to take the line
  out by hand after `--skip-teardown`.
- `CHANGELOG.md`: one new bullet at the top of Unreleased.
- `tests/test_codex_user.py`: the tests of writing the line, asking Codex, following the
  guard and the install listener are gone. The removal tests stay, rewritten to start from a
  line and record written by hand. New tests are listed below.
- `tests/test_codex_tty.py`: deleted.
- `tests/fake_codex.py`: the `features list` stand-in and `FAKE_CODEX_TTY` are gone.

Files outside the design's list of 12, each changed because it read something removed:

- `tests/test_acp_codex.py`: it read `codex_tty` and `PROFILE.prompt_guard`. The
  "never asked" patches now patch `moxi.proc.run` and `subprocess.run`. One test lost
  "and nothing is rechecked before a prompt" from its name.
- `tests/test_codex_host_entry.py`: it read `codex_tty` and `FAKE_CODEX_TTY`. The
  "never asked" patches now patch `moxi.proc.run`. The `FAKE_CODEX_TTY` parametrization and
  env entry are dropped.
- `src/moxi_turns/codex.py`: one docstring sentence of `rows()` now says what
  `switch_row` reports.
- `src/moxi_turns/settings.toml`: `guards.removal`'s `doc` and `line` said Codex agents
  can't use a terminal. They now say the same as the install question. This is the
  setting's own description of the guard, so it went along with the question (see
  decisions).

Readers of `codex_tty` before deletion: `codex_user.py` (stopped importing it),
`tests/test_acp_codex.py`, `tests/test_codex_host_entry.py` and `tests/test_codex_tty.py`
(deleted). After the change, a grep over every package finds no `codex_tty`,
`follow_guard`, `ask_switch`, `prompt_guard` or `FAKE_CODEX_TTY` outside the CHANGELOG.
The launcher has an unrelated `follow_guard` lock attribute.

## Tests added (tests/test_codex_user.py)

Every test that uses the `codex_home` fixture runs twice: once with `CODEX_HOME` set to a
throwaway folder, and once with `CODEX_HOME` unset, so the home folder's `.codex` is used.

- `test_an_install_takes_turns_line_out_whatever_the_guard_and_then_changes_nothing`:
  runs with the removal guard on, with no config, and with the guard off. Install takes out
  the hand-written line and its record and says so, naming the file. The file mode stays
  (0640). The hook in `hooks.json` is placed and trusted, both by the files and by the
  stub's Codex rule. A second install says nothing, leaves every file in the Codex folder
  byte-for-byte the same, and the hook stays trusted.
- `test_turns_own_empty_table_goes_and_one_with_another_key_stays`: turns' own empty
  `[features]` table goes. A table where the user added a key keeps that key. A table the
  user made stays, even when empty.
- `test_a_value_of_the_users_stays_through_install_doctor_and_uninstall`: three cases: a
  `false` with no record, a `true` with no record, and a `true` on record. The line and the
  user's lines stay through install, doctor and teardown. The install still writes the
  hook's trust entry into that `config.toml`, and the doctor has no row.
- `test_a_false_the_user_wrote_after_taking_turns_line_out_is_taken_and_named`: the one
  case the code can't tell apart. The line is taken out, and the install's words name the
  file and the line and say to put it back.
- `test_a_recorded_file_that_does_not_parse_is_left_and_fails_an_install_where_codex_is`:
  runs for this config and for another recorded config, with Codex installed and with Codex
  gone. The file is unchanged and the record kept. The install exits 1 naming the file where
  Codex is installed, and exits 0 where it isn't. The doctor warns naming the file.
- `test_two_files_on_record_one_gone_the_other_is_cleaned_and_the_record_ends_empty`.
- `test_an_uninstall_straight_from_a_line_on_record_takes_out_the_hook_and_the_line`:
  starts from the old state, with the hook and two recorded lines. Codex is installed in one
  run and gone in the other. Teardown removes the hook and both lines and empties the
  record.
- `test_an_uninstall_that_skips_the_teardown_leaves_the_line_for_the_next_install`:
  turns has no `moxi.installs` listener, so `--skip-teardown` runs nothing of turns'. The
  line and record stay, the README names `--skip-teardown` and the record file, and a later
  install takes the line out.
- `test_the_doctor_warns_while_a_recorded_line_is_in_its_file_and_asks_codex_nothing`:
  `find_program`, `installed`, `moxi.proc.run`, `subprocess.run` and `subprocess.Popen` all
  fail the test if called. The row is None with no record. It warns naming the file and
  `moxi install turns` while the line is there, whatever the guard. It is None again once
  the line is gone, and the record is dropped then.
- `test_the_doctor_names_the_row_among_the_codex_rows`: the row is listed in
  `codex.rows()` only while a recorded line is in its file.
- Kept removal tests, rewritten to start from a hand-written line and record:
  - `test_every_setting_and_comment_stays_when_the_line_goes`: 7 file shapes, removed by
    teardown or by `take_switches` twice.
  - `test_a_table_turns_made_stays_once_something_else_is_in_it`
  - `test_a_line_the_user_took_out_drops_its_record_and_nothing_is_written`
  - `test_a_config_linked_under_another_name_is_the_one_file_written`: 3 link shapes; only
    the linked file changes.
  - `test_a_true_the_user_saves_during_a_removal_stays`: the race just before the lock is
    taken.

## Suites run (as the user `builder`, umask 022, UV_PYTHON=3.12)

- Whole `packages/turns` suite, `-n 4`: **6263 passed, 17 skipped, 0 failed**, 306.8 s
  (pytest's time). Browsers started through `PLAYWRIGHT_BROWSERS_PATH`, a folder of
  symlinks to the installed build. The suite gives 4 `PytestUnhandledThreadExceptionWarning`s
  ("readline of closed file" in `moxi-acp-reader`), in `test_acp_copilot.py` and
  `test_acp_muse.py`. The same 4 tests give the same 4 warnings on the start commit (run
  twice there with `-W error`): they come from the start commit, not this change.
- `test_codex_user.py`, `test_acp_codex.py` and `test_codex_host_entry.py` together:
  284 passed, 5 skipped. The skips are `needs_codex` (no Codex here) and the
  private-terminal and OS-gated tests.
- The new tests start processes through `harness_setup` (the stand-in `claude`). All 80
  were run five times under `-n 2`:
  - run 1: 80 passed, 5.67 s
  - run 2: 80 passed, 5.41 s
  - run 3: 80 passed, 5.24 s
  - run 4: 80 passed, 5.43 s
  - run 5: 80 passed, 5.39 s
- `uv run --locked moxi-dev check --static`: exit 0. tags, refs, names, ruff, renames,
  release, pronouns, machine, times and reads all pass.
- `uv run --locked moxi-dev check --only lint`: turns passes. The only failure is the
  known `_wmi` DEP001 in `packages/moxi-dev/tests/test_kit.py`.

## Failures and their causes

- A first static run failed with "names: parameter 'folder'" in a new test helper. It was
  renamed to `tree_dir`.
- A first lint run caught a test that imported `moxi._settle`. It now uses the group name
  `"moxi.installs"`.
- A static run made right after a `git stash pop` couldn't read the tree, because the
  deletions were no longer staged. Staging them fixed it. This was not a code fault.

## The scan

`uv run --locked moxi publishing scan --ci --rev HEAD --from
521877ea56c48fec7ef0985555e4f3dfd814d24e .` was run over both commits. Exit code **0**. It
printed nothing past uv's own build lines: no hit and no read failure. It was run again after
this section was added to the report commit, with the same result. My own read of
`git diff 521877ea5..HEAD` found no home path, machine name, user name, token or key.

## Decisions the design left open

- **minor**: `take_switches` now returns `(took, left)` instead of a list, and goes on past a
  file it can't change. This is so "two recorded files, one gone" and "a file that doesn't
  parse" can each be reported without hiding the other files. It forecloses nothing.
- **minor**: the doctor row no longer depends on Codex being installed or on the guard. It
  warns whenever a recorded line is still in its file, and also when a recorded file can't
  be read: the line may still be there, and the install would fail on it. It forecloses
  nothing.
- **minor**: when Codex is not installed and a recorded file doesn't parse, the install
  says nothing about it and keeps the record. This matches the old behavior when Codex was
  gone; the doctor row still warns about the file.
- **minor**: `settings.toml`'s `guards.removal` `doc` and `line` were corrected with the
  install question. They are outside the 12 named files, but they described the old
  terminal-off effect. Revert those two lines if another build owns them.
- **minor**: line endings follow the package's TOML helper (`moxi.files.edit_toml`), which
  reads text with universal newlines. A CRLF file comes back with LF, as it did before this
  change.
- **minor**: `ProcessLaunch.pre_tool_complete` and its comment ("Codex's terminal-shell
  switch") stay in `acp/profiles.py`. They are not the per-prompt recheck, and other builds
  touch that file.

## Deploy steps for the lead

- None for config or stores. `codex-terminal-shells.json` keeps its name and shape, and its
  store entry in `module.py` stays.
- The `moxi.installs` entry point is gone from turns' `pyproject.toml`. An editable
  environment needs a `uv sync` (or any `uv run --locked`) to drop it, which the test runs
  here did.

## Owed: the live Codex run on three systems (couldn't be done here)

Do this on Linux, macOS and Windows, with Codex 0.172.0:

1. In a throwaway home (`HOME`, or `USERPROFILE`, and `CODEX_HOME` unset), install turns
   from the start commit with the removal guard on, and run `moxi install turns`, so the
   old code writes `unified_exec_tty = false` and the record.
2. Install this branch's turns. `moxi doctor turns` shows the "Codex terminal shells" warn
   row naming `~/.codex/config.toml` and `moxi install turns`.
3. Run `moxi install turns` with the removal guard on. Only that line goes (and `[features]`
   if turns made it), and the record goes. Repeat from step 1 with the guard off. A second
   install changes nothing.
4. Turns' hook is still in `~/.codex/hooks.json`, and `moxi doctor turns` shows "Codex hook:
   trusted".
5. `codex` on that home opens `python3` in a terminal (a live terminal session).
6. In a home with the user's own `[features]\nunified_exec_tty = false`, that line and its
   table are unchanged after install, doctor and uninstall. The install still writes the
   hook's trust entry in that file.
7. From the state after step 1, run `moxi uninstall turns` directly. The line is gone.
8. Repeat once with `CODEX_HOME` pointing elsewhere.

## Before the local checks

- `moxi_turns.codex_tty` is deleted. A branch that still imports it, or
  `codex_user.follow_guard`, `ask_switch`, `removal_guard`, or the result of
  `take_switches` as a list, will conflict.
- Another open build touches `acp/host.py`, `acp/profiles.py` and the README. My changes
  there are the 10 lines and 2 lines above, and one README block under "In runs you start
  by hand".
