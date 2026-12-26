effort: high

# Cloud report: comms' tools given only where an agent needs them

## Start commit

`dcfe6aa3cc037894f5114dc7c773d139cd82a1e0` ("Merge branch 'launch-names-for-home'"),
checked out as `claude/cloud-steer-b5-tools-by-need`. First commit on it:
`1431ae43864c908e86025e443e707eb91047ad09`; this report is the second.

All seven points are built. Nothing was cut.

## What was built, file by file

### comms

- `src/moxi_comms/adapters/shell_send.py` (new). `answer(harness, *, cwd, env, command,
  flags=(), options=None, platform=None, read=None) -> Answer(sends, why, mode)`, which
  never raises (anything unexpected is "can't tell"). `Answer.needs_tools` is
  `sends is not True`. The order is: turns' tool limit stamp in the environment, then
  can't tell; no `moxi` script of this install, then can't tell; launcher absent,
  older than interface 18 or failing, then can't tell; a reading that doesn't know the
  harness (not Pi), then can't tell; a file that can't be read, then can't tell. After
  that, each harness:
  - Claude Code reads the launch's flags (last `--permission-mode`,
    `--dangerously-skip-permissions`, `--settings` as JSON or a file, `--disallowedTools`
    and `--tools`), then the launch settings' `defaultMode`, then the first saved mode.
    It sends only in `acceptEdits` or `bypassPermissions`, with no sandbox, no
    ask or deny rule on Bash, PowerShell, Write or Edit (a rule plainly for another
    command doesn't count), a `--tools` list that keeps the shell and Write, and no
    administrator's file. On Windows it sends only in bypass. In `acceptEdits` a command
    that needs quotes is can't tell.
  - Codex: an administrator's `requirements.toml`, then can't tell; a shell rule that
    asks before or forbids the comms command (by its full path or base name, and with
    `comms` as its second word), then no; a permission profile, then can't tell;
    `danger-full-access`, then yes; `workspace-write` sends only with the network on;
    `read-only`, then no.
  - OpenCode: settings in the environment, then can't tell. The agent is the launch's
    `default_agent`, else the saved one, else `build`. An agent the settings don't name
    (not `build`) is can't tell. An ask or deny on `*`, `bash`, `edit` or `write`, for
    every agent or this one, is no.
  - Pi: yes. ACP host: `on_acp_host()`, always can't tell.

  `allow_rules(command)` gives `--allowedTools=Bash(<command> <verb>:*)` for send,
  reply, agents, whoami, history, remove and help.
- `src/moxi_comms/adapters/session.py` (Claude wrapper):
  - New: `tools_given`, `tools_note`, `tools_line` (` (asked for)` or ` (why)`),
    `shell_line`, `COMMS_TOOLS_FLAG`, `add_comms_tools_flag` and `shell_allow_rules`.
  - `main` asks the test only when the tools are served and `--comms-tools` isn't passed,
    and stamps the pair only where they are given.
  - The allow rules are added only in `acceptEdits`, served and not given. They pass
    through `not_given`, so a rule the launch already names isn't doubled.
  - The print shows the tools line or the shell line. `tools_off` and its words are
    unchanged. The module text is updated.
- `src/moxi_comms/adapters/hosted_wrapper.py` (`HostedLaunch`): `tools_asked`,
  `shell_answer`, `gives_tools`, `given_url` and `tools_lines()`.
- `src/moxi_comms/adapters/codex_wrapper.py`:
  - `--comms-tools`, refused on a roster launch.
  - The test runs on the host's options after comms' flags, so the network default is
    included. That default goes by served.
  - `MOXI_COMMS_COMMAND` is stamped where the tools are served. The shell-reach and
    reach-note lines go by given, and only given is stamped.
  - New `preview_options`. `preview_shell_reach_off` is kept and calls it. The module
    text is updated.
- `src/moxi_comms/adapters/opencode_wrapper.py`: the same pattern, the test reading
  the host's options.
- `src/moxi_comms/adapters/pi_wrapper.py`: the flag and the test. Pi prints its tools
  or shell line only when the tools are served.
- `src/moxi_comms/adapters/acp_wrapper.py`: the flag on `moxi comms acp` only (the
  terminal wrapper takes none). The host is always given the tools, and the print uses
  `tools_lines()`.
- `src/moxi_comms/constants.py` and `src/moxi_comms/api/__init__.py`:
  `COMMS_TOOLS_WRAPPERS = {"acp", "claude", "codex", "opencode", "pi"}`, on the API at
  interface 2. The interface number is unchanged.
- `src/moxi_comms/mcp/additions.py` and `src/moxi_comms/context.py`: module texts.
- `src/moxi_comms/start_preview.py`:
  - `gives_tools(way, request, *, served)` uses the same test, from the request's rows:
    Claude Code's `permission_mode`, `settings`, `tools` and `disallowed_tools`; Codex's
    `sandbox` and `config`; OpenCode's `agent`, `permission` and `config`; each one's
    `extra_flags` and `target`. `comms_tools` true gives the tools.
  - Served and given are kept apart. With the daemon off, served is `[mcp] enabled`.
  - `with_own_row` fills `steered_by`, `lead` (`lead_beside`), `takes_steer` (None) and
    `steering_told` (True), as the daemon does for a fresh bind.
- Texts: `README.md` (a new section, *Which sessions get comms' tools*, with the table
  and the flag; the intro points to it), `docs/adapters.md`, `docs/configuration.md`
  (`[mcp] enabled`), `docs/security.md` and `CHANGELOG.md` (Unreleased).

### usage

- `src/moxi_usage/stop.py`:
  - `comms_verb(command, home, stamped)` takes the bare form, or the exact stamped
    command compared as text and then `<verb> ...` through the lexer. It refuses a second
    command, any other path and a verb outside the list.
  - `comms_command(session_env)` reads the variable named by comms' API (interface 2,
    `COMMAND_ENV`) from the guard's own environment.
  - `decide` and `hand_in` (`_step_kind`) pass `words_files=True` and the stamp. The
    module text is updated.
