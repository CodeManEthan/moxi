# Cloud report: Codex keeps its live terminal; plain-shell check

Start commit: `62b10f606dbd285d9f174c1478c2c3926502b0dd`.
Branch: `claude/cloud-acp-b31-codex-live-terminal`. Package touched: `packages/turns` only.

## What was built, file by file

- `src/moxi_turns/guards/shell.py`: new `opens_plain_shell(text, *, dialect, depth=3)` and
  `call_dialects(call, system)`. `opens_plain_shell` walks every command of the text and
  refuses one that opens a plain shell without input of its own: sh-family names (ash, bash,
  csh, dash, fish, ksh, mksh, sh, tcsh, zsh), pwsh/powershell, cmd, `$SHELL`/`${SHELL}`
  (not single-quoted in sh), `.exe` forms and paths; `su`, `sudo -s/-i`, `doas -s`, `wsl`
  with no command. A shell is plain when no flag or operand gives it something to run and
  no flag prints and ends (`--help`, `--version`, `-?`, `/?`, pwsh `-Version`/`-v`).
  `-i`, `-s`, `--login` and pwsh `-NoExit`, `-NoProfile` and the like keep it open. Valued
  flags (`--rcfile`, `--init-file`, pwsh `-ExecutionPolicy` …, powershell `-Version`) skip
  their value; a value after an unlisted flag reads as a script operand. Command
  substitutions, process substitutions and script arguments of `bash -c`, `pwsh -Command`,
  `cmd /c` are read at the same or lower depth (three levels). A command fed by a pipe or a
  `<`-family input redirect on fd 0 is not plain. The reader and `shell_scripts` are
  unchanged.
- `src/moxi_turns/guards/kill.py`: the dialect choice moved to the shared `call_dialects`.
- `src/moxi_turns/guards/plain_shell.py` (new): `GUARD_ID = "turns.plain-shell"`, the exact
  refusal, the match words, `stamped(env)` (the launcher's request variable set and not
  blank), `decide`, and `judge` for the runner.
- `src/moxi_turns/guards/run.py`: on Codex, in a stamped session, `reload` appends the
  plain-shell entry after the stand-ins unless every guard was read and none on covers
  shell commands. "Not read" is: config not ok, the loader raised, a match that does not
  compile, or a load problem of kind load, missing, switch or sessions, or shape on a
  guard that is on. The entry has who any, Codex `Bash`, judge, on_error allow, a 2000 ms
  deadline held under max_wait, its own Found (module turns), and `by` "launcher" so
  `_off_fix` names no fix.
- `src/moxi_turns/acp/codex.py`: no longer sets or asks about `features.unified_exec_tty`;
  `codex_tty` use, `prompt_guard`, `_terminal_answer`, `_terminal_reason` removed. A guarded
  launch says `GUARD_WARNING` via `ProcessConfig.guard_warning`; `pre_tool_complete` is left
  to the profile's True, so the host offers `guards` and `--needs-guards` starts. The doctor
  row "ACP codex terminal shells" is always ok with `TERMINAL`. The profile gets
  `guard_note=UNSEEN`.
- `src/moxi_turns/doctor.py`: `_acp_hook_guard_row` appends a profile's `guard_note`.
- `src/moxi_turns/codex.py`: turns' Codex host no longer puts the off flags on the
  app-server, refuses a launch that turns the feature on, asks Codex, or says an unjudged
  line (`TTY_REFUSED`, `TTY_UNJUDGED`, `unjudged`, `_say_unjudged` removed).
- `src/moxi_turns/codex_host.py`, `src/moxi_turns/guards_ping.py`: docstrings follow.
- `README.md`: ACP paragraph, a "plain-shell check" entry, and the terminal section
  rewritten (what no guard sees; under the hosts; in runs started by hand; where it does
  not hold).
- `CHANGELOG.md`: new first bullet under Unreleased; the ACP bullet now reads "A guarded
  launch keeps Codex's live terminal and offers guards at the pre-tool point."
- `tests/conftest.py`: autouse `no_launcher_stamp` removes `MOXI_LAUNCHER_REQUEST` for every
  test; `terminal_shells_off` dropped.

Files changed are all within the brief's list; no file outside it was touched. Files the
brief kept out (codex_user.py, harness_setup.py, codex_tty.py, module.py, pyproject.toml,
tests/test_codex_user.py, tests/test_codex_tty.py, tests/fake_codex.py) are unchanged;
`Profile.prompt_guard` and its call in acp/host.py stay.

