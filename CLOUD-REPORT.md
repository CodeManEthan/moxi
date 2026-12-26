effort: high

# comms and directories: answers to turns' start count

## Start

- Start commit: `546acd5e2c8ad39624853804bb26c5b3b7ef0902` ("Merge branch 'project-park'").
- Branch: `claude/cloud-cost-b7-comms-directories`, made from the start commit.
- Build commit: `5f35475b57997396d7ecbe967a771152144134b0`. This report is the commit after it.

## What was built, file by file

### packages/comms

- `src/moxi_comms/start_preview.py` (new). `preview(request)` answers the group
  `moxi.turns.start_previews`. `gives(harness, target)` reads the table: claude on every
  target gets text (route `start-list`) and tools; codex and opencode on every target get
  text and tools (route `launch`); pi gets tools alone; another harness with an adapter
  (`acp.HARNESS_KINDS`) on target `acp` gets text and tools; grok and muse on any target
  but `acp` and `headless` get text in the command line form and no tools; anything else
  and a session with no name get None. `text_of` builds the text with the start's code:
  `shim_roster.render_snapshot` over the environment the Claude wrapper stamps (name,
  directors, command and class, the tools pair with `session.MINTED_AT_LAUNCH`), or
  `codex.wrapper_layer_one` for every other tool, the form by `context.layer_one_form`, the
  shell-reach stamp by `codex_wrapper.shell_reach_off` and `acp_wrapper.SANDBOXED_SHELL`.
  Directors come from `directors.effective` with comms' config read through `request.env`.
  `read_daemon` reads `agents` and `mcp_endpoint` on one connection in a worker thread,
  1.2 s in all (`DAEMON_WAIT_S`), the connecting included: off, a refused version or a
  dropped connection reads as off; a daemon there that doesn't answer in time raises
  `TimeoutError`. `with_own_row` adds the session's own row as the daemon gives one for a
  fresh bind when the roster lacks it. `tools_part` gives one `tools` part, route
  `launch`: `- mcp__comms` on Codex, the six `mcp__comms__…` names on the others, and the
  definitions as compact JSON lines from `mcp.definitions`; with the daemon on there is a
  part only when it serves the tools, with it off `[mcp] enabled` decides and the note says
  "once comms runs". Notes and if-offs as asked; no `most_chars`.
- `src/moxi_comms/mcp/definitions.py` (new). The six tools' names, `HISTORY_LIMIT`,
  `HISTORY_DEFAULT`, `POSTURES`, `descriptions(expiry, taught=)` and the input schemas,
  moved from `mcp/tools.py`, and `definitions(expiry, taught=)`, the list as the endpoint
  serves it. Imports neither the MCP library nor the daemon.
- `src/moxi_comms/mcp/tools.py`. Takes those from `definitions`, keeps its names and its
  output schemas; its docstring now says OpenCode, Pi and Claude Code with tool search off
  load every definition at the start, and Codex lists only the server's name at a thread's
  start and loads the definitions on first use.
- `src/moxi_comms/adapters/session.py`. `stamp_command` (the comms command and class
  stamp, which `Session.env` now calls) and `endpoint_answer` (the `mcp_endpoint` read on a
  connected client, which `tools_endpoint` now calls), so the preview runs the same code.
- `src/moxi_comms/adapters/codex.py`. `wrapper_layer_one`, the layer one the Codex,
  OpenCode, ACP and terminal wrappers write (the director sentence keyed on the launch's
  own directors), now called by `codex_wrapper._write_layer_one`,
  `opencode_wrapper._write_instructions` and `acp_wrapper.render_instructions` in place of
  the three copies they had.
- `pyproject.toml`. The entry `comms = "moxi_comms.start_preview:preview"` with a comment;
  the turns dependency's comment says no released turns reads the group yet and the floor
  stays.
- `docs/adapters.md`. A section, *What a start gives*: which tool gets the block and the
  tools by which way, and that the start count asks the same.
