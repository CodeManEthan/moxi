"""The announcement of Moxi's turns module, which moxi.modules reads.

turns is a library with no user command: other modules call `moxi_turns`, and the
internal entry points the harness adapters add are spawned, never typed. Its checks run
in `moxi doctor` (`DOCTOR`); it has no daemon, so no `HEALTH`. With the `ui`
extra it has a page in the browser UI shell: the live list of the sessions it can reach,
read-only.
"""

#: Interface 3 adds the fork-parent stamp; interface 4 adds the Codex and OpenCode
#: agent-shell command lookups used by wrappers that must compare a bare command;
#: interface 5 adds the run limit's hand-off file in its stamp, `run_limit_reached` and
#: `run_limit_covers`; interface 6 adds `adapter_capabilities`; interface 7 adds
#: `acp_profile` and `acp_command`, the ACP host's profile and command as it reads them;
#: interface 8 adds `restart_limit` on `Session.steer`, `Delivery.limit_restarted` and
#: `Session.renew_life`; interface 9 adds the shell-path reader, `shell_paths` and
#: `glob_links`, `acp_call_guards`, the call-step guards an ACP host would load for a
#: harness, and the profile's `prompts_off_proved` and `no_ask_modes`; interface 10 adds
#: `OLD_CODE_LINE_ENV`, the per-launch line turns gives a session's main agent once its
#: process holds old Moxi code; interface 11 adds `cloud_guards`, what the guards that are
#: on need in a Claude Code cloud session, and `cloud_hook`, whether they decide in this
#: one.
#: Interface 13 adds `Session.window`, whether a person is at the session's prompt as its
#: harness said, and `Session.guards`, the ids of the guards the session runs now.
#: Interface 14 adds `PutIn.sessions`, how many sessions a terminal host's terminal holds
#: open, said by `Session.put_in` with no text.
#: Interface 15 adds `START_TEXT_OFF_ENV`, the per-launch list of start-list entries whose
#: text a session goes without, its reader `start_text_off`, and `start_plan`'s `off`.
#: Interface 16 adds the start count: `start_parts`, which asks the packages' start
#: previews (`PreviewRequest`, `StartPart`, `StartParts`), `start_cost`, which counts them
#: (`StartCost`, `StartCostRow`), and `rounded_tokens`.
#: Interface 17 adds `StartCost.own_files`, the instruction files of the person's own a
#: tool reads at each start (`OwnFiles`, an `OwnFile` each), outside the count's total; and
#: `codex_hook_trust`, whether Codex runs one hook of the user's.
#: Interface 18 takes the harness in `rounded_tokens` and uses it for the start estimate.
#: Interface 19 adds `Guard.cloud_carried`: False keeps a guard out of a Claude Code
#: cloud session altogether.
#: Interface 20 adds `Line`, a `start` row's answer for its package's line in the block of
#: package lines, the row option `listed_only`, the constant line a package announces as
#: `START_LINE`, and the setting `start.left_out`, whose names `start_text_off` gives too.
#: Interface 21 adds `PartedText`, a `start` row's plain text with a piece for each of
#: other packages, which turns takes out once that package's line stands in the block.
#: Interface 22 adds `Session.relaunch_ask`, the person's standing relaunch request.
#: Interface 23 adds `moxi.turns.typed_commands` for Claude Code's terminal.
INTERFACES = frozenset({
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    10,
    11,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    20,
    21,
    22,
    23,
})
API = "moxi_turns"
CLI = "moxi_turns.cli:main"
SUMMARY = ("Drive a coding-agent session's turns: deliver, steer, compact and read a turn "
           "on any harness.")
