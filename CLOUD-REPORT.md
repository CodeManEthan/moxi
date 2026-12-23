# Cloud report: comms' ACP wrapper takes the host's options

effort: medium

Start commit: e1dc272a1875f39a0efc382b114afce2c35bbde3. Branch: claude/cloud-ach-b3-comms-agy-host.
Nothing of this was on the start commit. No fetched branch offers comms interface 12 in
packages/comms/src/moxi_comms/module.py, so the new interface is 12.

## What was built, file by file (packages/comms)

- `src/moxi_comms/adapters/acp_wrapper.py`: `build_parser` takes `--model M`, `--effort E`,
  `--add-dir D` (repeatable) and `--off-posture`, one help line each. `_host_flags` hands
  them on with `getattr` and a default, two words each (`--off-posture` alone); no check,
  no path made absolute. Each `--agent-arg` is now one word, `--agent-arg=WORD`.
  `ACP_WRAPPER_FLAGS` (the nine, one per line, sorted) and `SANDBOXED_SHELL`
  (`("antigravity", "auto")`) are new. `Launch.shell_reach_off` is true when the host has
  no tail, `tools_url` is set and harness and asked mode are antigravity/auto;
  `Launch.env` then stamps `MOXI_COMMS_SHELL_REACH=off` beside the claim socket.
  `print_plan` prints a `shell` line for such a launch, in the Codex plan's words. Module
  docstring and `__all__` updated.
- `src/moxi_comms/api/__init__.py`: `INTERFACE = 12`; `ACP_WRAPPER_FLAGS` given out from
  the wrapper and in `__all__` beside `TERMINAL_WRAPPER`; docstring's first lines and an
  entry saying what is in the set, what isn't, that the host judges the rest, and that
  this wrapper ends with 75 when the name isn't bound in its wait and never starts the
  harness without it. `BIND_WAIT`, `ENDS_ON_BIND_TIMEOUT` and `WRAPPERS` unchanged.