- `src/moxi_usage/allowlist.py`: `allowed(..., words_files=False)`. With it on, a `Write`
  of a `.json` file under a hand-in root is allowed. A Codex patch may add one (no update
  or delete). Writing another file type there is refused with words that name the words
  file (`NOT_HANDOFF_OR_WORDS`). `patch_sections` is new, and `patch_files` is kept.
- `README.md` and `CHANGELOG.md` (Unreleased).

### Files the brief didn't name

- `adapters/hosted_wrapper.py`, the shared launch class of four wrappers.
- `constants.py`, the home of the wrapper sets.
- `tests/conftest.py`: an autouse fixture that points the launcher's administrator
  folders (`MANAGED_DIRS`, `MANAGED_PREFERENCES`, OpenCode's managed folder, Codex's
  managed folder and the Windows registry read) into `tmp_path`, so no test reads the
  machine's files.

## Tests

### New files

- `packages/comms/tests/test_shell_send.py` (52 functions, 145 cases). The test, harness
  by harness, in a made-up home and project:
  - Each harness's line, with its reason.
  - Launcher absent, below interface 18, or raising: tools on.
  - A known-False reading: tools on (Pi excepted).
  - An unreadable file: on.
  - No script of this install: can't tell.
  - It never raises.
  - The ACP host: always on.
  - Claude Code: modes and their order; launch settings, saved settings and files;
    sandbox; ask and deny rules, an allow not undoing an ask, a rule on the full path;
    `--disallowedTools` and `--tools`; a managed file; Windows; a command that needs
    quotes.
  - The pairs: acceptEdits with a saved ask on the shell, bypass with a saved sandbox,
    full access with a tool limit.
  - A project's own file turns the tools on there and not in another folder.
  - The allow rules for the bare, full and spaced commands.
  - Codex: sandboxes and network; saved sandbox values never count; forbidden and prompt
    rules on `moxi`, on `moxi comms`, on another command under full access, and by base
    name; an unreadable rule file; `requirements.toml`.
  - OpenCode: agents, rules and settings in the environment.
  - The helpers, and a fake reading judged as a real one.