- `README.md`, `CHANGELOG.md`. One sentence; one bullet at the top of Unreleased.

### packages/directories

- `src/moxi_directories/listener.py`. `preview(request)`: the start's text for
  `request.cwd` as given (a relative, empty or NUL-holding one gives None; no `PWD` or
  process folder fallback), as one `text` part on the start list, or None; `answering`
  takes every archive as answering with entries; `lines(path, judge=)` hands that answer to
  the lookup. `start` keeps its behaviour, the kinds-file guard around the folder lookup
  included. Docstring says an offline archive makes the start's line a little longer.
- `src/moxi_directories/lookup.py`. `kind_dirs(..., judge=)` passed to
  `_resolve_enabled`, `guard.judge` when not given: one way to be handed the answer.
- `pyproject.toml`, `README.md`, `CHANGELOG.md`. The entry
  `directories = "moxi_directories.listener:preview"` with a comment and the dependency
  comment; one sentence; one bullet.

## Tests added

All are new at the start commit's code, where `moxi_comms.start_preview`,
`moxi_comms.mcp.definitions` and `moxi_directories.listener.preview` don't exist, so they
fail there; they were not run against the start commit.

`packages/comms/tests/test_start_preview.py` (new):

- `test_each_harness_and_target_gets_the_parts_of_the_table`: the table row by row (23
  rows), each part's kind and route, None for the rows comms gives nothing.
- `test_the_target_defaults_to_the_terminal`: no `target` reads as `terminal`.
- `test_a_session_with_no_name_gets_nothing`: None for no name and an empty one.
- `test_a_name_or_scope_comms_does_not_take_raises`, `test_a_config_that_cannot_be_read_raises`.
- `test_the_notes_say_what_the_agent_misses`: notes, if-offs, no `most_chars`, not kept.
- `test_claude_codes_text_is_the_listeners_start_answer` (with and without tools),
  `test_the_tools_change_claude_codes_text`, `…_with_a_declared_director`,
  `…_with_the_machines_director` (with and without taking policy directors),
  `…_in_a_scope`, `…_with_the_daemon_off`: the text equals `listener.answer` at the start
  of a session built as the Claude wrapper builds it.
- `test_the_own_row_is_the_one_a_fresh_bind_gives`: the preview before the bind equals the
  one after it, on Claude Code, Codex, an ACP tool and the terminal host.
- `test_a_standing_name_gets_its_standing_tier`.
- `test_another_sessions_stamps_change_nothing`: another session's stamps give the same
  parts.
- `test_codexs_text_is_what_its_wrapper_writes`: every sandbox (none, read-only,
  workspace-write, danger-full-access), with and without the tools, against the file the
  wrapper's start writes; turns' shell lookup answers the PATH lookup's for the wrapper and
  fails if the preview calls it.
- `test_opencodes_text_is_what_its_wrapper_writes`,
  `test_an_acp_launchs_text_is_what_its_wrapper_writes` (Copilot, Antigravity with and
  without `auto`), `test_a_terminal_launchs_text_is_what_its_wrapper_writes`,
  `test_a_wrappers_text_with_the_daemon_off`: the same for the others.
- `test_the_tools_part_names_them_as_the_agents_tool_lists_them`,
  `test_the_six_names_are_comms_tools_names`,
  `test_a_daemon_that_does_not_serve_the_tools_gives_no_tools_part`,
  `test_with_the_daemon_off_the_mcp_setting_decides`,
  `test_the_definitions_carry_the_configs_expiry`.
- `test_a_daemon_that_never_answers_raises`,
  `test_a_daemon_that_never_answers_raises_within_its_time` (timed: under 1.5 s),
  `test_turns_shows_a_silent_daemons_comms_unknown_and_the_others_rows`: a socket that
  accepts and never answers; comms' row is unknown, directories' answers.