## Tests added and what each proves

`tests/test_plain_shell.py` (new, 286 items):
- each name in each form (bare, path, `.exe`, quoted) is a plain shell; `$SHELL`/`${SHELL}`
  is; names that only contain a shell's name are not.
- the tools that open the user's shell (`su`, `sudo -s/-i`, `doas -s`, `wsl`) in sh and
  PowerShell text.
- something to run or a print-and-end flag takes a shell out; every other flag and a listed
  flag's value leave it plain; a value after an unlisted flag reads as a script; what stays
  open (`-i`, `-s`, `--login`, `-NoExit`).
- a shell behind assignments and wrappers (sh), behind `$x =`, `&`, `.` (PowerShell); an
  unknown wrapper option ends the read.
- a shell anywhere in the text: after `;`, `&&`, `||`, in a subshell, in `$( )`, backticks,
  `<( )`, in a redirect's target; same in PowerShell.
- script arguments read three levels deep and no further, sh and PowerShell.
- input of its own (pipe, `<`, `<<`, `<<<`) takes it out; output redirects, `2<`, `3<`,
  `<( )` as operand do not.
- print-and-end flags of the tools; sudo/doas options and `NAME=value`; `-File -` and
  `-Version`; cmd `/c` `/k` written against text and doubled, first decides; `bash -s ARG`,
  `bash -`, `bash --` plain and bare `-c` not; single-quoted `'$SHELL'` in sh literal, read
  in PowerShell; PowerShell front words; scripts read from argument source only; `wsl bash`,
  `su -c bash`, `fish -c bash`, `ssh host bash`, `docker exec -it x bash` pass.
- ordinary commands (both dialects) pass.
- the match lets every refused text through to the judge, sends commands that name no
  shell nowhere, and is held to the loader's rules.
- the exact words, with no full stop.
- Codex text is read as PowerShell on Windows and sh elsewhere; the shared dialect choice
  for other harnesses; a call with no command text is not judged; the stamp counts only
  when not blank.
- the guards-only ping for Codex with and without the stamp: kill guard on, all off,
  broken config.

`tests/test_guard_run.py` (added section):
- with the stamp and a shell guard the check ends the table (turns guard, another module's
  guard, a pattern guard); its deadline is held under max_wait.
- with every guard read and none on shell commands there is no check.
- each of nine ways guards are not all read gives the check, and every other entry, the
  facts, the stand-ins and the record stay as without the stamp.
- no check without the stamp or with a blank one; the removal guard still refuses without
  the stamp; no other harness (claude, opencode, pi, copilot acp) gets it.
- a broken check (raises, hangs, does not import; watched or not) lets the call run with
  one line and names no fix.

