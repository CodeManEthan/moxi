"""Muse's hook protocol beside Claude's: tool names and fields, events and values, and the
fields the runner uses to answer each event. Read by the reach, by placement and by the runner.

Every name and field here is one a run of Muse 1.5.5 showed. A field Muse sends that has no
counterpart in Claude keeps its own name; a field of Claude's that Muse has no name for is in
`claude_only`, so that a hook that changes it refuses the call.
"""

from __future__ import annotations

from moxi_loadout.hook_calls import Call

#: The one tool of Muse's own reviewers. It passes before anything else.
REVIEWER_TOOL = "submit_reminder_decision"
#: Reserved runner argument. Manifest item names start with a letter or digit.
RULES_HOOK = "_rules"
#: Muse's tools that start no hook at all, with Claude's name for each.
NO_HOOK = {"write_todos": "TodoWrite"}
#: Muse's shell tools on each system: the shell, the monitor, and the one that types into a
#: running command.
SHELLS = {
    "posix": ("bash", "monitor", "bash_input"),
    "win32": ("powershell", "monitor", "powershell_input"),
}
#: The prefix Muse puts before a shell call's folder on Windows.
LONG_PATH = "\\\\?\\"


class MuseCall(Call):
    """A Muse tool. `cwd_key` names the field that holds the call's folder, which the hook
    doesn't get as a field; `lists` the fields Muse sends as a list where Claude has one value;
    `parts` the field that holds an edit with several parts; `claude_only` Claude's fields that
    Muse has no name for."""

    __slots__ = ("claude_only", "cwd_key", "lists", "parts")

    def __init__(self, *names: str, cwd_key: str = "", lists: dict[str, str] | None = None,
                 parts: str = "", claude_only: tuple[str, ...] = (), **kwargs):
        super().__init__(*names, **kwargs)
        self.cwd_key = cwd_key
        self.lists = lists or {}
        self.parts = parts
        self.claude_only = claude_only


_PATH = {"path": "file_path"}
_UNSHOWN = "Claude's {} fields have not been shown"
_SHELL = dict(fields={"timeout_ms": "timeout"}, cwd_key="workdir",
              claude_only=("run_in_background",))

CALLS: dict[str, MuseCall] = {
    "add_memory": MuseCall(),
    "bash": MuseCall("Bash", "PowerShell", hits=("Bash",), native=True, **_SHELL),
    "bash_input": MuseCall(),
    "create_goal": MuseCall(),
    "cron_create": MuseCall("CronCreate", gap=_UNSHOWN.format("CronCreate")),
    "cron_delete": MuseCall("CronDelete", gap=_UNSHOWN.format("CronDelete")),
    "cron_list": MuseCall("CronList", gap=_UNSHOWN.format("CronList")),
    "edit_file": MuseCall("Edit", fields={"find": "old_string", "path": "file_path",
                                          "replace": "new_string"},
                          hits=("Edit",), native=True, parts="edits",
                          claude_only=("replace_all",)),
    "edit_memory": MuseCall(),
    "get_goal": MuseCall(),
    "monitor": MuseCall("Bash", "Monitor", gap=_UNSHOWN.format("Monitor"), **_SHELL),
    "nothing_to_do": MuseCall(),
    "powershell": MuseCall("Bash", "PowerShell", hits=("Bash", "PowerShell"), native=True, **_SHELL),
    "powershell_input": MuseCall(),
    "read_file": MuseCall("Read", fields=_PATH, hits=("Read",), native=True),
    "read_memory": MuseCall(),
    "read_skill": MuseCall("Skill", gap=_UNSHOWN.format("Skill")),
    "report_progress": MuseCall(),
    "search": MuseCall("Grep", lists={"glob": "glob", "paths": "path"}, hits=("Grep",),
                       native=True,
                       gap="Muse's search sends lists of paths and globs, and a guard gets "
                           "Claude's path and glob only where a list holds one"),
    "snooze_reminder": MuseCall(),
    "subagent_cancel": MuseCall("TaskStop", gap=_UNSHOWN.format("TaskStop")),
    "subagent_read_result": MuseCall("TaskOutput", gap=_UNSHOWN.format("TaskOutput")),
    "subagent_send_message": MuseCall("SendMessage", gap=_UNSHOWN.format("SendMessage")),
    "subagent_spawn": MuseCall("Agent", "Task",
                               gap="Muse sends objective and task_name, not Claude's prompt "
                                   "and description"),
    "subagent_status": MuseCall("TaskOutput", gap=_UNSHOWN.format("TaskOutput")),
    "subagent_wait": MuseCall("TaskOutput", gap=_UNSHOWN.format("TaskOutput")),
    "update_goal": MuseCall(),
    "web_fetch": MuseCall("WebFetch", hits=("WebFetch",), native=True,
                          gap="Muse's web_fetch sends the url alone, without Claude's prompt"),
    "web_search": MuseCall("WebSearch", hits=("WebSearch",), native=True,
                           gap="Muse's web_search sends the query alone, without Claude's "
                               "domain lists"),
    "work_list": MuseCall(),
    "work_status": MuseCall(),
    "work_stop": MuseCall(),
    "workflow": MuseCall("Workflow", gap=_UNSHOWN.format("Workflow")),
    "write_file": MuseCall("Write", fields=_PATH, hits=("Write",), native=True),
}

