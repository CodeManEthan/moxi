"""turns: the one interface to each harness's session (Moxi's `moxi_turns`).

Only turns puts input into a session (a turn, mail, `/clear`, `/exit`, and the context a
module adds at a session's start or at a prompt), and only turns takes session events
out of the harness. This package is turns' whole public API, the announcement's
`API = "moxi_turns"`; every submodule is internal.

    import moxi_turns as turns

    s = turns.find(session_id="…")   # or pid=… (walk up), harness_pid=… (exact),
                                      # descendant_of_pid=… (walk down)
    s = turns.wait_ready(session_id="…", timeout_s=30)   # same lookups, and its Ready seen
    s.harness                        # "claude" | "codex" | "opencode"
    s.pid, s.endpoint_pid            # the harness process; the process serving the endpoint
    s.capabilities                   # frozenset of CAPABILITIES' names the session offers
    turns.adapter_capabilities("claude")  # capabilities declared by an adapter; empty
                                      # for a harness turns has no adapter for
    s.info; s.refresh()              # the endpoint's last `session` answer; ask again
    f = s.facts()    # Facts(session_id, turn_number, turn_open, turn, agents, draft, at,
                     #       stale, ready); turn: OpenTurn | None
    a = s.agents()   # Agents(entries, complete, at)
    sh = s.shells()  # a Codex host's running terminal tails (capability shells)
    turns.STALE_AFTER_S   # seconds a `waiting` Claude subagent must be silent to read
                          # stale (capability stale-agents): it reads `idle`, and an
                          # entry's `last_write_at` plus this is when it would
    e = s.env(names)   # {name: value | None}: the session's own environment, read
                           # from its endpoint (capability environ; at most 64 names)

    d = s.deliver(text, *, only_if_idle=False, if_turn_number=None, refuse_draft=False,
                  refuse_agents=False, ref=None, by=None, senders=())
    d = s.steer(text, *, ref=None, by=None, senders=(), restart_limit=False)
                             # by: the asking module; senders: the names the text speaks
                             # for; prompt listeners read them as delivery_by and
                             # delivery_senders; restart_limit: the text is a prompt the
                             # person typed, so a reporting child's run limit counts its
                             # seconds again
    d.limit_restarted        # whether that steer started the seconds again
    d = s.fork(text, *, by, ref=None, keep=False, round_timeout_s=None, name=None,
               fresh=False, report=None)
                             # a fork of the main loop (capability fork), or a fresh
                             # subagent; name labels it, report checks its round's
                             # answer before it returns; Started carries its agent_id,
                             # Ended its answer; round_timeout_s bounds the wait for
                             # its answer (None: 120 s on Claude Code)
    d = s.fork_continue(delivery, text, *, ref=None, keep=False, round_timeout_s=None)
                             # the fork's next round
    d.id, d.ref              # id None until a hand-in whose answer never came is found
    d.wait_started(timeout_s)  # Started | Refused | Lost
    d.wait_ended(timeout_s)    # Ended(turn_id, outcome, delivery, ref, answer) | Refused
                               # | Lost; answer: the turn's final text, None when the
                               # turn had none or the harness gave none
    s.ack(ref)               # keep=True (deliver, fork, fork_continue; capability keep)
                             # keeps a delivery's end until its ref is acked, readable
                             # by the waits after the endpoint has ended too
    v = turns.wait_ref(ref, *, session_id, until="ended", timeout_s=None)
    turns.ack(ref, *, session_id)    # the same for a caller holding no Delivery, on the
                                     # live endpoint or turns' state folder
    r = turns.kept_report(invocation, *, session_id)   # {end, reason, text, child,
                              # settled_at} | None: the end a child reporting to its
                              # caller kept for invocation, text the report when it
                              # passed; None while none is kept; ack(invocation, ...)
                              # removes it

    r = s.command("clear" | "exit" | "compact", *, if_turn_number=None, timeout_s=None,
                  stop_shells=False)              # Ran(new_session_id, shells) | Refused | Failed
    w = s.watch(*, stream=False)   # w.facts, then iterate Ready | TurnStarted |
                              # TurnSteered | TurnEnded | InteractionOpened |
                              # InteractionClosed | ChatItems, and one Gone; w.close().
                              # stream=True on a session with reply-stream adds
                              # ReplyText(turn_id, session_id, text) as the answer is
                              # written and ReplyTool(turn_id, session_id, tool) as a
                              # tool starts; w.streams says whether it streams (False:
                              # the session can't, and the watch goes on without),
                              # w.reply the open turn's text so far (ReplyText | None)
    r = s.cancel()            # "sent" | "refused" (capability cancel): the running turn
                              # alone ends, aborted; refused when none runs
    h = s.handle_stops(on_stop)   # one stop handler per session; h.close()
    s.close()                 # or `with turns.find(...) as s:`
    adds = turns.launch_additions(harness, *, cwd, env, session_id=None, commands=(),
                                  refuse=None)
                              # LaunchAdditions(harness, argv, env, options, notes): what a
                              # launch about to start adds; modules contribute through the
                              # group moxi.turns.additions (a Contribution each;
                              # its mcp_servers McpServer(url, token_env) values);
                              # refuse(fragment) -> str | None skips one module's alone
    names = turns.mcp_server_names(harness, *, cwd, env)
                              # {server name: module}: each MCP server a launch of harness
                              # registers through the additions; asks as the doctor does
    p = turns.start_plan(harness, env=None, *, kept_chars=None, off=())
                              # StartPlan(harness, total, limit, ceiling, entries,
                              # skipped): the start list as a session would get it, each
                              # StartEntry(name, kind, share, size, kept_chars) with its
                              # nominal share, kept_chars {entry: length} of the kept
                              # text its caller says an entry answers taken off first;
                              # the entries `off` names take no share and are skipped;
                              # runs no listener
    parts = turns.start_parts(turns.PreviewRequest(harness, cwd, name=None, settings={},
                                                   env={}), wait_s=2.0)
                              # StartParts: every package's start preview (group
                              # moxi.turns.start_previews, a list of StartPart(kind, text,
                              # later_text, route, kept, most_chars, note, if_off) each),
                              # the start list, its files and the last start's sizes,
                              # asked at once; changes nothing
    cost = turns.start_cost(parts, *, off=(), reached=True)
                              # StartCost(harness, rows, total_chars, total_tokens,
                              # at_least, room_chars, used_chars, later_chars,
                              # later_tokens, unlisted, reached, own_files): one count
                              # of the start, a StartCostRow per package part;
                              # as_dict() is plain JSON with no text in it
    cost.own_files            # OwnFiles(is_known, reason, files, total_chars,
                              # total_tokens, at_least, gaps): the instruction files of
                              # the person's own (CLAUDE.md, AGENTS.md) Claude Code, Codex
                              # or OpenCode reads at each start, an OwnFile(path, scope,
                              # chars, tokens, reason, needs_approval) each; outside the
                              # total, the same whatever `off` and `reached` say
    turns.rounded_tokens(chars, harness)   # characters as tokens for the launch's harness
    turns.KeptText(text)      # a start row's answer the start keeps whole: its length
                              # comes off the total first, cut only when kept texts
                              # together pass it
    turns.Line(text)          # a start row's answer for its package's one line in the
                              # block of package lines; plain text an unlisted package
                              # gives beside it stands under the line as its facts
    turns.PartedText(text, parts, instead)   # a start row's plain text with a piece for
                              # each of other packages: shared as `text`, then the piece
                              # of each package whose line is in the block is taken out,
                              # `instead` once in their place
    turns.SMALLEST_START_CHARS   # the smallest start total turns gives any harness
    s = turns.codex.launch(cwd, *, instructions=None, env=None, window=True, options=None,
                           verify=None, additions=None, resume=None)   # a Codex host
    kw = turns.codex.launch_args(argv)   # moxi-turns-codex-host's flags as launch()'s
                                         # keywords; that entry runs the host as a
                                         # process of its own: wait_ready(harness_pid=its pid)
    turns.codex_host_available()         # True when the Codex host can start (the
                                         # `codex` extra is installed and no refusal
                                         # stands); imports nothing
    turns.codex_extra_installed()        # True when the `codex` extra is installed
    turns.codex_host_refusal(env=None)   # why this system can't run the Codex host
                                         # (moxi-turns-codex-host exits 1), or None;
                                         # None on Linux and macOS, and on Windows
                                         # unless it has no Unix sockets, the socket
                                         # path is too long, or Codex is older than
                                         # 0.172.0
    lookup = turns.codex_command_lookup(env)   # the model-command shell and its one
                                         # absolute bare-moxi application path, or None
    turns.codex_hook_trust(file, event, group, handler=0, env=None)
                                         # whether Codex runs one hook of the user's, from
                                         # its files: trusted, untrusted, modified,
                                         # disabled, hooks-off or missing
    turns.claude_host_refusal(argv, *, env=None)   # why moxi-turns-claude-host would
                                         # refuse these flags (exit 2), or None
    lim = turns.codex_rate_limits(timeout=3.0)   # CodexLimits(payload, received_at, via)
                              # | None: a live Codex host's `usage.codex_limits` (via
                              # "host"), else an app-server of its own ("app-server")
    s.mcp_reload()            # a Codex host (capability mcp-token): settle its launch's
                              # MCP servers, reloading a failed one; {reloaded, servers}
    s = turns.opencode.launch(cwd, *, instructions=None, env=None, options=None,
                              additions=None, resume=None, fork=None, window=False,
                              asks=None)   # an OpenCode host, experimental; asks
                                           # "reject" | "once" answers its permission asks
    kw = turns.opencode.launch_args(argv)   # moxi-turns-opencode-host's flags as
                                            # launch()'s keywords; that entry runs the
                                            # host as a process of its own:
                                            # wait_ready(harness_pid=its pid)
    turns.opencode_host_available()      # True when the OpenCode host can start (an
                                         # opencode binary resolves)
    turns.opencode.launch_config(options, instructions_path)
                                         # the config object the host lays into its
                                         # server: options, with turns' instructions
                                         # named when there is an instructions file
    lookup = turns.opencode_command_lookup(binary, version, env)   # OpenCode's agent
                                         # shell and its bare-moxi application path
    turns.pi_leg_available()             # True when turns can serve a Pi run's
                                         # endpoint (Unix sockets here)
    turns.Guard(name, calls, *, who="any", match=None, match_flags="", judge=None,
                deny="", wants=(), on_error="allow", deadline_ms=500, switch=None,
                sessions=None, doc="", step="call")
                              # a guard, declared in a module's GUARDS (group
                              # moxi.turns.guards); its judge takes a ToolCall (prompts:
                              # Prompt values) and answers None | Allow(line) | Deny(reason);
                              # sessions, "package.module:function", takes the session's
                              # env and answers True to turn the guard on there, asked
                              # once at the session's start
    turns.touched_files(call)   # (TouchedFile(path, kind, text), ...): the files a write
                              # call touches, in its order; kind write | add | update |
                              # delete | moved-from | moved-to; () for any other call
    t = turns.read_shell(text, *, dialect="sh")   # ShellText(commands, marks): shell,
                              # PowerShell or cmd text (DIALECTS) read without running it;
                              # never raises. ShellCommand(words, redirects, ended_by);
                              # ShellWord(text, position, subs, *, is_sub, fields),
                              # each substitution a NUL in text and its text in subs,
                              # fields the words bash splits a ${x:-default} into;
                              # ShellRedirect(operator, fd, target, body, subs);
                              # ShellMark(kind, position), what a strict guard may refuse,
                              # its kind one of MARK_KINDS
    col = turns.tool_map(harness, *, env=None)   # Column(harness, tools, shell, live) |
                              # None: the map from a tool list's entries (read, search,
                              # edit, command:<words>) to the harness's calls; a launch
                              # stamps the list in TOOLS_ENV and turns' tool-list guard
                              # refuses every call it does not admit
    col.problems(entries)     # [(code, text)]: tool-list-entry, tool-list-unmapped or
                              # not-yet; empty when the list runs on that harness
    col.allowed_tools(entries)   # the tool names the list admits a call of there
    col.stamp(entries, start_dir)   # the TOOLS_ENV value; col.read_only is read-only's
                              # list
    turns.refuse_entry_problem(entry)   # None for command:<words> or tool:<name>, else
                              # why it is outside the parent-refusal form
    turns.refuse_stamp(children)  # the REFUSE_ENV value; children is an iterable of
                              # (child preset name, refusal entries) pairs
    turns.refused_command(env, words)   # the child whose command:<words> refusal in
                              # env's REFUSE_ENV stamp starts the command words, or None
                              # (no stamp, or one that doesn't read)
    turns.run_limit_stamp(seconds, calls, handoff_to=None)  # the RUN_LIMIT_ENV value;
                              # zero means no limit of that kind; handoff_to, the launch's
                              # hand-off file, which the run limit's warning names
    turns.run_limit_reached(harness, session_id, *, env=None)   # True when turns refused
                              # a call of that session for its run limit, False when its
                              # record holds none, None when turns can't tell
    turns.run_limit_covers(harness)   # whether turns' run-limit guard judges every call
                              # of that harness
    turns.report_flight_s(env=None)   # the flight bound (report.flight_s), in seconds
    turns.CODEX_HOOK_LIMIT_S  # the most Codex lets a turns hook run, in seconds
    turns.grok_points(env=None)   # {"pre", "after", "reason"}: whether turns' Grok hook
                              # judges calls for env's environment, read from the files
                              # placed there (pre true when the hook, its script and the
                              # ping it runs are there; reason then lists the ids of the
                              # guards on whose tools its matcher lacks); starts no process
    turns.opencode_points(env=None)   # {"pre", "after", "reason"}: whether turns acts
                              # at OpenCode's calls for env's environment, read from the
                              # plugin placed there (both true only for this turns' own
                              # copy naming this environment's ping)
    c = turns.cloud_guards(*, env=None, made=None)   # CloudGuards(guards, modules, settings,
                              # files, expectations): what the guards that are on for
                              # Claude Code need in a cloud session, for the setup script:
                              # each CarriedSetting(module, key, text) for `moxi config
                              # set`, each CarriedFile(source, path, text) under turns'
                              # config folder, and the text `moxi turns cloud-hook enable
                              # --expect -` reads. Raises CloudGuardsError(reasons)
    h = turns.cloud_hook(*, env=None)   # CloudHook(is_placed, is_deciding, guards, why):
                              # whether the hook `moxi turns cloud-hook enable` places is
                              # there, and whether the guards decide in this session
    s.invocation(invocation)  # {state, end} of a child firing this session holds
    turns.command_word_index(command, *, dialect="sh")   # the index of the word naming
                              # what a command runs, past assignments (PowerShell's too),
                              # reserved words and wrappers; None when it runs nothing
                              # the reader can name
    turns.shell_scripts(t, *, dialect="sh")   # (ShellScript(text, dialect, command_index,
                              # source, word_indexes), ...): the text a command hands a
                              # shell to run, from its argument, a heredoc, a here-string
                              # or a pipe (SCRIPT_SOURCES), and the command's words it was
                              # made from
    turns.shell_paths(text, *, dialect="sh", cwd=None, home=None, windows=None)
                              # ShellPaths(written, resolved, unresolved, truncated,
                              # charged): the paths a shell call's text names, as written,
                              # and as the text's own assignments, literal cd and globs
                              # settle them. `charged` is the characters that resolving
                              # handled
    p.near(root, *, fold=False)   # for a ShellPath: the path at or under root, or the
                              # folder above it, that it can name, by text alone; or None
    turns.glob_links(paths, *, untouched=())   # ShellPaths: where the patterns of paths
                              # lead through a symbolic link there now, within fixed limits;
                              # nothing under a folder of untouched is opened or stated
    turns.START_TEXT_OFF_ENV  # the variable a launcher stamps with the start-list entries
                              # whose text the session goes without, a JSON list
    turns.start_text_off(env)    # the names whose start text the session goes without,
                              # as a frozenset: the stamp's (none with no stamp or an
                              # unreadable one) and those of turns' setting
                              # start.left_out, together
    turns.OLD_CODE_LINE_ENV   # the variable a launcher stamps with the line turns gives
                              # the session's main agent once its process holds old code

A request the endpoint never got reads as refused (`Refused("gone")`); one it got and
did not answer in time has an unknown outcome, never a refusal (the `Delivery` above,
`Failed("unanswered")` for a command).

The wire under it is turns' socket protocol, `contracts/socket-protocol.md`.

The package imports nothing when it loads: each name above loads its submodule on first
use (PEP 562). A hook process imports `moxi_turns.hooks`, which pays this package first,
and must not pay the core, sockets or threads with it (the hooks' law 3).
"""