- `packages/comms/tests/test_comms_tools_given.py` (31 functions, 44 cases). The
  wrappers themselves:
  - Claude Code in acceptEdits gets no token, no server, no `mcp__comms__` rule, the
    shell start text and the seven `Bash(...)` rules, for both the full-path and bare
    commands.
  - A full path with a space gives the tools, and the print says why.
  - bypass: no rules, no tools.
  - default, plan and no mode: the tools, with their server and rules.
  - `--comms-tools` in bypass gives them, `(asked for)`.
  - Not served: nothing minted, the test not asked, no rules, the `tools_off` words.
    Checked for every mode, with and without the flag.
  - A project's own `.claude/settings.json` ask turns the tools on there only.
  - A dry run mints nothing and its launch line carries the rules.
  - Codex: no network named gives network off and the tools; full access and network
    on send from the shell (`MOXI_COMMS_COMMAND` stamped, no pair, no reach-off); the
    flag with full access.
  - Codex thread settings across six sandboxes, served and not, with and without the
    flag, are those served alone decides. A forbid rule on `moxi comms` gives the tools.
  - OpenCode: no binary to ask gives the tools; with no rule it sends; a project file
    asking gives the tools there only; a named agent's rules count, and an unnamed agent
    is can't tell; the flag, and not served; the command is stamped where served.
  - Pi: sends; the flag gives the tools; not served prints no tools line.
  - ACP: always tools, `(asked for)` with the flag, none when not served. The terminal
    wrapper has no flag.
  - The five parsers equal `COMMS_TOOLS_WRAPPERS`. A Codex or OpenCode roster launch
    refuses the flag.
  - One table over 19 launches, served and not served: every served launch has the tools
    or a shell shown to send, and no launch that isn't served has the tools.

### Tests added to existing files

- `packages/comms/tests/test_start_preview.py`:
  - Claude Code's start text and tools part per mode equal the real start (the
    listener's answer with the pair stamped only where the wrapper gives it).
  - Claude's `settings`, `disallowed_tools`, `tools` and `extra_flags` rows count.
  - `comms_tools` true gives the tools where the shell sends, for Claude, Codex,
    OpenCode and Pi. Claude's text with the flag is the tools text.
  - Codex's text with `--comms-tools` equals the wrapper's written instructions under
    full access and workspace-write.
  - An OpenCode project rule: the preview equals the wrapper.
  - Not served: no tools part, whatever the rows.
  - Daemon off: the tools part needs `[mcp] enabled` and given.
  - A preview starts no process (`Popen` and `fork` refused).
  - The own row's `steered_by`, `lead`, `takes_steer` and `steering_told` equal the
    daemon's row after a bind with the same steering. Checked with no lead, with a lead,
    and with a lead beside a declared director.
- `packages/usage/tests/test_stop.py`:
  - The variable is comms' own (loaded through `moxi.modules`).
  - The stamped command passes for each of the six verbs in the POSIX, spaced POSIX and
    PowerShell forms.
  - Refused: another path, a second command, a verb outside the list, no verb, a glued
    `commsx`, and a substitution.
  - The stamp is read from the guard's environment, not from the command.
  - A `.json` file is written beside the hand-off, then `send --message-file` passes,
    in both the stamped and bare forms.
  - A `.json` in the project, a `.txt`, or an `Edit` is refused. The refusal of another
    type names the words file.
  - Codex may add one by patch, but not update it or add one in the project.
  - `hand_in` counts the words file and the stamped send, and not another path.
- `packages/usage/tests/test_allowlist.py`: a words file is allowed only with
  `words_files`, only under a hand-off root, with no `Edit`. Without the option the
  refusal words are unchanged.

### Existing tests whose claim changed

- `tests/test_start_preview.py::test_each_harness_and_target_gets_the_parts_of_the_table`:
  the `opencode slot` row is `{"text": "launch"}` (it sends from its shell). `pi
  terminal` and `pi headless` are `{}`.
- `tests/test_start_preview.py::test_the_tools_part_names_them_as_the_agents_tool_lists_them`
  passes `comms_tools=True`.
- `tests/test_acp_comms.py` `NOT_HANDED_ON` holds `--comms-tools`.
- `tests/test_api.py`: the interface-2 names include `COMMS_TOOLS_WRAPPERS`.

## Suites

All runs used `uv run --locked --all-packages pytest -q -n 4`, in place, as the
checkout's owner.

- comms, in four parts:

  | Part | Passed | Skipped | Wall |
  | --- | --- | --- | --- |
  | 1 | 2101 | 8 | 130 s |
  | 2 | 2328 | 21 | 160 s |
  | 3 | 2217 | 41 | 110 s |
  | 4 | 1816 | 5 | 101 s |
  | **Total** | **8462** | **75** | **501 s** |

  No failures. A first full run before the last test-only fixes gave the same counts,
  in 571 s.
- usage: 3171 passed, 0 failed, 3 skipped, 45 s.
- `uv run --locked moxi-dev check --static`: exit 0. Names, ruff, refs, pronouns,
  machine, times, reads and starts all pass.
