effort: high

# Your guards in cloud sessions: report

Start commit: 18ee9725bc194edee920d432e22c4bd9359316b0. Branch: claude/cloud-cg-b2-script.
Only packages/cloud changed, plus one keep row in packages/moxi-dev/renames.tsv.

## What was built, file by file

- `src/moxi_cloud/settings.toml`: the switch `session_guards.enabled` (bool, default false,
  read "use"). Its doc keeps every fact of the switch's text, its label is "Your guards in
  cloud sessions", and its settings page entry has `hurts` with `when = "on"`, `stays = true`
  and the switch's text whole as `confirm`.
- `src/moxi_cloud/settings.py`: `SESSION_GUARDS_SWITCH`; `Cloud.session_guards`, read with
  the rest.
- `src/moxi_cloud/script.py`:
  - `_installs(cloud, notes=, guards=)` gives every `moxi install` line, each module once,
    and the first part that needs a module installs it. The notes watcher's repo, secrets
    and turns go through it, with their `--from` lines.
  - `unreleased(cloud, guards=)` counts the session's and the guards' modules, not the notes
    watcher's.
  - With the switch on, `make()` calls turns' `cloud_guards`. Then the script's first
    comments say what is carried, who can read it and the self-hosted sentence. The guards
    part comes after the notes part and before `exit 0`:
    1. installs of turns and the guards' modules;
    2. one `moxi config set --by 'moxi cloud script' -- MODULE KEY VALUE` per carried
       setting (loadout_repo is set only once, and guards.run is left to the next step);
    3. `turns_dir` from `moxi config turns path`;
    4. each guard file written with `printf %s` under `"$turns_dir"`;
    5. one guards.run line (the ids, then `--add` for each file);
    6. `printf %s <expectations> | moxi turns cloud-hook enable --expect -`.

    Every step is one line and ends in `|| say ...`. `word()` quotes a value: `shlex.quote`,
    or `$'...'` when the value holds a control character.
  - Refusals, after which there is no script at all:
    - `cloud_guards` raises: the reasons, each on its own line;
    - turns is absent, doesn't load, or has no interface 11;
    - the text is over 64,000 UTF-8 bytes: the refusal gives the size and what takes the
      most room.
  - `Script` gained `carried`, `told` and `refused_for_guards`, and `guard_count()` and
    `told()` are public.
- `src/moxi_cloud/cli.py`: `moxi cloud script` prints the told lines to stderr. Stdout holds
  the script alone.
- `src/moxi_cloud/setup.py`: `guards_line()` and `_hook_state()` give the line for each of
  the three states (seal holds and decides / placed but not deciding with why / not placed).
  The line comes before the last `cloud:` line, also where cloud's config doesn't read, and
  setup never fails on it.
- `src/moxi_cloud/doctor.py`: the `session guards` row, after install_from. It is off with
  the switch off and ok with the guard count. It warns when install_from ends in a commit id
  (7 to 40 hex) and when the settings don't read. It fails with the refusal, and it never
  raises.
- `src/moxi_cloud/guards.py`: `SETTING_KEYS = {"triggers": ("environment", "loadout_repo",
  "triggers_guard.round", "triggers_guard.setup")}`.
- `src/moxi_cloud/module.py`: the comments on SETTINGS and DOCTOR.
- `README.md`: a new part, "Your guards in a cloud session", after "The trigger gate". It
  also has command rows, a settings row and the doctor row.
- `CHANGELOG.md`: two bullets first under Unreleased.
- `packages/moxi-dev/renames.tsv`: the keep row for guards.py's `__all__` line now holds the
  line's new text, which adds `"SETTING_KEYS"`.

## Tests, what each proves, and which fail at the start commit

At the start commit, the new and changed tests gave 40 failed, 100 passed, 1 error. Every
test below fails there, apart from the ones marked "passes at start".

Point 1, the switch (test_settings.py):
- `test_the_session_guards_switch_is_off_by_default_and_reads`: off by default, and the
  setting reads.