- `src/moxi_comms/module.py`: `INTERFACES` gains 12, and its comment.
- `tests/fixtures/acp_compose.json`: only the `--agent-arg` words of launch `full` changed
  (argv, plan line and the Windows spawn's argv): `--agent-arg=--flag`, `--agent-arg=x`.
- `tests/test_acp_comms.py`, `tests/test_api.py`, `tests/test_release.py`,
  `tests/test_terminal_session.py`: below.
- `README.md` (one sentence on what `moxi comms acp` hands on), `docs/adapters.md` (the
  host's options, Antigravity in `auto` including the no-tools case and the
  launch-time mode, the four added to the terminal command's list, and `pi` added to the
  `ENDS_ON_BIND_TIMEOUT` line), `CHANGELOG.md` (one bullet at the top of Unreleased).

`test_contract.py` needed no change. Nothing in packages/turns or packages/launcher.

## Tests added or changed

- `test_each_host_option_reaches_the_host_once_with_its_spaces`: every option, a model,
  a resume id and two folders with spaces; each flag once, values kept whole, the folders
  and the agent's words in the order given, nothing else in the flags.
- `test_an_agent_word_with_a_dash_reaches_the_host_as_one_word`.
- `test_the_acp_wrapper_flags_are_the_parsers_host_options`: the parser's option strings
  less `-h`, `--help` and the ten written out equal the set; every flag at once is found
  in `host_argv`.
- `test_turns_acp_host_takes_every_option_the_wrapper_hands_on`: runs the installed
  `moxi-turns-acp-host` with the composed line (all nine, two `--add-dir`, harness word
  unknown, a written instructions file): exit 1, "unknown ACP harness", no
  "unrecognized arguments". The control with `--no-such-option`: exit 2,
  "unrecognized arguments". No harness starts.
- `test_an_antigravity_session_in_auto_is_taught_the_tools_only`: auto with tools ->
  stamp, `TOOLS_ONLY`, a shell line; default, accept-edits, plan and no mode -> no stamp,
  `TOOLS`; auto without tools -> no stamp, CLI form; Grok in auto with tools -> none;
  Muse in each of its modes and none -> none; an inherited stamp doesn't get through.
- `test_the_dry_run_of_an_antigravity_session_in_auto_writes_the_tools_only_text`: the
  dry run's launch line and the written layer one carry the tools-only line.
- `test_the_terminal_command_takes_its_options_and_a_command_after_the_dashes` gains
  `--model`, `--effort`, `--add-dir` and `--off-posture` as refused before `--`.
- `test_the_acp_hosts_options_after_the_dashes_reach_the_terminal_host_untouched`: the
  same words after `--` reach the terminal host as given, no flags before `--`, no tools,
  no stamp (also with an inherited one).
- `test_acp_wrapper_dry_run_builds_host_argv_and_writes_layer_one`: expects
  `--agent-arg=--flag`.
- test_api.py: announcement 2..12, `load` finds 12 (with `ACP_WRAPPER_FLAGS` a frozenset)
  and refuses 13, the name set; `BIND_WAIT` test unchanged and passing. test_release.py:
  `INTERFACES`.

## Runs

- Whole packages/comms suite (`-n 4`): 7138 passed, 1 failed, 54 skipped, 571 s wall.
  The one failure, `test_mcp_launch.py::test_the_contributor_and_listener_import_light`
  (import time 13.5 ms against a 10 ms bound), fails the same way on the start commit
  with my changes stashed (two runs, 11.5 and 13.5 ms): this sandbox's speed, not mine.
  After that run, two local names were renamed for the names check (`added_dir`,
  `added_dirs`); the five touched test files were run again: 220 passed.
- Process tests five times under `-n 2` (the host-parser test, the taught test and the
  dry-run test): 3 passed each time, 2.0-2.4 s.
- `moxi-dev check --static`: exit 0 (names pass after the rename).
- `moxi-dev check --only lint`: only the known deptry `_wmi` finding in
  packages/moxi-dev/tests/test_kit.py; comms clean.

## By hand, in a scratch home (HOME, MOXI_HOME, XDG_* pointed there; no daemon)

```
$ moxi comms acp --harness antigravity --name probe --model M --effort high --add-dir D --dry-run
identity   probe
  roster     cli
  cwd        <SCRATCH>/work
  acp        antigravity (a new session at this launch)
  directors  fleet-lead (policy, not provisioned); verified messages from these render as directives
  comms      <REPO>/.venv/bin/moxi comms
  claim      <SCRATCH>/moxi/runtime/comms/claim-acp-f8fb3b8242b8.sock
  adapter    log <SCRATCH>/moxi/state/comms/logs/acp-f8fb3b8242b8.log
  launch     <REPO>/.venv/bin/moxi-turns-acp-host --harness antigravity --cwd <SCRATCH>/work --model M --effort high --add-dir D --instructions-file <SCRATCH>/moxi/runtime/comms/comms-sessions/acp-f8fb3b8242b8/instructions.md
exit 0
```

No Antigravity session was started.

## The later texts

The adapter's later texts take the form from the same environment: `acp.serve` sets
`adapter.layer_form = layer_one_form(os.environ)`, and the forked adapter's `os.environ`
is the launch's environment (`hosted_wrapper.adapter_stdio` installs it, after
`stamp_tools`); on Windows `_spawn_and_wait` spawns the adapter with `env=env`, the same
mapping. The owed-reply reminder (`harness.py`, `form=lambda: self.layer_form`) reads
that form, so it is tools-only for a stamped launch on every platform.

## Decisions

- `--agent-arg` as one word, `--agent-arg=WORD`, for every word (minor). It changes the
  composed line only; the fixture's `full` launch changed in those words alone. Note:
  the wrapper's own parser still needs `--agent-arg=--flag` for a word with a dash, as
  before; it is the host line that changed.
- `print_plan` prints `shell      can't reach comms; the agent sends through comms' tools
  (MOXI_COMMS_SHELL_REACH=off)` for a stamped launch (minor).
- `Launch.shell_reach_off` also requires no tail, so a terminal launch is never stamped
  even if tools were somehow set (minor, forecloses nothing).
- Interface 12 holds 10 and 11 plus `ACP_WRAPPER_FLAGS`.

## Scan

See the final message (run after this report's commit).

## Owed

- The test files added or changed here, on Windows and macOS, and the dry run above on
  both.
- Once turns gives Antigravity its instructions: one live launch of a named Antigravity
  session in `auto` that sends a message with comms' tools.

No deploy step: no config, settings or store change.