from __future__ import annotations

_RESULT_EXPORTS = (
    # keep-sorted start
    "Agent",
    "Agents",
    "CAPABILITIES",
    "COMMANDS",
    "COMMAND_REFUSALS",
    "ChatItems",
    "DELIVERY_REFUSALS",
    "DeliveryRef",
    "Ended",
    "Facts",
    "Failed",
    "Fired",
    "Gone",
    "HOLDS",
    "InteractionClosed",
    "InteractionOpened",
    "KeptText",
    "LeftShell",
    "Line",
    "Lost",
    "OUTCOMES",
    "OpenTurn",
    "PartedText",
    "READY_SOURCES",
    "Ran",
    "Ready",
    "Refused",
    "ReplyText",
    "ReplyTool",
    "SessionEvent",
    "Shells",
    "Started",
    "StopFacts",
    "TurnEnded",
    "TurnStarted",
    "TurnSteered",
    # keep-sorted end
)

#: Each public name and the submodule that holds it.
_WHERE = {
    "CODEX_WINDOW_CLEAR_FILE_ENV": "codex_env",
    "acp_call_guards": "acp.profiles",
    "acp_command": "acp.profiles",
    "acp_profile": "acp.profiles",
    "adapter_capabilities": "adapters",
    "codex": "codex",
    **dict.fromkeys(("find", "sessions", "wait_ready", "wait_ref", "ack", "kept_report",
                     "Session",
                     "Delivery", "Watch", "StopHandler", "TurnsError", "VersionError"),
                    "client"),
    **dict.fromkeys(("launch_additions", "mcp_server_names", "LaunchAdditions",
                     "Contribution", "AdditionsRequest", "McpServer"), "additions"),
    **dict.fromkeys(("codex_extra_installed", "codex_host_available",
                     "codex_host_refusal"), "codex_host"),
    "codex_command_lookup": "codex_shell",
    "codex_hook_trust": "codex_user",
    "claude_host_refusal": "claude_host",
    **dict.fromkeys(("cloud_guards", "CloudGuards", "CloudGuardsError", "CarriedFile",
                     "CarriedSetting", "cloud_hook", "CloudHook"), "claude_cloud"),
    **dict.fromkeys(("codex_rate_limits", "CodexLimits"), "codex_appserver"),
    "FORK_OF_ENV": "fork_context",
    "OLD_CODE_LINE_ENV": "old_code",
    **dict.fromkeys(("OwnFile", "OwnFiles"), "own_files"),
    **dict.fromkeys(("start_plan", "StartPlan", "StartEntry", "SMALLEST_START_CHARS",
                     "START_TEXT_OFF_ENV", "start_text_off"), "listeners"),
    **dict.fromkeys((
        # keep-sorted start
        "PreviewRequest",
        "StartCost",
        "StartCostRow",
        "StartPart",
        "StartParts",
        "rounded_tokens",
        "start_cost",
        "start_parts",
        # keep-sorted end
    ), "startcost"),
    "grok_points": "grok_user",
    "opencode": "opencode",     # a host's namespace (`turns.opencode.launch`): the module
    "opencode_host_available": "opencode_host",
    "opencode_command_lookup": "opencode_shell",
    "opencode_points": "opencode_plugin",
    "pi_leg_available": "pi_endpoint",
    **dict.fromkeys(_RESULT_EXPORTS, "results"),
    **dict.fromkeys(("Guard", "ToolCall", "Prompt", "Allow", "Deny", "TouchedFile",
                     "connected_tool", "read_only_command", "touched_files"), "guards"),
    **dict.fromkeys(("DIALECTS", "MARK_KINDS", "SCRIPT_SOURCES", "read_shell",
                     "shell_scripts", "command_word_index", "ShellText", "ShellCommand",
                     "ShellWord", "ShellRedirect", "ShellScript", "ShellMark"),
                    "guards.shell"),
    **dict.fromkeys(("shell_paths", "glob_links", "ShellPath", "ShellPaths"),
                    "guards.paths"),
    **dict.fromkeys(("tool_map", "Column", "TOOLS_ENV", "REFUSE_ENV",
                     "refuse_entry_problem", "refuse_stamp", "refused_command"),
                    "tool_list"),
    **dict.fromkeys(("RUN_LIMIT_ENV", "run_limit_stamp", "run_limit_reached",
                     "run_limit_covers"), "run_limit"),
    **dict.fromkeys(("REPORT_ENV", "Duty"), "report"),
    "COMMANDS_ENV": "config",
    "report_flight_s": "config",
    "CODEX_HOOK_LIMIT_S": "codex_hooks",
    "STALE_AFTER_S": "claude_stale",
}