- `test_the_switch_says_what_it_turns_on`: `hurts.confirm` is the text, the doc has its
  facts, and the README holds the text whole.

Point 2, the script (test_script.py):
- `test_the_script_carries_the_guards_after_everything_else`: the order of the parts, one
  set line per setting, loadout_repo set once, guards.run, and the enable line last with the
  expectations byte for byte.
- `test_a_guard_on_only_by_its_sessions_function_is_carried_by_id`.
- `test_a_guard_file_arrives_as_its_text`: quotes, no last newline, CRLF, blanks, `$` and
  backticks.
- `test_two_guard_files_of_one_name_go_to_two_places`.
- `test_a_home_path_is_carried_as_turns_reads_it_and_one_outside_is_refused` (an error at
  the start commit).
- `test_odd_values_and_names_arrive_byte_for_byte`: a leading dash, newlines, quotes, `$`
  and backticks, run in Bash.
- `test_the_whole_script_runs_and_the_guards_decide`: the whole script runs in Bash with
  stub uv and moxi install, the seal holds, and a guard denies and allows.
- `test_each_step_fails_in_turn`: each step fails in turn, the script says that step's line
  and goes on, and the steps that aren't needed for the seal are each named with a reason.

Point 3, the refusals (test_script.py):
- `test_it_refuses_when_cloud_guards_does_with_each_reason_on_a_line`.
- `test_it_refuses_without_a_turns_that_carries_guards`: absent, not loading, no
  interface 11.
- `test_the_size_just_under_and_just_over_the_box`: 64,000 bytes is ok and 64,001 is
  refused, with é counting as 2 bytes.

Point 4, what the script tells (test_script.py):
- `test_the_cli_says_what_is_carried_on_stderr_and_prints_the_script_alone`.
- `test_a_comment_never_spans_lines_whatever_a_name_holds`.

Point 5, the installs (test_script.py):
- `test_with_the_switch_off_the_text_is_todays`: the text pinned byte for byte, 4 cases.
- `test_a_module_the_session_installs_is_not_installed_again`.
- `test_unreleased_counts_the_guards_modules_and_not_the_notes_watchers` (reading A).

Point 6, setup (test_setup.py):
- `test_the_guards_line_in_each_state`.
- `test_the_guards_line_comes_before_the_last_and_never_fails`.
- `test_the_guards_line_where_cloud_s_config_does_not_read`.

Point 7, the doctor (test_doctor.py):
- `test_the_session_guards_row_is_off_with_the_switch_off`.
- `test_the_session_guards_row_counts_the_guards_and_says_what_needs_a_paste`.
- `test_the_session_guards_row_warns_on_a_commit` (several cases).
- `test_the_session_guards_row_fails_with_the_refusal_and_never_raises`.
- `test_the_session_guards_row_with_a_real_refusal`.
- `test_the_rows_in_order`, which now includes `session guards`.

Point 8, SETTING_KEYS (test_setting_keys.py, new):
- `test_each_guard_names_the_settings_it_reads`: `check_setting_keys` over samples for each
  half of the judge, with `left_out` and its reason for every other key.
- `test_the_guards_load_with_the_floors_turns`: a floor load with turns 0.2.11's fields.

## Suites, counts and wall times

All runs were as the user `builder`, with umask 022, UV_PYTHON=3.12 and a timeout, and one
package per pytest run.

- packages/cloud, whole suite, -n 4: 551 passed in 33.9 s.
- packages/cloud tests/test_script.py, five times under -n 2 (it waits on processes): 36
  passed each time, in 36.4, 35.8, 31.4, 31.2 and 32.3 s. After the last import change it
  was run again: 36 passed in 36.9 s.
- packages/moxi-dev, whole suite, -n 4 (renames.tsv changed): 2788 passed, 17 skipped in
  107.7 s.