`tests/test_codex_tool_hooks.py`: a stamped host refuses a plain shell through its hook
(removal guard; another module's guard) and its refuse table lacks the entry; without the
stamp `bash` runs and `rm` is still refused.

`tests/test_acp_codex.py`: merged config carries only the person's own terminal setting
(parametrized, the setting goes through); guarded launch says the line, unguarded says
none; no Codex is asked and nothing is rechecked before a prompt; a guarded launch through
a fake ACP agent offers guards, starts with `--needs-guards`, says its line, ends the table
with the check, refuses `bash`, runs `bash -c 'echo one'`, refuses `rm`; unguarded says no
line and has no check; a permission request for `bash` is closed by the check
(`reject_once`), `ls` is not; the doctor asks no Codex and its rows; the guard row carries
`UNSEEN`.

`tests/test_codex_host_entry.py`: the host neither sets the terminal key nor asks Codex;
a launch setting the key is not refused with the guard on; flags and options file setting
it start; no line with or without a window, before or after it; the log has none.

## Table rows and their tests

| Row | Test |
|---|---|
| sh-family names, paths, `.exe` | `test_each_name_in_each_form_is_a_plain_shell` |
| `$SHELL` | `test_the_users_shell_by_its_variable_is_a_plain_shell`, `test_the_variable_single_quoted_in_sh_is_literal_text_and_powershell_reads_it` |
| su / sudo / doas / wsl | `test_the_tools_that_open_the_users_shell`, `test_sudo_and_doas_skip_options_and_assignments_then_read_a_command`, `test_what_no_row_reads_passes` |
| something to run, print-and-end flags | `test_something_to_run_or_a_flag_that_prints_and_ends_takes_it_out`, `test_the_flags_that_print_and_end_take_the_tools_out` |
| other flags, valued flags | `test_every_other_flag_and_a_listed_flags_value_leave_it_plain`, `test_a_value_after_a_flag_nobody_listed_reads_as_a_script`, `test_what_stays_open` |
| pwsh / powershell | `test_file_dash_reads_input_and_version_differs_by_powershell`, `test_a_shell_behind_what_powershell_skips`, `test_in_front_in_powershell_is_what_the_reader_skips` |
| cmd | `test_cmds_switches_count_written_against_text_or_doubled_and_the_first_decides` |
| no script operand | `test_no_script_operand_is_plain_and_a_bare_dash_c_is_not` |
| in front: assignments, wrappers | `test_a_shell_behind_assignments_and_wrappers_sh`, `test_a_wrapper_option_the_reader_doesnt_name_ends_the_read` |
| anywhere in the text, substitutions | `test_a_shell_anywhere_in_sh_text`, `test_a_shell_anywhere_in_powershell_text` |
| script arguments, depth | `test_script_arguments_are_read_three_levels_deep_and_no_further`, `test_script_arguments_in_powershell_text`, `test_scripts_are_read_from_their_argument_only` |
| input of its own | `test_input_of_its_own_takes_it_out_sh`, `test_input_of_its_own_takes_it_out_powershell`, `test_a_shell_without_input_of_its_own_is_refused` |
| entry present / absent | test_guard_run.py plain-shell section |
| ACP Codex | test_acp_codex.py guarded-launch and permission tests |
| turns' Codex host | test_codex_tool_hooks.py stamped-host tests, test_codex_host_entry.py |
| guards-only ping | `test_the_guards_only_ping_for_codex_with_and_without_the_stamp` |

## Suites run (Linux, Python 3.12, as an unprivileged user)

- Whole turns suite: 5791 passed, 17 skipped, 0 failed, 4 warnings, 216 s (wall 218 s).
  The warnings are `PytestUnhandledThreadExceptionWarning` ("readline of closed file") in
  test_acp_copilot and test_acp_muse, files this change does not touch.
- Browser tests (`-m browser -n 2`): 72 passed, 106 s. The sandbox's Playwright browser is
  revision 1243 and the locked Playwright looks for 1248; run with a browsers folder whose
  1248 names link to the 1243 builds. Without it all 72 error on the missing build.
- `tests/test_plain_shell.py` after the final rename of test names: 286 passed, 2 s.
- Five runs under `-n 2` of the timing tests touched here (test_acp_codex guarded-launch
  tests, test_codex_tool_hooks stamped-host tests, test_codex_host_entry window tests, the
  broken-check tests in test_guard_run; 42 items): 42 passed each run, 10–11 s each.
- `uv run --locked moxi-dev check --static`: exit 0 (tags, refs, names, ruff, renames,
  release, pronouns, machine, times, reads pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, only for the existing deptry
  DEP001 `_wmi` in packages/moxi-dev/tests/test_kit.py (present at the start commit); turns
  is clean.

## Failures met and their causes

- A table name in shell.py first shadowed the reader's own `_PS_VALUED`, breaking
  test_shell.py for `pwsh -ep Bypass -c ...`; the new tables are named `_PLAIN_PS_*`.
- A helper name in test_guard_run.py clashed with an existing one; renamed.
- PowerShell test text with a backtick before `a` is a bell escape; the test text was
  changed.
- moxi-dev static flagged the launcher variable constant (env-constant rule) and a string
  literal `"any"`; the constant carries a noqa with its reason, and the literal now comes
  from the guard's own `who`.

## Mutation check

One change at a time to shell.py, run.py and plain_shell.py, each run against
tests/test_plain_shell.py and tests/test_guard_run.py: 73 changes, 70 caught. Three
survive and are equivalent:
- reading `heredoc`/`here-string`/`pipe` scripts as well: those only exist on fed
  commands, which are never plain.
- treating single-quoted `$SHELL` as literal in PowerShell too: the PowerShell reader never
  marks a word single-quoted.
- dropping the "substitution word is not a command" step: a substitution word's text is
  never a shell name.

## Hand run

Throwaway root under `/tmp` (HOME, MOXI_HOME, CODEX_HOME and the four XDG folders under
it, null keyring), from `/tmp`, with the checkout's `moxi-turns-ping --guards-only
--harness codex`; turns config with the kill guard on:
- `bash` and `bash -c 'bash; true'` with the stamp: deny with the exact words.
- `bash -c 'echo one'`, `python3 -q` with the stamp: no output (run).
- `bash` without the stamp: no output.
- every turns guard off, stamp set: still refused (see first misfit below); with the
  launcher's wake guard also off: no output.
- a turns config that does not parse: refused, with turns' "config does not read" line.
Both throwaway folders were removed by full name.

## Scan

`moxi publishing scan --ci --rev HEAD --from 62b10f606` run on both commits before the push; its exit code is given in the push message (the report is part of what it reads).

## Readings (decisions)

- a. Entry left out when the stamp is absent or blank (`stamped`). Forecloses the check in
  runs a person starts by hand.
- b. Last entry, after the stand-ins; id `turns.plain-shell`; who any; Codex `Bash`; judge;
  2000 ms held under max_wait; own Found; `by` "launcher", so `_off_fix` names no fix.
- c. `match` over the listed names, built like the kill guard's, case-insensitive.
- d. ACP uses the same entry (`execute` maps to `Bash`); a permission request is judged and
  closed by policy.
- e. Print-and-end flags and input of their own take `su`/`sudo`/`doas`/`wsl` out too.
- f. sudo/doas skip their options and `NAME=value`, then read the command; wrappers in
  front of sudo are skipped.
- g. `-File -` reads input like `-Command -`; pwsh `-Version`/`-v` print and end,
  powershell `-Version` takes a value.
- h. cmd `/c` and `/k` count written against text (`/kdir`) and doubled (`//k`); the first
  decides.
- i. `bash -s ARG`, `bash -`, `bash --` are plain; a bare `-c` is not.
- j. `'$SHELL'` single-quoted in sh is literal; in PowerShell the words count as the
  command word with or without `&`.
- k. PowerShell "in front" is assignment, `&`, `.`; sudo/su/doas/wsl the same in both.
- l. Scripts come only from `shell_scripts` argument source; a fed shell's script
  argument passes.
- m. `wsl bash`, `su -c bash`, `fish -c bash`, `ssh host bash`, `docker exec -it x bash`
  pass.
- n. The line goes through `guard_warning`; `pre_tool_complete` stays the profile's True;
  `_shell_guarded` decides.
- o. The doctor asks Codex nothing; "ACP codex terminal shells" stays ok; the Codex profile
  has `guard_note`, added to the guard row by `_acp_hook_guard_row`.
- p. turns' own host says no line.
- q. conftest removes the stamp for every test; `terminal_shells_off` dropped.

## Design misfits

- The launcher's own wake guard (`launcher.wake`) names Codex `Bash` and is on by default
  wherever the launcher's cache loads. By the rule "a guard on that covers shell commands"
  it keeps the check present even with every turns guard off: a stamped session refuses
  `bash` until `launcher wake_guard.enabled` is false too. The rule was kept as written; the
  lead may want the check to skip guards whose calls are only the launcher's own.

## Things the lead must know

- Deploy steps: none beyond releasing turns; no config key, schema or migration changes.
- `codex_tty` is no longer imported by the hosts; it stays for codex_user.py and
  harness_setup.py, which this change leaves alone.
- A person's own `features.unified_exec_tty` setting goes through unchanged in both hosts.

## Owed by the lead

- Windows and macOS runs of tests/test_plain_shell.py, test_guard_run.py,
  test_codex_tool_hooks.py, test_acp_codex.py, test_codex_host_entry.py, test_guards_ping.py
  and the three test_kill_guard_*.py.
- Real Codex 0.172.0 and codex-acp 2.12.1 on Linux, macOS and Windows through the
  launcher: a plain shell refused and the next call runs; `bash -c 'bash; true'` refused;
  `bash -c 'echo one'` runs; `python3 -q` opens and answers; `--needs-guards` starts; a
  queued run and a resume the same; every guard off, `bash` opens; on Windows bare
  `powershell` and `cmd` without a terminal end.
- The same under turns' Codex host (Linux, macOS) and through hooks.json with `codex exec`
  with and without the stamp; the first of these also on Codex 0.153.0 on Linux.
