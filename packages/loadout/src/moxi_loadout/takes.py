"""What each harness takes from loadout: one table, a row per harness.

Every part of loadout that loops over harnesses, or asks whether one takes a kind of item
and where it goes, reads `ROWS`. A row says, for each kind, the form the harness reads it
in, which names the converter (`moxi_loadout.convert.CONVERTERS`) or the writer
(`moxi_loadout.entries.WRITERS`) that makes it, and where it stands. What one harness
alone does (OpenCode's order of rules, Claude's and Codex's own `mcp add`) is code beside
its writer, not a cell here.

The folders themselves come from the core's harness rows (`moxi_loadout.harness`), and a
harness of the user's own, with a row in the core's `harnesses` setting and none here,
gets skills and Markdown agent files as they are, and nothing else.

Plain data: this module imports nothing of loadout's.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Kind:
    """How a harness takes one kind of item. `form` names the form it reads, by which the
    converter or writer is found; None means loadout gives it none, and `off` is then why:
    the reason of the row each item of the kind reads `off` with.

    `own_keys` says what an item's table may hold under the harness's name
    (`[permissions.<n>.<harness>]`): None, no such key; empty, any key, which the writer
    reads; else lists by these names and nothing else."""

    form: str | None
    off: str = ""
    own_keys: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Tool:
    """A tool a harness gives an agent, or several that do one thing. `names` are the
    harness's own names for it, and `claude` the tools of Claude's whose work it does
    (`MCP` for every MCP server's tools), none when Claude has no such tool. An agent may
    have it only when its source allows each of those. A name in angle brackets is no tool:
    the harness puts that into the agent's instructions, and no call shows its use.

    `part` marks what does the work of a smaller tool of Claude's that goes with another
    one there. Only a source that denies `claude` is asked about it: a list of allowed
    tools that lacks it isn't.

    `denied_by` is the key that takes it away in an agent file of the harness's; empty when
    nothing in the file does. `hook_names` are the names a hook's matcher finds a call by,
    first the one the hook then reads, none when no call was seen to reach a hook;
    `hook_gap` says what such a hook doesn't get as in Claude, empty when the call arrives
    whole, under Claude's name and with Claude's fields. `shown` is False for a tool the harness's own
    text names and no run has offered."""

    names: tuple[str, ...]
    claude: tuple[str, ...] = ()
    denied_by: str = ""
    hook_names: tuple[str, ...] = ()
    hook_gap: str = ""
    shown: bool = True
    part: bool = False


#: The MCP servers' tools, whatever the server: in `Tool.claude`, and Claude's own pattern.
MCP = "mcp__*"

#: Claude's other names for a tool, each with the one `Tool.claude` has. `PowerShell` is the
#: shell too: no harness here has one for each.
CLAUDE_ALIASES: Mapping[str, str] = {
    "MultiEdit": "Edit",
    "PowerShell": "Bash",
    "Task": "Agent",
    "TaskCreate": "TodoWrite",
    "TaskGet": "TodoWrite",
    "TaskList": "TodoWrite",
    "TaskUpdate": "TodoWrite",
}

#: The values Claude gives an event that a row's `event_values` names, by its hooks reference
#: (code.claude.com/docs/en/hooks) as read on 2026-12-26.
CLAUDE_VALUES: Mapping[str, tuple[str, ...]] = {
    "SessionEnd": ("clear", "resume", "logout", "prompt_input_exit", "other"),
}

#: Claude's tools that no harness here has a tool for, beside those a row's tools name. With
#: those and `CLAUDE_ALIASES` it is every tool of Claude Code's own tools reference
#: (code.claude.com/docs/en/tools-reference) as read on 2026-12-26, and older ones.
CLAUDE_ONLY = frozenset({
    "Artifact",
    "BashOutput",
    "CodeHost",
    "CronCreate",
    "CronDelete",
    "CronList",
    "EndConversation",
    "EnterPlanMode",
    "EnterWorktree",
    "ExitWorktree",
    "KillShell",
    "McpEvents",
    "PushNotification",
    "ReadNotifications",
    "RemoteTrigger",
    "ReportFindings",
    "ScheduleWakeup",
    "SearchSkills",
    "SendFeedback",
    "SendUserFile",
    "ShareOnboardingGuide",
    "SubagentHandback",
    "SuggestSkills",
    "ToolSearch",
    "WaitForMcpServers",
    "Workflow",
    "propose_skills",
})

#: OpenCode's tools, as a run of 1.19.5 listed them; `execute`, `lsp` and `plan_exit` only
#: with its experimental switch on. Its list also has `invalid`, which answers a call of a
#: tool that isn't there. One permission, `edit`, covers all three that change a file.
#: `task` can also send more to an agent it started, and `execute` runs JavaScript that
#: calls tools. Its instructions list the skills only for an agent that has `skill`.
OPENCODE_TOOLS = (
    Tool(("read",), ("Read",), "read"),
    Tool(("read",), ("NotebookRead",), "read", part=True),
    Tool(("glob",), ("Glob",), "glob"),
    Tool(("grep",), ("Grep",), "grep"),
    Tool(("bash",), ("Bash",), "bash"),
    Tool(("edit",), ("Edit",), "edit"),
    Tool(("write",), ("Write",), "edit"),
    Tool(("apply_patch",), ("Edit", "Write"), "edit"),
    Tool(("edit", "write", "apply_patch"), ("NotebookEdit",), "edit", part=True),
    Tool(("task",), ("Agent",), "task"),
    Tool(("task",), ("SendMessage",), "task", part=True),
    Tool(("webfetch",), ("WebFetch",), "webfetch"),
    Tool(("websearch",), ("WebSearch",), "websearch"),
    Tool(("todowrite",), ("TodoWrite",), "todowrite"),
    Tool(("skill",), ("Skill",), "skill"),
    Tool(("<available_skills>",), ("ListSkills",), "skill", part=True),
    Tool(("question",), ("AskUserQuestion",), "question"),
    Tool(("plan_exit",), ("ExitPlanMode",), "plan_exit"),
    Tool(("lsp",), ("LSP",), "lsp"),
    Tool(("execute",), ("REPL",), "execute"),
    Tool(("<server>_<tool>",), (MCP,), "<server>_*"),
)

#: What a hook on an edit doesn't get in Codex as Claude gives it.
_PATCH_GAP = "an edit reaches it as one patch in command, with no file_path"

#: Codex's tools, as runs of 0.172.0 offered them to three models and to a subagent. No
#: key of an agent file takes one away: in those runs a subagent had every tool of its
#: session and the session's own sandbox, whatever its file's `sandbox_mode`,
#: `default_permissions`, `web_search` and `mcp_servers` said. Left out: `tool_search`, which
#: finds the others. Its instructions give each agent the list of skills, which it reads
#: through the shell; its text has the same for plugins and apps, and tools to find and
#: suggest those, which no run without a sign-in was given.
CODEX_TOOLS = (
    Tool(("exec_command", "write_stdin"), ("Bash",), hook_names=("Bash",),
         hook_gap="text typed into a shell that is already running doesn't reach it"),
    Tool(("exec_command", "write_stdin"), ("Monitor",), hook_names=("Bash",), part=True),
    Tool(("exec", "wait"), ("REPL",), part=True),
    Tool(("apply_patch",), ("Edit", "Write"), hook_names=("apply_patch", "Edit", "Write"),
         hook_gap=_PATCH_GAP),
    Tool(("apply_patch",), ("NotebookEdit",), hook_names=("apply_patch", "Edit", "Write"),
         hook_gap=_PATCH_GAP, part=True),
    Tool(("view_image",), ("Read",), hook_names=("view_image",)),
    Tool(("view_image",), ("NotebookRead",), hook_names=("view_image",), part=True),
    Tool(("web_search",), ("WebSearch", "WebFetch")),
    Tool(("spawn_agent", "resume_agent"), ("Agent",), hook_names=("spawn_agent", "Agent"),
         hook_gap="an agent's start reaches it as spawn_agent, with agent_type in place of "
                  "subagent_type"),
    Tool(("send_input", "send_message", "followup_task"), ("SendMessage",), part=True),
    Tool(("list_agents",), ("ListAgents",), part=True),
    Tool(("wait_agent",), ("TaskOutput",), part=True),
    Tool(("close_agent", "interrupt_agent"), ("TaskStop",), part=True),
    Tool(("<skills_instructions>",), ("Skill",)),
    Tool(("<skills_instructions>",), ("ListSkills",), part=True),
    Tool(("<plugins_instructions>",), ("ListPlugins",), shown=False, part=True),
    Tool(("<apps_instructions>",), ("ListConnectors",), shown=False, part=True),
    Tool(("list_available_plugins_to_install",), ("SearchMcpRegistry", "SearchPlugins"),
         shown=False, part=True),
    Tool(("request_plugin_install",), ("SuggestConnectors", "SuggestPluginInstall"),
         shown=False, part=True),
    Tool(("request_user_input",), ("AskUserQuestion",)),
    Tool(("create_goal", "get_goal", "update_goal"), hook_names=("create_goal",)),
    Tool(("image_generation",), shown=False),
    Tool(("mcp__<server>__<tool>",), (MCP,), hook_names=(MCP,)),
    Tool(("list_mcp_resources", "list_mcp_resource_templates"), ("ListMcpResourcesTool",),
         hook_names=("list_mcp_resources",), part=True),
    Tool(("read_mcp_resource",), ("ReadMcpResourceTool",), part=True),
)


@dataclass(frozen=True)
class Borrows:
    """What a harness reads of another's own files by itself. `owner` is that harness and
    `owner_dir` the one place it reads them in, whatever the owner's variable says. `key` is
    the switch that stops it, under `[compat.<owner>]` in its `config.toml`, and `env` the
    variable that wins over the key; `moxi_loadout.borrowed` reads both."""

    owner: str
    owner_dir: str
    key: str
    env: str


@dataclass(frozen=True)
class Takes:
    """One harness's row.

    `settings_name` is the file its hooks and settings go in and `global_name` its
    global text, both in its home (`moxi_loadout.harness.home`). `agent` is how it takes
    an agent file, and `agent_suffix` how that file's name ends there. `hook`,
    `permissions` and `mcp` are how it takes those kinds. `global_form` is how it gets
    the global text: `imports`, a line naming each file, or `block`, the assembled text.

    `place_dirs` names, by kind, the folders under its home that loadout places into by
    itself, for a harness the core's table gives no folder; such a harness is one of
    loadout's whether or not the core's table has a row for it. `source_suffixes` gives,
    by kind, how a project's own item ends when it stands in this harness's project
    folder and loadout reads it there as a source.

    `presence_dirs` names the folders, from its home, that show whether the harness is
    here (`moxi_loadout.presence`): while none holds anything but loadout's own things, it
    gets only the items that name it. None named: it gets every item with no list.

    `tools` is every tool the harness gives an agent, for a harness that gets a file made
    from Claude's, and `by_shell` those of Claude's whose work it does through its shell.

    `events` are the hook events, by Claude's names, that a run has shown to start a hook
    there; none where hooks are Claude's own. `event_values` holds, for an event whose
    matcher is asked of a value, the values shown, where they aren't all of Claude's;
    `hook_limits` the seconds after which it stops an event's hook whatever the item asks.
    `hook_trust` says that it skips a hook until the person has trusted it.

    `borrows` says, by kind, which of another harness's files it reads by itself."""

    name: str
    settings_name: str
    global_name: str
    agent: Kind
    hook: Kind
    permissions: Kind
    mcp: Kind
    agent_suffix: str = ".md"
    global_form: str = "block"
    place_dirs: Mapping[str, str] = field(default_factory=dict)
    source_suffixes: Mapping[str, str] = field(default_factory=dict)
    presence_dirs: tuple[str, ...] = ()
    tools: tuple[Tool, ...] = ()
    by_shell: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    event_values: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    hook_limits: Mapping[str, int] = field(default_factory=dict)
    hook_trust: bool = False
    borrows: Mapping[str, Borrows] = field(default_factory=dict)

    def kind(self, kind: str) -> Kind:
        """How it takes `kind`: `agent`, `hook`, `permissions` or `mcp`."""
        return {"agent": self.agent, "hook": self.hook, "permissions": self.permissions,
                "mcp": self.mcp}[kind]


#: The rows, by name, in the order loadout goes through them.
ROWS: Mapping[str, Takes] = {row.name: row for row in (
    Takes("claude", "settings.json", "CLAUDE.md",
          agent=Kind("as-is"),
          hook=Kind("command-groups"),
          permissions=Kind("claude-lists", own_keys=("allow", "deny", "ask")),
          mcp=Kind("claude-cli"),
          global_form="imports",
          source_suffixes={"skill": "", "agent": ".md"}),
    Takes("codex", "hooks.json", "AGENTS.md",
          agent=Kind("codex-toml", own_keys=()),
          agent_suffix=".toml",
          hook=Kind("command-groups"),
          permissions=Kind("codex-rules", own_keys=()),
          mcp=Kind("codex-cli"),
          source_suffixes={"agent": ".toml"},
          tools=CODEX_TOOLS,
          by_shell=("Read", "Grep", "Glob"),
          events=("PermissionRequest", "PostCompact", "PostToolUse", "PreCompact",
                  "PreToolUse", "SessionEnd", "SessionStart", "Stop", "SubagentStart",
                  "SubagentStop", "UserPromptSubmit"),
          event_values={"SessionEnd": ("other",)},
          hook_limits={"SessionEnd": 3},
          hook_trust=True),
    Takes("opencode", "opencode.json", "AGENTS.md",
          agent=Kind("opencode-markdown", own_keys=()),
          hook=Kind(None, "OpenCode takes no hooks; it extends by plugins"),
          permissions=Kind("opencode-patterns", own_keys=()),
          mcp=Kind("opencode-servers"),
          tools=OPENCODE_TOOLS),
    Takes("pi", "mcp.json", "AGENTS.md",
          agent=Kind(None, "Pi doesn't read loadout agent files"),
          hook=Kind(None, "loadout writes no hooks for Pi"),
          permissions=Kind(None, "loadout writes no permission rules for Pi"),
          mcp=Kind("pi-servers"),
          place_dirs={"skill": "skills"},
          presence_dirs=(".",)),
    Takes("grok", "config.toml", "AGENTS.md",
          agent=Kind(None, "loadout doesn't place agent files for Grok yet"),
          hook=Kind(None, "loadout doesn't place hooks for Grok yet"),
          permissions=Kind(None, "loadout doesn't write permission rules for Grok yet"),
          mcp=Kind(None, "loadout doesn't write MCP servers for Grok yet"),
          place_dirs={"skill": "skills", "agent": "agents"},
          presence_dirs=(".",),
          borrows={"hook": Borrows("claude", "~/.claude", "hooks",
                                   "GROK_CLAUDE_HOOKS_ENABLED")}),
)}

#: The harness a `.toml` agent source is placed for, the only one that reads one.
TOML_HARNESS = next(row.name for row in ROWS.values()
                    if row.source_suffixes.get("agent") == ".toml")


def names(table: Iterable[str]) -> list[str]:
    """The harnesses a run goes through: the core's harness `table`, in its order, then
    each one here that loadout places for by itself and `table` leaves out."""
    out = list(table)
    return out + [row.name for row in ROWS.values() if row.place_dirs and row.name not in out]


def with_own_keys(kind: str) -> list[str]:
    """The harnesses an item of `kind` may have a table of its own for, in `ROWS`' order."""
    return [row.name for row in ROWS.values() if row.kind(kind).own_keys is not None]


__all__ = ["CLAUDE_ALIASES", "CLAUDE_ONLY", "CLAUDE_VALUES", "MCP", "Borrows", "Kind", "Tool", "Takes",
           "ROWS", "TOML_HARNESS", "names", "with_own_keys"]