- `moxi-dev check --static`: exit 0 in 463.3 s (tags, refs, names, ruff, renames, release,
  pronouns, machine, times and reads pass). ruff, names and renames were run again after
  the last edit, and each exits 0.
- `moxi-dev check --only lint`: cloud passes. The one failure is moxi-dev's
  `tests/test_kit.py:936 DEP001 '_wmi'`, a Windows-only import in a file this work doesn't
  touch, which also fails before this work.

## Failures and their causes

- The first lint run broke the contract "an optional module is reached only through
  moxi.modules.load", because two new test imports of moxi_turns were static. They now use
  `importlib.import_module`, as test_guard.py does, and the contract is kept.
- Every run of the cloud suite leaves about four `moxi cloud watch --run --starter setup`
  processes behind. They come from setup tests that were there before this work (the whole
  session one, mode off, no project, the unattached loadout one), and the start commit
  leaves them too. They were killed by PID after each run. The new setup tests use a
  fixture that starts no watcher. Nothing is left running.

## Scan

The scan's exit code and output are in the final message and in the push step below. The
diff was read for home paths, machine names, user names, tokens and keys: the only path is
the made-up `/home/you` in a test.

## Decisions with weight, and whether each forecloses anything

- Readings A to E, as built:
  - A: `unreleased` counts the guards' modules, not the notes watcher's.
  - B: 64,000 UTF-8 bytes, checked only with the switch on.
  - C: the switch isn't set in the session.
  - D: with any refusal there is no script.
  - E: extras come from the extras table alone, so the notes part's installs get the
    table's extras too.
- One install per module, in the first part that needs it. That part's failure text is the
  one shown. This forecloses nothing.
- Values are quoted with `$'...'` when they hold a control character, so each step stays one
  physical line and "a failing step prints its line" holds per line. The script needs Bash,
  which it already did.
- A carried setting is written as `moxi config set --by X -- MODULE KEY VALUE`, so a value
  with a leading dash isn't taken for an option. A value that is exactly `--` can't arrive,
  because argparse drops it. That step then fails, the seal doesn't hold, and the guards
  don't decide (fails closed). This is a limit of `moxi config set`, outside this package.
- guards.run is set as the ids' JSON, then `--add` for each file path under `"$turns_dir"`,
  so the session's own path is used and no path is made outside it.
- The told lines come right after the script's head comment, as the script's first comments.
- The doctor row calls `script.make()`, so it sees exactly the refusals the script would
  give. It costs one `cloud_guards` call per doctor run.
- A commit id is 7 to 40 lowercase hex characters after the last `@` of install_from (before
  any `#`). A tag that is all hex would warn too.
- The setup line is printed also where cloud's config doesn't read.
- The doctor row comes after install_from.

## For each guard, the settings its judge's code reads

- `cloud.triggers` (`moxi_cloud.guards.judge`): the judge calls `gate.facts`, which reads
  cloud's settings through `settings.read`. Of those, the judge's decision uses
  `environment`, `loadout_repo`, `triggers_guard.round` and `triggers_guard.setup`: these
  are SETTING_KEYS.
- `settings.read` reads every key. The others (cli_wait_s, env, extras, install_from,
  modules, session_guards.enabled, tasks, triggers_check.fresh_s, triggers_check.tell) are
  `left_out`, with the reason that they are read whole and don't change the decision.
- The repos rows aren't settings, and the trigger check isn't the judge.

## How this differs from the plan's table

- One build commit instead of up to three, plus this report.
- About 16 files: 15 in packages/cloud and the renames.tsv keep row.

## Owed

- Windows and macOS runs of test_script.py, test_settings.py, test_setup.py,
  test_doctor.py and test_setting_keys.py. The Bash runs skip on Windows.

## Sizes and times

- The whole-script test's script is 7,750 bytes, with 11 `moxi config set` lines, and runs
  in 3.8 s with stub installs.
- There is no deploy step.
- Nothing was found wrong in turns' claude_cloud.py.