__all__ = [
    "CODEX_WINDOW_CLEAR_FILE_ENV",
    "acp_call_guards",
    "acp_command",
    "acp_profile",
    "adapter_capabilities",
    "CarriedFile",
    "CarriedSetting",
    "CloudGuards",
    "CloudGuardsError",
    "CloudHook",
    "cloud_guards",
    "cloud_hook",
    "find", "sessions", "wait_ready", "wait_ref", "ack", "kept_report", "codex",
    "codex_extra_installed",
    "codex_host_available", "claude_host_refusal",
    "codex_host_refusal",
    "codex_command_lookup",
    "codex_hook_trust",
    "grok_points",
    "OLD_CODE_LINE_ENV",
    "opencode",
    "opencode_host_available",
    "opencode_command_lookup",
    "opencode_points",
    "pi_leg_available",
    "OwnFile",
    "OwnFiles",
    "codex_rate_limits", "CodexLimits", "start_plan", "StartPlan", "StartEntry",
    "SMALLEST_START_CHARS",
    "START_TEXT_OFF_ENV",
    "start_text_off",
    # keep-sorted start
    "PreviewRequest",
    "StartCost",
    "StartCostRow",
    "StartPart",
    "StartParts",
    "rounded_tokens",
    "start_cost",
    "start_parts",
    # keep-sorted end
    "launch_additions", "mcp_server_names", "LaunchAdditions", "Contribution",
    "AdditionsRequest", "McpServer", "Session", "Delivery", "Watch", "StopHandler", "TurnsError", "VersionError",
    *_RESULT_EXPORTS,
    "FORK_OF_ENV",
    "REPORT_ENV",
    "Duty", "COMMANDS_ENV", "STALE_AFTER_S", "Guard", "ToolCall", "Prompt", "Allow",
    "Deny", "TouchedFile", "touched_files", "DIALECTS", "MARK_KINDS", "SCRIPT_SOURCES",
    "connected_tool",
    "read_only_command",
    "read_shell", "shell_scripts", "command_word_index", "ShellText", "ShellCommand",
    "ShellWord", "ShellRedirect", "ShellScript", "ShellMark",
    "shell_paths", "glob_links", "ShellPath", "ShellPaths", "tool_map", "Column",
    "TOOLS_ENV", "REFUSE_ENV", "refuse_entry_problem", "refuse_stamp", "refused_command",
    "RUN_LIMIT_ENV", "run_limit_stamp", "run_limit_reached",
    "run_limit_covers", "report_flight_s",
    "CODEX_HOOK_LIMIT_S",
]


def __getattr__(name: str):
    if name == "codex":
        value = __import__(f"{__name__}.codex", fromlist=[name])
        globals()[name] = value
        return value
    where = _WHERE.get(name)
    if where is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = __import__(f"{__name__}.{where}", fromlist=[name])
    # A name that is its submodule's own name is a host's namespace: the module itself.
    value = module if where == name else getattr(module, name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