- `test_a_preview_reads_the_daemon_on_one_connection`.
- `test_a_preview_changes_nothing` (daemon serving with the name bound, and daemon off):
  every file under comms', turns' and directories' state, config, cache, data and runtime
  roots and the Claude home equal before and after six previews and turns' `start_parts`;
  the daemon's `agents` answer equal; no token minted, no process or fork; nothing printed;
  nothing logged on the preview's threads.
- `test_turns_asks_both_installed_previews`,
  `test_comms_in_off_loses_its_text_on_both_routes_and_keeps_its_tools`,
  `test_comms_off_the_start_list_still_counts_on_codex_and_is_unlisted_on_claude`.

`packages/comms/tests/test_mcp_tools.py` (extended):

- `test_the_counted_tools_are_the_ones_the_endpoint_lists`: the preview's definitions equal
  name, description and input schema of what an MCP client lists from the serving daemon.
- `test_a_daemon_that_does_not_serve_them_counts_none`.
- `test_with_the_daemon_off_the_counted_tools_are_those_it_will_serve`: with
  `mcp.enabled` true the definitions counted while the daemon is off equal the listing once
  it serves; with it false none is counted and the daemon serves none.
- `test_the_definitions_and_the_preview_load_no_mcp_library`: a fresh interpreter imports
  both modules and builds the definitions, and none of `mcp`, `uvicorn`, `starlette`,
  `pydantic`, `httpx2` is loaded.

`packages/directories/tests/test_listener.py` (extended):

- `test_the_preview_is_registered_for_turns_start_count`.
- `test_the_preview_is_the_start_for_no_kind_and_for_one`, `…_for_several_kinds`,
  `…_over_a_cap`, `…_with_a_lookup_warning`, `…_for_a_kinds_file_that_cannot_be_read`.
- `test_the_preview_for_a_session_dir_not_made_yet_is_the_start_once_it_is`.
- `test_the_preview_takes_the_cwd_as_given_and_a_relative_one_gives_none`.
- `test_the_preview_tests_no_archive_and_records_nothing`: with archive tests made to fail
  and process starts refused, the preview runs, the kind's state is unchanged, and its text
  equals the start's with the archive answering.

No existing test was changed, and no existing test's claim changed.

## Suites

Run as a non-root user, `UV_PYTHON=3.12`, umask 022, each batch bounded by `timeout`,
`uv run --locked --all-packages pytest <files> -n 4`, after the last source change:

| package | batches | passed | failed | skipped | wall |
|---|---|---|---|---|---|
| comms | 17 of 12 files | 7999 | 0 | 75 | 590 s |
| directories | 3 of 4 files | 242 | 0 | 4 | 10 s |

The skips are the suites' own platform skips (Windows-only and macOS-only cases).

Five runs under `-n 2` of `tests/test_start_preview.py` and the four new
`test_mcp_tools.py` tests (the silent-socket, timed and endpoint tests among them): 97
passed each time, 0 failed; 24.4 s, 21.4 s, 21.6 s, 20.7 s, 21.0 s.

## Failures met on the way, and their causes

- `test_hygiene.py::test_retired_slot_vocabulary_stays_in_compatibility_sites` failed on
  the first full run: comms' source may not carry the word the launcher's `slot` target is
  spelled with. Fixed in the new module: the terminal host's targets are every target but
  `acp` and `headless`, and the worker's answer holder is renamed.
- `test_listener.py::test_a_kinds_file_that_cannot_be_read_gives_one_line_saying_so`
  failed after a first refactor that took the folder lookup out of the kinds-file guard;
  the guard covers it again.
- Lint: turns may be reached only through `moxi_turns`; the imports of
  `moxi_turns.startcost` became `moxi_turns.StartPart` and `moxi_turns.PreviewRequest`.
- Static: three names (MX3) and four boolean positional arguments (FBT) in my files, fixed.

## Checks

