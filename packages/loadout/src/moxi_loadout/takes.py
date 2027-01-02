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

Grok's hook calls are separate from its agent tools, since its hook payload changes
with the tool set.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from moxi_loadout import antigravity_calls, grok_calls, muse_calls, pi_calls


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
    nothing in the file does. `allowed_by` is the name that gives it in such a file's list
    of allowed tools, for a harness that has one; empty when none does there, since no list
    gives it or the harness doesn't know its name in one. `main_only` marks a tool that a
    subagent never gets, whatever its file says. `hook_names` are the names a hook's matcher finds a call by,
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
    allowed_by: str = ""
    main_only: bool = False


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
    "Notification": ("auth_success", "elicitation_dialog", "idle_prompt", "permission_prompt"),
    "PostCompact": ("auto", "manual"),
    "PreCompact": ("auto", "manual"),
    "SessionEnd": ("clear", "resume", "logout", "prompt_input_exit", "other"),
    "SessionStart": ("startup", "resume", "clear", "compact", "fork"),
}

#: Claude's tools that no harness here has a tool for, beside those a row's tools name. With
#: those and `CLAUDE_ALIASES` it is every tool of Claude Code's own tools reference
#: (code.claude.com/docs/en/tools-reference) as read on 2026-12-26, and older ones.
CLAUDE_ONLY = frozenset({
    "Artifact",
    "CodeHost",
    "EndConversation",
    "EnterWorktree",
    "ExitWorktree",
    "McpEvents",
    "PushNotification",
    "ReadNotifications",
    "RemoteTrigger",
    "ReportFindings",
    "ScheduleWakeup",
    "SearchSkills",
    "SendUserFile",
    "ShareOnboardingGuide",
    "SubagentHandback",
    "SuggestSkills",
    "ToolSearch",
    "WaitForMcpServers",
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

#: Grok's tools, as runs of 1.0.116 gave them to a subagent and to a main session. Its files
#: spell the shell one way in `tools` and another in `disallowedTools`, and one name in
#: `tools` that it doesn't know gives the agent every tool, so `allowed_by` holds only names
#: a run has shown it to take. Without a `tools` list, the tools that follow a command come
#: and go with the shell.
#: `search_tool` and `use_tool` find and call every MCP tool, and reach an agent whatever its
#: `tools` says. A subagent isn't told of the skills.
GROK_TOOLS = (
    Tool(("read_file",), ("Read",), "read_file", ("read_file", "Read"),
         allowed_by="read_file"),
    Tool(("read_file",), ("NotebookRead",), "read_file", ("read_file", "Read"), part=True,
         allowed_by="read_file"),
    Tool(("grep",), ("Grep",), "grep", ("grep", "Grep"), allowed_by="grep"),
    Tool(("list_dir",), ("Glob",), "list_dir", ("list_dir", "Glob"), allowed_by="list_dir"),
    Tool(("search_replace",), ("Edit",), "search_replace",
         ("search_replace", "Edit", "MultiEdit", "NotebookEdit", "Write"),
         allowed_by="search_replace"),
    Tool(("search_replace",), ("NotebookEdit",), "search_replace",
         ("search_replace", "NotebookEdit"), part=True, allowed_by="search_replace"),
    Tool(("write",), ("Write",), "write", ("write", "Write"), allowed_by="write"),
    Tool(("run_terminal_command",), ("Bash",), "run_terminal_command",
         ("run_terminal_command", "Bash"), allowed_by="run_terminal_cmd"),
    Tool(("get_command_or_subagent_output", "wait_commands_or_subagents"),
         ("BashOutput", "TaskOutput"), "run_terminal_command", part=True),
    Tool(("kill_command_or_subagent",), ("KillShell", "TaskStop"), "run_terminal_command",
         part=True),
    Tool(("monitor",), ("Bash", "Monitor"), "monitor", ("monitor",), allowed_by="monitor"),
    Tool(("todo_write",), ("TodoWrite",), "todo_write", ("todo_write", "TodoWrite"),
         allowed_by="todo_write"),
    Tool(("web_search",), ("WebSearch",), "web_search", ("web_search", "WebSearch"),
         allowed_by="web_search"),
    Tool(("web_fetch",), ("WebFetch",), "web_fetch", ("web_fetch", "WebFetch"),
         allowed_by="web_fetch"),
    Tool(("lsp",), ("LSP",), "lsp", ("lsp", "LSP"), allowed_by="lsp"),
    Tool(("scheduler_create",), ("CronCreate",), "scheduler_create", ("scheduler_create",)),
    Tool(("scheduler_delete",), ("CronDelete",), "scheduler_delete", ("scheduler_delete",)),
    Tool(("scheduler_list",), ("CronList",), "scheduler_list", ("scheduler_list",)),
    Tool(("image_gen",), denied_by="image_gen"),
    Tool(("image_edit",), denied_by="image_edit"),
    Tool(("image_to_video",), denied_by="image_to_video"),
    Tool(("reference_to_video",), denied_by="reference_to_video"),
    Tool(("spawn_subagent",), ("Agent",), "spawn_subagent", main_only=True),
    Tool(("ask_user_question",), ("AskUserQuestion",), "ask_user_question", main_only=True),
    Tool(("enter_plan_mode",), ("EnterPlanMode",), "enter_plan_mode", main_only=True),
    Tool(("exit_plan_mode",), ("ExitPlanMode",), "exit_plan_mode", main_only=True),
    Tool(("workflow",), ("Workflow",), "workflow", main_only=True),
    Tool(("send_feedback",), ("SendFeedback",), "send_feedback", main_only=True),
    Tool(("search_tool",), (MCP,), "search_tool", allowed_by="search_tool"),
    Tool(("use_tool",), (MCP,), "use_tool", (MCP,), allowed_by="use_tool"),
)

#: The shell tools Muse's agent file accepts on each system.
MUSE_SHELL = {
    "posix": ("bash", "bash_input", "monitor"),
    "win32": ("powershell", "powershell_input", "monitor"),
}
_MUSE_SHELL_NAMES = tuple(dict.fromkeys(MUSE_SHELL["posix"] + MUSE_SHELL["win32"]))

#: Muse's child tools. The shell names are selected for the system at conversion time.
MUSE_TOOLS = (
    Tool(("add_memory",), allowed_by="add_memory"),
    Tool(_MUSE_SHELL_NAMES, ("Bash",), allowed_by="bash"),
    Tool(_MUSE_SHELL_NAMES, ("BashOutput", "KillShell", "Monitor"), part=True, allowed_by="bash"),
    Tool(("edit_file",), ("Edit",), allowed_by="edit_file"),
    Tool(("edit_memory",), allowed_by="edit_memory"),
    Tool(("mcp__<server>__<tool>",), (MCP,)),
    Tool(("read_file",), ("Read",), allowed_by="read_file"),
    Tool(("read_memory",), allowed_by="read_memory"),
    Tool(("read_skill",), ("Skill",), allowed_by="read_skill"),
    Tool(("search",), ("Glob", "Grep"), allowed_by="search"),
    Tool(("subagent_cancel",), ("TaskStop",)),
    Tool(("subagent_read_result", "subagent_status", "subagent_wait"), ("TaskOutput",)),
    Tool(("subagent_send_message",), ("SendMessage",)),
    Tool(("subagent_spawn",), ("Agent",)),
    Tool(("web_fetch",), ("WebFetch",), allowed_by="web_fetch"),
    Tool(("web_search",), ("WebSearch",), allowed_by="web_search"),
    Tool(("work_status",)),
    Tool(("write_file",), ("Write",), allowed_by="write_file"),
)

#: Antigravity's tools, as a run of its CLI 1.6.7 gave them to an agent. `allowed_by` holds
#: the names an agent file's `tools` takes and that reached the agent; any other name there
#: fails the agent's start (`call_mcp_tool`, `list_resources`, `read_resource`, `swarm`) or
#: is dropped (`update_steps`, `ask_question`). It adds `manage_task` and `send_message` to
#: every agent, and the MCP tools where a server is set up. `manage_task` can type into a
#: shell that is running.
ANTIGRAVITY_TOOLS = (
    Tool(("read_file",), ("Read", "Glob", "Grep"), allowed_by="read_file", hook_names=("Read", "read_file")),
    Tool(("run_command",), ("Bash",), allowed_by="run_command", hook_names=("Bash", "run_command")),
    Tool(("manage_task",), allowed_by="manage_task", hook_names=("manage_task",)),
    Tool(("write_file",), ("Write",), allowed_by="write_file", hook_names=("Write", "write_file")),
    Tool(("edit_file",), ("Edit",), allowed_by="edit_file", hook_names=("Edit", "edit_file")),
    Tool(("search_web",), ("WebSearch", "WebFetch"), allowed_by="search_web",
         hook_names=("WebSearch", "search_web")),
    Tool(("send_message",), ("SendMessage",), allowed_by="send_message",
         hook_names=("SendMessage", "send_message")),
    Tool(("schedule",), allowed_by="schedule", hook_names=("schedule",)),
    Tool(("invoke_subagent",), ("Agent",), allowed_by="invoke_subagent",
         hook_names=("Agent", "invoke_subagent")),
    Tool(("define_subagent",), allowed_by="define_subagent", hook_names=("define_subagent",)),
    Tool(("manage_subagents",), allowed_by="manage_subagents", hook_names=("manage_subagents",)),
    Tool(("run_workflow",), allowed_by="run_workflow", hook_names=("run_workflow",)),
    Tool(("generate_image",), allowed_by="generate_image", hook_names=("generate_image",)),
    Tool(("call_mcp_tool",), (MCP,), hook_names=(MCP, "call_mcp_tool")),
    Tool(("list_resources", "read_resource"), ("ListMcpResourcesTool", "ReadMcpResourceTool"),
         hook_names=("ListMcpResourcesTool", "list_resources", "ReadMcpResourceTool", "read_resource")),
    Tool(("update_steps",), hook_names=("update_steps",)),
    Tool(("ask_question",), ("AskUserQuestion",), main_only=True,
         hook_names=("AskUserQuestion", "ask_question")),
    Tool(("swarm",), main_only=True, hook_names=("swarm",)),
)

#: Claude tool names that Grok 1.0.116 accepted in raw agent files without lifting
#: the allowlist, in headless turns on Linux and macOS. Named agents and MCP tools
#: can also appear in the list. NotebookEdit broadens the allowed edit.
GROK_RAW_AGENT_TOOLS = frozenset({
    "Bash",
    "Edit",
    "Glob",
    "Grep",
    "PowerShell",
    "Read",
    "Skill",
    "TodoWrite",
    "ToolSearch",
    "WebFetch",
    "WebSearch",
    "Write",
})


@dataclass(frozen=True)
class Borrows:
    """A file or folder read independently of Loadout. A path starting with `~/` is
    relative to the account home. Other paths are relative to the project. `owner`
    is empty for a shared location. `evidence` names what established the read and
    the version checked. `compat_key` is a Grok key under `[compat.<owner>]`, with
    the variable in `env_switches` taking precedence. OpenCode's switches are
    independent opt-outs. `context_key` is a Muse key under `context` in its
    settings. `hint` names an item-level switch or import setting."""

    path: str
    evidence: str
    owner: str = ""
    compat_key: str = ""
    env_switches: tuple[str, ...] = ()
    imported_stops: bool = False
    hint: str = ""
    context_key: str = ""


_CODEX_SKILL_HINT = "set enabled = false for the skill in [[skills.config]] in Codex's config.toml"
_GROK_IMPORT_HINT = "set imported = true under [claude_compat] in Grok's config.toml"
_OPENCODE_EXTERNAL_SKILLS_ENV = "OPENCODE_DISABLE_EXTERNAL_SKILLS"
_OPENCODE_CLAUDE_SKILL_SWITCHES = (
    "OPENCODE_DISABLE_CLAUDE_CODE",
    "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS",
    _OPENCODE_EXTERNAL_SKILLS_ENV,
)


def _grok(path: str, evidence: str, *, owner: str = "claude", key: str = "",
          imported_stops: bool = False, hint: str = "") -> Borrows:
    switches = (f"GROK_{owner.upper()}_{key.upper()}_ENABLED",) if key else ()
    return Borrows(path, f"Grok 1.0.116 {evidence}", owner, key, switches,
                   imported_stops=imported_stops, hint=hint)


_GROK_BORROWS: Mapping[str, tuple[Borrows, ...]] = {
    "agent": (
        _grok("~/.claude/agents", "run"),
        _grok(".claude/agents", "run"),
    ),
    "global": (
        _grok("~/.claude/CLAUDE.md", "run", key="agents"),
        _grok(".claude/CLAUDE.md", "run", key="agents"),
        _grok("~/.claude/rules", "run", key="rules"),
        _grok(".claude/rules", "docs", key="rules"),
        _grok("~/.cursor", "docs", owner="cursor", key="agents"),
        _grok("~/.cursor/rules", "docs", owner="cursor", key="rules"),
        _grok(".cursor/rules", "docs", owner="cursor", key="rules"),
        _grok(".cursorrules", "docs", owner="cursor", key="rules"),
    ),
    "hook": (
        _grok("~/.claude/settings.json", "run", key="hooks", imported_stops=True),
        _grok("~/.claude/settings.local.json", "docs", key="hooks", imported_stops=True),
        _grok(".claude/settings.json", "docs", key="hooks", imported_stops=True),
        _grok(".claude/settings.local.json", "docs", key="hooks", imported_stops=True),
        _grok("~/.cursor/hooks.json", "docs", owner="cursor", key="hooks"),
        _grok(".cursor/hooks.json", "docs", owner="cursor", key="hooks"),
    ),
    "mcp": (
        _grok("~/.claude.json", "run", key="mcps", imported_stops=True),
        _grok(".mcp.json", "run", imported_stops=True, hint=_GROK_IMPORT_HINT),
        _grok("~/.cursor/mcp.json", "docs", owner="cursor", key="mcps"),
        _grok(".cursor/mcp.json", "docs", owner="cursor", key="mcps"),
    ),
    "permissions": (
        _grok("~/.claude/settings.json", "run", hint=_GROK_IMPORT_HINT),
        _grok("~/.claude/settings.local.json", "docs", hint=_GROK_IMPORT_HINT),
        _grok(".claude/settings.json", "docs", hint=_GROK_IMPORT_HINT),
        _grok(".claude/settings.local.json", "docs", hint=_GROK_IMPORT_HINT),
    ),
    "skill": (
        # After its own skills, Grok takes the first enabled location with the name.
        _grok("~/.agents/skills", "run", owner=""),
        _grok(".agents/skills", "run", owner=""),
        _grok("~/.claude/skills", "run", key="skills"),
        _grok(".claude/skills", "run", key="skills"),
        _grok("~/.cursor/skills", "docs", owner="cursor", key="skills"),
        _grok(".cursor/skills", "docs", owner="cursor", key="skills"),
    ),
}

_MUSE_RUN = "Muse Code 1.5.5 run"
#: How a place in a row (`Takes.kind_files`, `Takes.presence_dirs`) that is under the
#: harness's own folder (`moxi.harnesses.own_dir`) starts, where that isn't its home.
OWN_DIR = "<own>/"
PROJECT_SHARED_SKILLS = ".agents/skills"
_MUSE_BORROWS: Mapping[str, tuple[Borrows, ...]] = {
    "global": (
        Borrows("~/.claude/CLAUDE.md", _MUSE_RUN, "claude",
                context_key="foreign_personal_rules"),
        Borrows("~/.codex/AGENTS.md", _MUSE_RUN, "codex",
                context_key="foreign_personal_rules"),
    ),
    "skill": (
        Borrows("~/.agents/skills", _MUSE_RUN),
        Borrows("~/.claude/skills", _MUSE_RUN, "claude", context_key="foreign_personal_skills"),
        Borrows("~/.codex/skills", _MUSE_RUN, "codex", context_key="foreign_personal_skills"),
        Borrows(PROJECT_SHARED_SKILLS, _MUSE_RUN),
        Borrows(".codex/skills", _MUSE_RUN, "codex"),
        Borrows(".claude/skills", _MUSE_RUN, "claude"),
    ),
}


_AGY_RUN = "Antigravity CLI 1.6.4 run"
_ANTIGRAVITY_BORROWS: Mapping[str, tuple[Borrows, ...]] = {
    "skill": (
        Borrows("~/.gemini/skills", _AGY_RUN),
        Borrows(PROJECT_SHARED_SKILLS, _AGY_RUN),
        Borrows("~/.agents/skills", _AGY_RUN),
    ),
}
#: The folders under the home where a skill of Antigravity's own wins over one of the same
#: name in its config folder, in the order it reads them: its program's own folder, then
#: the one Gemini CLI shares with it.
ANTIGRAVITY_FIRST_SKILLS = (f"{OWN_DIR}skills", "~/.gemini/skills")


@dataclass(frozen=True)
class Takes:
    """One harness's row.

    `settings_name` is the file its hooks and settings go in and `global_name` its
    global text, both in its home (`moxi_loadout.harness.home`). `kind_files` gives, by
    kind (`hook`, `permissions`, `mcp`), a file of its own for a kind where the harness
    keeps that kind elsewhere; a place starting with `OWN_DIR` is under the harness's own
    folder, any other under its home. A kind it doesn't name goes in `settings_name`. `agent` is how it takes
    an agent file, and `agent_suffix` how that file's name ends there. `hook`,
    `permissions` and `mcp` are how it takes those kinds. `global_form` is how it gets
    the global text: `imports`, a line naming each file, or `block`, the assembled text.

    `place_dirs` names, by kind, the folders under its home that loadout places into by
    itself, for a harness the core's table gives no folder; such a harness is one of
    loadout's whether or not the core's table has a row for it. `source_suffixes` gives,
    by kind, how a project's own item ends when it stands in this harness's project
    folder and loadout reads it there as a source. `scan_strays` includes the adapter's
    own user and project folders in the stray scan.

    `presence_dirs` names the folders, from its home, that show whether the harness is
    here (`moxi_loadout.presence`): while none holds anything but loadout's own things, it
    gets only the items that name it. None named: it gets every item with no list.
    `hide_absent_forms` hides the item's pane for an absent harness with no row for it.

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
    scan_strays: bool = False
    source_suffixes: Mapping[str, str] = field(default_factory=dict)
    presence_dirs: tuple[str, ...] = ()
    hide_absent_forms: bool = False
    tools: tuple[Tool, ...] = ()
    by_shell: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    event_values: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    hook_limits: Mapping[str, int] = field(default_factory=dict)
    hook_trust: bool = False
    borrows: Mapping[str, tuple[Borrows, ...]] = field(default_factory=dict)
    kind_files: Mapping[str, str] = field(default_factory=dict)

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
          hook_trust=True,
          borrows={"skill": (
              Borrows("~/.agents/skills", "Codex 0.172.0 source", hint=_CODEX_SKILL_HINT),
              Borrows(".agents/skills", "Codex run and 0.172.0 source", hint=_CODEX_SKILL_HINT),
          )}),
    Takes("opencode", "opencode.json", "AGENTS.md",
          agent=Kind("opencode-markdown", own_keys=()),
          hook=Kind(None, "OpenCode takes no hooks; it extends by plugins"),
          permissions=Kind("opencode-patterns", own_keys=()),
          mcp=Kind("opencode-servers"),
          tools=OPENCODE_TOOLS,
          borrows={
              "global": (Borrows("~/.claude/CLAUDE.md", "OpenCode 1.19.5 source", "claude",
                                 env_switches=("OPENCODE_DISABLE_CLAUDE_CODE",
                                               "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT")),),
              "skill": (
                  Borrows("~/.agents/skills", "OpenCode 1.19.5 source",
                          env_switches=(_OPENCODE_EXTERNAL_SKILLS_ENV,)),
                  Borrows(".agents/skills", "OpenCode 1.19.5 source",
                          env_switches=(_OPENCODE_EXTERNAL_SKILLS_ENV,)),
                  Borrows("~/.claude/skills", "OpenCode 1.19.5 source", "claude",
                          env_switches=_OPENCODE_CLAUDE_SKILL_SWITCHES),
                  Borrows(".claude/skills", "OpenCode 1.19.5 source", "claude",
                          env_switches=_OPENCODE_CLAUDE_SKILL_SWITCHES),
              ),
          }),
    Takes("pi", "mcp.json", "AGENTS.md",
          agent=Kind(None, "Pi doesn't read loadout agent files"),
          hook=Kind("pi-hooks"),
          permissions=Kind("pi-rules"),
          mcp=Kind("pi-servers"),
          place_dirs={"skill": "skills"},
          presence_dirs=(".",),
          events=tuple(pi_calls.EVENTS),
          event_values=pi_calls.EVENT_VALUES,
          borrows={"skill": (
              Borrows("~/.agents/skills", "Pi 1.10.0 docs", hint="start Pi with --no-skills"),
              Borrows(".agents/skills", "Pi 1.10.0 docs", hint="start Pi with --no-skills"),
          )}),
    Takes("grok", "config.toml", "AGENTS.md",
          agent=Kind("grok-markdown", own_keys=()),
          hook=Kind("grok-hooks"),
          permissions=Kind("grok-lists", own_keys=("allow", "deny", "ask")),
          mcp=Kind("grok-servers"),
          place_dirs={"skill": "skills", "agent": "agents"},
          scan_strays=True,
          presence_dirs=(".",),
          hide_absent_forms=True,
          tools=GROK_TOOLS,
          events=tuple(grok_calls.EVENTS),
          event_values=grok_calls.EVENT_VALUES,
          borrows=_GROK_BORROWS),
    Takes("muse", "settings.json", "AGENTS.md",
          agent=Kind("muse-markdown", own_keys=()),
          hook=Kind("muse-hooks"),
          permissions=Kind("muse-rules"),
          mcp=Kind("muse-servers", own_keys=()),
          place_dirs={"agent": "agents", "skill": "skills"},
          scan_strays=True,
          presence_dirs=(".",),
          hide_absent_forms=True,
          tools=MUSE_TOOLS,
          events=tuple(muse_calls.EVENTS),
          event_values=muse_calls.EVENT_VALUES,
          borrows=_MUSE_BORROWS),
    Takes("antigravity", "hooks.json", "AGENTS.md",
          agent=Kind("antigravity-markdown", own_keys=()),
          hook=Kind("antigravity-hooks"),
          permissions=Kind("antigravity-rules", own_keys=("allow", "deny", "ask")),
          mcp=Kind("antigravity-servers"),
          place_dirs={"agent": "agents", "skill": "skills"},
          scan_strays=True,
          presence_dirs=(".", OWN_DIR),
          tools=ANTIGRAVITY_TOOLS,
          events=tuple(antigravity_calls.EVENTS),
          hide_absent_forms=True,
          borrows=_ANTIGRAVITY_BORROWS,
          kind_files={"hook": "hooks.json", "mcp": "mcp_config.json",
                      "permissions": f"{OWN_DIR}settings.json"}),
)}

#: The harness a `.toml` agent source is placed for, the only one that reads one.
TOML_HARNESS = next(row.name for row in ROWS.values()
                    if row.source_suffixes.get("agent") == ".toml")

#: Harnesses that substitute the shared skill for their usual project placement.
PROJECT_SHARED_SKILL_ALIASES = frozenset(("antigravity", "codex", "muse"))
#: Harnesses that read a copy here, including ones that keep their own placements.
PROJECT_SHARED_SKILL_READERS = PROJECT_SHARED_SKILL_ALIASES | {
    name for name, row in ROWS.items()
    if any(rule.path == PROJECT_SHARED_SKILLS for rule in row.borrows.get("skill", ()))
}
#: Muse's project skill folders following the shared folder, in discovery order.
MUSE_PROJECT_SKILL_DIRS = {rule.owner: rule.path for rule in _MUSE_BORROWS["skill"]
                          if not rule.path.startswith("~/") and rule.owner}


def names(table: Iterable[str]) -> list[str]:
    """The harnesses a run goes through: the core's harness `table`, in its order, then
    each one here that loadout places for by itself and `table` leaves out."""
    out = list(table)
    return out + [row.name for row in ROWS.values() if row.place_dirs and row.name not in out]


def with_own_keys(kind: str) -> list[str]:
    """The harnesses an item of `kind` may have a table of its own for, in `ROWS`' order."""
    return [row.name for row in ROWS.values() if row.kind(kind).own_keys is not None]


__all__ = ["ANTIGRAVITY_FIRST_SKILLS", "OWN_DIR", "CLAUDE_ALIASES", "CLAUDE_ONLY", "CLAUDE_VALUES", "MCP", "Borrows", "Kind", "Tool", "Takes",
           "ROWS", "TOML_HARNESS", "names", "with_own_keys"]