#: The events a run showed Muse start a hook on, each with what still doesn't hold behind the
#: runner; empty where it holds as in Claude.
EVENTS = {
    "PermissionRequest": "The call is refused and the session continues when a deny sets "
                         "interrupt, and Muse keeps approvals it requires",
    "PostCompact": "",
    "PostToolUse": "The original output stands when the hook supplies a replacement, and "
                   "tool_response has Muse's shape",
    "PostToolUseFailure": "A stop at PostToolUseFailure ends the Muse run",
    "PreCompact": "A refusal at PreCompact ends the whole Muse run",
    "PreToolUse": "",
    "SessionEnd": "",
    "SessionStart": "",
    "Stop": "Muse drops text a Stop hook adds",
    "SubagentStart": "Muse gives no agent type at SubagentStart",
    "SubagentStop": "Muse gives no agent type at SubagentStop, and of its answers only a block "
                    "has been shown",
    "UserPromptSubmit": "",
}

_BLOCK_FIELDS = {"decision": str, "reason": str}
_LIMIT_FIELDS = {"continue": bool, **_BLOCK_FIELDS, "stopReason": str}
_CONTEXT = {"additionalContext": str}
#: Top-level and hookSpecificOutput fields, respectively. An empty pair means the event's
#: hook runs for side effects. The runner supplies hookEventName.
ANSWER_FIELDS = {
    "PermissionRequest": (_LIMIT_FIELDS, {"decision": {"behavior": str, "message": str}}),
    "PostCompact": ({}, {}),
    "PostToolUse": (_LIMIT_FIELDS, _CONTEXT),
    "PostToolUseFailure": (_LIMIT_FIELDS, _CONTEXT),
    "PreCompact": (_LIMIT_FIELDS, {}),
    "PreToolUse": ({}, {**_CONTEXT, "permissionDecision": str,
                        "permissionDecisionReason": str, "updatedInput": dict}),
    "SessionEnd": ({}, {}),
    "SessionStart": (_LIMIT_FIELDS, _CONTEXT),
    "Stop": (_LIMIT_FIELDS, {}),
    "SubagentStart": (_LIMIT_FIELDS, _CONTEXT),
    "SubagentStop": (_LIMIT_FIELDS, {}),
    "UserPromptSubmit": (_BLOCK_FIELDS, _CONTEXT),
}

#: Events of Claude's that no run of Muse's started, with why.
OFF_EVENTS = {
    "Notification": "No run has shown Muse start a Notification hook",
}
#: The values shown, in Claude's words, where they aren't all of Claude's.
EVENT_VALUES = {
    "PostCompact": ("auto",),
    "PreCompact": ("auto",),
    "SessionEnd": ("other",),
    "SessionStart": ("compact", "startup"),
}
#: Muse's own words for an event's value, in Claude's.
EVENT_RENAMES = {
    "PostCompact": {"hard": "auto"},
    "PreCompact": {"hard": "auto"},
}
#: The field Muse's own matcher reads on a subagent's events, and the shape that only a real
#: subagent's id has there (Muse's reviewers have names).
SUBAGENT_FIELD = "subagent_id"
SUBAGENT_ID = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def mcp_names(own: str, servers: dict[str, str] | None = None) -> tuple[str, ...]:
    """Claude's names for Muse's MCP tool `own`, the likeliest first. Muse writes `_` for each
    `-` in a server's name; `servers` maps a server's name in Muse's tools to its own, where
    the person's file tells it. Without it both spellings are given."""
    _, server, tool = own.split("__", 2)
    if servers and server in servers:
        return (f"mcp__{servers[server]}__{tool}",)
    names = [own]
    if "_" in server:
        names.append(f"mcp__{server.replace('_', '-')}__{tool}")
    return tuple(names)


__all__ = [
    "ANSWER_FIELDS",
    "CALLS",
    "EVENTS",
    "EVENT_RENAMES",
    "EVENT_VALUES",
    "LONG_PATH",
    "MuseCall",
    "NO_HOOK",
    "OFF_EVENTS",
    "REVIEWER_TOOL",
    "SHELLS",
    "SUBAGENT_FIELD",
    "SUBAGENT_ID",
    "mcp_names",
]