- `uv run --locked moxi-dev check --only lint`: exit 1, from moxi-dev's known sandbox
  finding only (`tests/test_kit.py:960:12: DEP001 '_wmi'`). comms and usage pass,
  contracts included.

### Timing tests, five runs each under `-n 2`

- comms `-m timed` in `test_start_preview.py` and `test_mcp_launch.py`: 2 passed in each
  of the five runs (6.8, 7.1, 7.4, 3.9 and 3.9 s).
- usage `-m timed` in `test_bench.py` and `test_ceiling.py`: 6, 6, 6, 5 and 6 failed in
  `test_bench.py`; `test_ceiling.py` passed in every run. The failures are database
  query timings over their limits on this machine (for example 365 ms against 300 ms,
  761 against 600, 167 against 150). The bench reads no code this change touches.
- To check, `test_bench.py -m timed` was run once with the start commit's `stop.py` and
  `allowlist.py` in place: 7 failed. Mine were then restored. The failures come from
  this sandbox's speed.

## Failures met while working, and their causes

- ruff FBT003 on a positional `Answer(True, ...)`: the class is now built with keywords.
- `test_the_codex_preview_refuses_config_the_host_refuses`: `_codex_options` caught
  `Refused`. It raises it again, so the existing claim holds.
- The static check flagged three things:
  - a local constant for `MOXI_TURNS_TOOLS`, which now reads `moxi_turns.TOOLS_ENV`;
  - two test names saying "environment", now "env";
  - one positional bool.
- Lint flagged test imports of `moxi_launcher` and `moxi_comms` across the optional
  module contract:
  - The conftest now uses `importlib.import_module`, as other comms tests use
    `importorskip`.
  - `test_shell_send.py` uses field-for-field stand-ins for the launcher's reading
    classes.
  - The usage test loads comms through `moxi.modules`.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
dcfe6aa3cc037894f5114dc7c773d139cd82a1e0 .` on the first commit: exit 0, no output. My
own diff holds no home path, machine name, user name, token or key.

## Decisions

- **Minor, forecloses nothing.**
  - Codex and OpenCode stamp `MOXI_COMMS_COMMAND` only where the tools are served. This
    keeps a not-served launch's environment as at the start commit, while usage can
    still read the command on any launch that might send from its shell. Claude and Pi stamp it
    on every launch.
  - Claude Code modes other than `acceptEdits` and `bypassPermissions` (default, plan,
    dontAsk, unknown) count as "asks before a shell command": tools on.
  - On Windows only `bypassPermissions` counts as sending: tools on otherwise.
    `acceptEdits` with a comms command that needs quotes is can't tell, because whether
    Claude Code's prefix rule matches a quoted command isn't shown.
  - Pi sends unless the test can't run at all. The launcher's reading doesn't know Pi,
    and that alone turns nothing on.
  - "No moxi found on PATH" (an unavailable lookup) turns nothing on by itself: the
    command is the full path. "No script of this install" is can't tell.
  - The usage stop compares the stamped prefix as text and reads the rest with its POSIX
    lexer. A PowerShell send whose arguments use PowerShell-only quoting is refused
    (fails closed).
  - The Claude allow rules include `help`, as the brief lists it. The stop's verbs stay
    the six message verbs, as at the start.
  - A Codex patch may only add a `.json` words file, not update one, to match "no Edit".
  - The OpenCode preview reads a `permission` list row as `tool=word` for every agent.
    A `config` that is not a mapping is can't tell.
  - The preview with the daemon off counts served as `[mcp] enabled`.
- **Major, forecloses nothing.** The default for a served launch is now "sends from its
  shell" wherever the test shows it can. Any doubt gives the tools.

## Deploy

- Release comms and usage together. Neither raises an interface number or a version
  floor.
- The test needs the launcher at interface 18. With an older launcher every launch keeps
  the tools.
- usage reads `COMMAND_ENV` from comms' interface 2.
- Nothing to migrate.

## What the lead should know

- The launcher row `comms_tools` isn't built and isn't named in any text.
- Pi's wrapper refuses `--no-mcp` with a name ("gets no comms tools, so it cannot
  hold a comms name"). This was left unchanged as the least change. With Pi sending
  from its shell, a later change may want to drop that refusal.
- The usage bench timings fail under `-m timed` on this machine at the start commit too.