SHORT_SUMMARY = "drives a session's turns on any harness"
OPTIONAL = {
    "codex": "launch Codex sessions through a supervised app-server host",
    "ui": "The live sessions panel in the browser UI shell: every session turns can reach, "
          "its turn, its agents and its trouble, read-only.",
}
GATED = {"moxi-turns-ping": "codex", "moxi-turns-codex-host": "codex"}
INTERNAL_ENV = {
    "MOXI_TURNS_COMMANDS": "a launcher's grant of session commands (clear, exit, compact) "
                           "to the one launch it stamps, bound to the launch's session id "
                           "when it names one",
    "MOXI_TURNS_ENDPOINT": "the absolute endpoint command a Claude or Pi launch names "
                           "for turns' runner plugin or Pi extension to spawn",
    "MOXI_TURNS_FORK_OF": "the parent session id a launcher stamps for one fork launch",
    "MOXI_TURNS_GUARDS_SEEN": "the path of the record of the last guard table a Claude "
                              "or Pi launch names for turns' runner plugin or Pi "
                              "extension to read",
    "MOXI_TURNS_OLD_CODE_LINE": "a launcher's line for one launch, which turns gives the "
                                "session's main agent once its process holds old Moxi "
                                "code",
    "MOXI_TURNS_START_TEXT_OFF": "a launcher's list of the start-list entries whose text "
                                 "one launch goes without, which turns drops at each "
                                 "start of that session",
    "MOXI_TURNS_TOOLS": "a launcher's tool list for one launch, which turns' tool-list "
                        "guard enforces in that session",
    "MOXI_TURNS_RUN_LIMIT": "a launcher's seconds and tool-call limits for each turn, "
                            "which turns' run-limit guard enforces in that session",
    "MOXI_TURNS_REPORT": "a launcher's report duty for one child launch, which the "
                         "child's endpoint checks at its Stop",
    "MOXI_TURNS_CODEX_HOST": "the hook address (a socket, or a pipe on Windows) a Codex "
                             "host sets on its app-server, where "
                             "turns' user-level Codex guards hook asks whether the host "
                             "judges a call",
    "MOXI_TURNS_CODEX_ACP_HOST": "the hook server's name the ACP host sets for a Codex "
                                 "launch, where the same hook asks the same",
    "MOXI_TURNS_CODEX_WINDOW_CLEAR_FILE": "the seat instructions a Codex host gives "
                                         "at a window clear",
    "MOXI_TURNS_GROK_HOST": "the mark the ACP host sets on a Grok launch, so turns' "
                            "user-level Grok guards hook lets a call run unless a guard's "
                            "own judge refuses it",
    "MOXI_TURNS_CLAUDE_HOST": "the pid a headless Claude host sets in each run's "
                              "environment, so the endpoint turns' runner spawns in the "
                              "run serves the guards alone",
    "MOXI_TURNS_PI_COMPACTION": "a launcher's compaction setting for one Pi launch, which "
                                "turns' Pi extension reads to cancel Pi's automatic "
                                "compaction",
    "MOXI_TURNS_PI_MCP": "the MCP servers one Pi launch adds, each by its URL and the name "
                         "of its token's variable, which turns' Pi extension registers "
                         "with Pi",
    "MOXI_TURNS_REFUSE": "the calls a parent session reserves for its running children, "
                         "which turns' tool-list guard refuses there",
}
#: Per-launch stamps turns' launch additions render, so a launcher scrubs them from what
#: it inherits and stamps its own. turns also reads them, so they stay in INTERNAL_ENV.
SESSION_ENV = {
    "MOXI_TURNS_CODEX_ACP_HOST": "the hook server of one Codex launch over ACP, stamped per "
                                 "launch",
    "MOXI_TURNS_CODEX_WINDOW_CLEAR_FILE": "the seat instructions file of one windowed "
                                         "launch, stamped per launch",
    "MOXI_TURNS_COMMANDS": "the session commands one launch grants, stamped per launch "
                           "and bound to its session id when it names one",
    "MOXI_TURNS_ENDPOINT": "the endpoint command one Claude or Pi launch names, stamped "
                           "per launch",
    "MOXI_TURNS_FORK_OF": "the parent session id one fork launch copies, stamped per "
                          "launch",
    "MOXI_TURNS_GUARDS_SEEN": "the record of the last guard table one Claude or Pi "
                              "launch names, stamped per launch",
    "MOXI_TURNS_GROK_HOST": "the mark of one Grok launch over ACP, set per launch",
    "MOXI_TURNS_OLD_CODE_LINE": "the line one launch asks turns to give its main agent "
                                "once the session holds old Moxi code, stamped per launch",
    "MOXI_TURNS_PI_MCP": "the MCP servers one Pi launch adds, stamped per launch",
    "MOXI_TURNS_REFUSE": "the calls one launch reserves for its children, stamped per "
                         "launch",
    "MOXI_TURNS_START_TEXT_OFF": "the start-list entries whose text one launch goes "
                                 "without, stamped per launch",
    "MOXI_TURNS_TOOLS": "the tool list one launch is limited to, stamped per launch",
    "MOXI_TURNS_RUN_LIMIT": "the seconds and tool calls each turn is limited to, stamped "
                            "per launch",
    "MOXI_TURNS_REPORT": "the report one child launch owes the session that fired it, "
                         "stamped per launch",
}
SETTINGS = "settings.toml"
#: The guard switches the installer settles and lists without asking.
QUESTIONS = {
    "guards.removal": "the removal guard (refuse a shell command with a cd, an rm and a "
                      "*, in Claude Code, Codex and OpenCode sessions alike; while it is "
                      "on, a Codex Moxi started can't open a plain shell, and programs "
                      "that need a terminal still open in one)",
    "kill_guard.enabled": "the kill guard (stop agents from ending the session manager, "
                          "the login, another session or a process they did not start)",
    "guards.no_nested_agents": "the no-nested-agents guard (stop subagents from starting "
                               "subagents of their own)",
    "guards.question_mode": "question mode (let agents ask you questions only in a turn "
                            "where you typed something about a question)",
}
#: The guard a new install turns on when no choice is already set.
QUESTIONS_YES = ("guards.removal",)
#: Places Claude Code's plugins, turns' guards hook in the user's Codex config, and turns'
#: guards plugin in the user's OpenCode plugin folder, each only where that harness is
#: installed.
SETUP = "moxi_turns.harness_setup:setup"
#: Takes the Codex guards hook and the OpenCode guards plugin out, installed or not, then
#: removes the Claude Code marketplace SETUP added from turns' placed copy, and the copy.
TEARDOWN = "moxi_turns.harness_setup:teardown"
#: The harnesses with turns' hooks in place.
CHOICES = "moxi_turns.install_choices:lines"
SEGMENT = None
#: turns' page server, which the browser UI shell starts. Nothing here imports it.
PAGE = "moxi_turns.page:PAGE"
#: What turns offers the browser UI shell. `page` is its panel; where sessions is installed
#: its page shows the running sessions with turns' live state, so the panel leaves the band;
#: its address still opens it. `project-facts`, which draws nothing, tells the Projects page
#: which sessions are in a turn, by session, so that page can say which running lines work.
#: `session-facts`, which draws nothing either, tells Home whether each session turns can
#: read is working or idle, by session claim, for the rows that draw sessions.
COMPONENTS = {
    "asks": {"script": "asks.js", "title": "Live sessions",
             "doc": "The sessions that wait on you, each with what it asks and since when, "
                    "for Home",
             "contract": 1, "place": "block", "home": True, "home_as": "row",
             "about": "session", "order": 90},
    "page": {"script": "page.js", "title": "Live sessions", "contract": 1, "place": "page",
             "group": "daily", "order": 25, "band_unless": ["sessions"],
             "doc": "Every running session turns can reach: its turn, its agents and its "
                    "trouble, read-only"},
    "project-facts": {"script": "project-facts.js", "title": "Live sessions",
                      "doc": "Which sessions turns can read are in a turn now, by session, "
                             "for the Projects page",
                      "contract": 1, "place": "inline",
                      "attributes": {"projects": {"type": "string",
                                                  "doc": "the projects the page holds, JSON"},
                                     "open": {"type": "string",
                                              "doc": "the key of the opened project"}}},
    "session-facts": {"script": "session-facts.js", "title": "Live sessions",
                      "doc": "Whether each session turns can read is working or idle, by "
                             "session, for Home",
                      "contract": 1, "place": "block", "home": True, "home_as": "facts",
                      "about": "session", "order": 20},
}
DOCTOR = "moxi_turns.doctor:check"
#: A hook may cost the agent at most twice the floor, `python -I -c pass`.
BUDGETS = {"hook_ms": 2.0}
STORES = {
    "claude-settings": {"root": "state", "path": "claude-settings", "kind": "dir",
                        "private": True, "retention": "keep", "rebuildable": False,
                        "lazy": True},
    "cloud-seal": {"root": "state", "path": "cloud-seal.json", "kind": "file",
                   "private": True, "retention": "keep", "rebuildable": False,
                   "lazy": True},
    "commands": {"root": "state", "path": "commands", "kind": "dir", "private": True,
                 "retention": "14d", "rebuildable": False, "lazy": True},
    "hook-times": {"root": "state", "path": "hook-times.jsonl", "kind": "jsonl",
                   "retention": "7d", "rebuildable": True, "lazy": True},
    "hook-results": {"root": "state", "path": "hook-results", "kind": "dir",
                     "private": True, "retention": "128M", "rebuildable": False,
                     "lazy": True},
    "relaunch-asks": {"root": "state", "path": "relaunch-asks", "kind": "dir",
                      "private": True, "retention": "1d", "rebuildable": False,
                      "lazy": True},
    "run-limit": {"root": "state", "path": "run-limit", "kind": "dir",
                  "retention": "30d", "rebuildable": False, "lazy": True},
    "reports": {"root": "state", "path": "reports.jsonl", "kind": "jsonl",
                "retention": "30d", "rebuildable": False, "lazy": True},
    "guards-seen": {"root": "state", "path": "guards-seen.json", "kind": "file",
                    "retention": "keep", "rebuildable": True, "lazy": True},
    "start-sizes": {"root": "state", "path": "start-sizes.json", "kind": "file",
                    "retention": "keep", "rebuildable": True, "lazy": True},
    "codex-terminal-shells": {"root": "state", "path": "codex-terminal-shells.json",
                              "kind": "file", "retention": "keep", "rebuildable": False,
                              "lazy": True},
}