- `uv run --locked moxi-dev check --static`: exit 0 (names, ruff, refs and the rest pass).
- `uv run --locked moxi-dev check --only lint`: exit 1, from the known deptry finding
  alone: `packages/moxi-dev/tests/test_kit.py:960:12: DEP001 '_wmi' imported but missing
  from the dependency definitions`. comms and directories pass.

## Scan

`timeout -s INT -k 30 600 uv run --locked moxi publishing scan --ci --rev HEAD --from
546acd5e2c8ad39624853804bb26c5b3b7ef0902 .` on the build commit: exit 0, no finding; its
output holds only uv's deprecation warnings and the workspace's build lines. A read of
`git diff 546acd5e..HEAD` finds no home path, machine name, user name, token or key; the
tests' placeholders (`not-this-sessions`, `127.0.0.1:9`) are fake values. The scan is run
again on this commit before the push.

## Choices

None of these met a contradiction in the request; each is the reading that changes least.

- The terminal host's targets are named by exclusion (minor; forecloses nothing). The
  launcher's targets are `acp`, `headless`, and two terminal-host ones; comms' hygiene test
  forbids the spelling of one of them in comms' source, so grok and muse on any target but
  `acp` and `headless` count as the terminal host. An unknown target therefore counts as
  the terminal host for those two.
- turns' API names the routes in words only (`moxi_turns` exports `StartPart` but not
  `START_LIST` or `LAUNCH`), so `start_preview` defines `START_LIST = "start-list"` and
  `LAUNCH = "launch"`; directories uses `StartPart`'s default route (minor).
- The tools turns' terminal host takes are a constant, `TERMINAL_HOST_HARNESSES = ("grok",
  "muse")`, with a comment: turns' API offers no list (minor; an outside-package export
  would replace it, left out).
- The Codex sandbox's thread parameters are composed in the preview as `comms_flags` makes
  them, not read back through turns' `codex.launch_args`, which needs a launch's `--cwd`
  (minor).
- No setting launches a tool without comms' tools (Pi's `--no-mcp` is refused with a name),
  so none is followed and none was built (minor).
- A daemon that refuses this comms' version or drops the connection reads as off, as the
  wrappers read it (minor).
- The 1.2 s bound is kept by a worker thread: `moxi.ipc.connect` spends its whole timeout
  on the hello again after connecting (minor; the thread ends at the socket's own timeout).
- Claude Code on target `acp` names comms as the ACP wrapper does (`own_comms`, no class)
  (minor).
- On Claude Code, the text is the snapshot; a start's answer can also lead with a note the
  adapter left (a respawn line), which the preview can't know (minor).
- The layer one's "asks" line follows the process's providers as the start's code does;
  the tool descriptions use `asks.taught(request.env)` (minor).
- Pi with a daemon that doesn't serve the tools answers an empty list, which turns reads as
  nothing (minor).
- The terminal-host test binds the name without `asks`, which needs a claim; no roster
  renderer reads `asks` (minor).
- `codex.__all__` gains `wrapper_layer_one` at its end; `listener.__all__` keeps its order
  with the new names after it (minor).

Source files touched beyond the two new modules, and why: `adapters/session.py`,
`adapters/codex.py` and the three wrappers, so the preview runs the start's own code with
no second copy; `directories/lookup.py`, so the lookup takes the archives' answer the same
one way the start line does.

## Deploy

Reinstall the two packages in an install (`uv sync --locked --reinstall-package
moxi-comms --reinstall-package moxi-directories` in this workspace) so the entry points are
registered. No version floor moves and no interface number is new. A turns with the start
count reads both; an older turns asks neither, and nothing else changes for it.

## Notes for the lead

- On Codex and OpenCode the sentence naming which comms to run can differ from a start's:
  the wrappers ask the agent's own shell, which a preview never starts.
- If turns exported its route names and its terminal host's tool list, comms could read
  them instead of naming them.
