"""Grok hook payloads and matcher evidence, shared by placement and the hook runner."""

from __future__ import annotations

import re

MCP = "mcp__*"
TOOL_EVENTS = ("PermissionRequest", "PostToolUse", "PostToolUseFailure", "PreToolUse")
_CLAUDE_LIST = re.compile(r"[A-Za-z0-9_\-, |]+")


def matcher_names(matcher: str) -> list[str] | None:
    """The whole names in a Claude matcher, or None for a pattern or a wildcard."""
    if not _CLAUDE_LIST.fullmatch(matcher):
        return None
    return list(dict.fromkeys(name for part in re.split(r"[|,]", matcher)
                              if (name := part.strip())))


class Call:
    """A Grok tool's Claude names, field renames, and the parts a hook can receive.

    The first name is the one to send for an unrestricted matcher. The other names
    select a different Claude spelling of the same call. Fields omitted from the
    mapping retain their names. `hits` lists Claude matchers seen to start this call,
    and `native` says a matcher on the Grok name has been shown to start it.
    """

    __slots__ = ("fields", "gap", "hits", "names", "native", "native_fields", "question_fields",
                 "required")

    def __init__(self, *names: str, fields: dict[str, str] | None = None,
                 hits: tuple[str, ...] = (), native: bool = False, gap: str = "",
                 native_fields: tuple[str, ...] = (), question_fields: dict[str, str] | None = None,
                 required: tuple[str, ...] = ()):
        self.names = names
        self.fields = fields or {}
        self.hits = hits
        self.native = native
        self.native_fields = native_fields
        self.gap = gap
        self.question_fields = question_fields or {}
        self.required = required

    def matching(self, own: str, means, *, windows: bool = False) -> tuple[str, ...]:
        """The Claude names the matcher selects, with the native name as a fallback."""
        names = tuple(name for name in self.names if (windows or name != "PowerShell") and means(name))
        return names or ((own,) if means(own) else ())


_EDIT_HITS = ("Edit", "MultiEdit", "NotebookEdit", "Write")
_LIST_GAP = "list_dir sends a directory but no glob pattern"
_MCP_FIELDS = {"tool_input": "server fields", "tool_name": "MCP tool name"}
_QUESTIONS_GAP = "Grok's questions omit Claude's header when one was never supplied"

_NORMAL = {
    "ask_user_question": Call("AskUserQuestion", hits=("AskUserQuestion",),
                             question_fields={"multi_select": "multiSelect"},
                             gap=_QUESTIONS_GAP),
    "enter_plan_mode": Call("EnterPlanMode", hits=("EnterPlanMode",),
                           gap="Claude's EnterPlanMode fields have not been shown"),
    "exit_plan_mode": Call("ExitPlanMode", hits=("ExitPlanMode",),
                          gap="Grok sends no plan, planFilePath or allowedPrompts"),
    "get_command_or_subagent_output": Call(
        "TaskOutput", "BashOutput", hits=("BashOutput", "TaskOutput"),
        gap="Grok sends task_ids together and Claude's output tool fields have not been shown"),
    "grep": Call("Grep", hits=("Grep",)),
    "image_edit": Call(),
    "image_gen": Call(),
    "image_to_video": Call(),
    "kill_command_or_subagent": Call(
        "TaskStop", "KillShell", "KillBash", hits=("TaskStop", "KillShell", "KillBash"),
        gap="Claude's stop tool fields have not been shown"),
    "list_dir": Call("LS", "Glob", fields={"target_directory": "path"}, hits=("Glob", "LS"),
                     gap=_LIST_GAP),
    "lsp": Call("LSP", gap="LSP hook calls have not been shown in Grok"),
    "monitor": Call("Bash", "Monitor", gap="Claude's Monitor fields have not been shown"),
    "read_file": Call("Read", fields={"target_file": "file_path"}, hits=("Read",), native=True,
                      native_fields=("format", "pages")),
    "reference_to_video": Call(),
    "run_terminal_command": Call("Bash", "PowerShell", hits=("Bash",), native=True,
                                 native_fields=("block_until_ms",),
                                 required=("description",)),
    "scheduler_create": Call("CronCreate", hits=("CronCreate",),
                            gap="Claude's CronCreate fields have not been shown"),
    "scheduler_delete": Call("CronDelete", hits=("CronDelete",),
                            gap="Claude's CronDelete fields have not been shown"),
    "scheduler_list": Call("CronList", hits=("CronList",),
                          gap="Claude's CronList fields have not been shown"),
    "search_replace": Call("Edit", "MultiEdit", hits=_EDIT_HITS, native=True),
    "search_tool": Call("ToolSearch", hits=("ToolSearch",),
                        gap="Claude's ToolSearch fields have not been shown"),
    "send_feedback": Call(),
    "spawn_subagent": Call("Agent", "Task", hits=("Agent", "Task"), native_fields=("background",)),
    "todo_write": Call("TodoWrite", hits=("TodoWrite",), native_fields=("merge",),
                      gap="Grok's todos omit activeForm and Claude's TodoWrite fields "
                          "have not been shown"),
    "use_tool": Call(MCP, fields=_MCP_FIELDS, hits=(MCP,)),
    "wait_commands_or_subagents": Call(
        "TaskOutput", "BashOutput", gap="wait_commands_or_subagents hook calls have not been shown"),
    "web_fetch": Call("WebFetch", gap="web_fetch hook calls have not been shown in Grok"),
    "web_search": Call("WebSearch", gap="web_search hook calls have not been shown in Grok"),
    "workflow": Call("Workflow", gap="Claude's Workflow fields have not been shown"),
    "write": Call("Write", hits=("Write",), native=True),
}

_CURSOR = {
    "AskQuestion": Call("AskUserQuestion", hits=("AskUserQuestion",), gap=_QUESTIONS_GAP,
                        question_fields={"allow_multiple": "multiSelect", "prompt": "question"}),
    "AwaitShell": Call("TaskOutput", "BashOutput", hits=("BashOutput", "TaskOutput"),
                      gap="Claude's output tool fields have not been shown"),
    "CallMcpTool": Call(MCP, fields={"arguments": "server fields", "server": "MCP server name",
                                   "toolName": "MCP tool name"}, hits=(MCP,)),
    "Delete": Call(),
    "EditNotebook": Call("NotebookEdit", fields={"target_notebook": "notebook_path"},
                         hits=_EDIT_HITS, gap="Claude's NotebookEdit fields have not been shown"),
    "FetchMcpResource": Call("ReadMcpResourceTool", hits=("ReadMcpResourceTool",),
                            gap="Claude's ReadMcpResourceTool fields have not been shown"),
    "GenerateImage": Call(),
    "Glob": Call("Glob", fields={"glob_pattern": "pattern", "target_directory": "path"},
                 hits=("Glob",), native=True),
    "Grep": Call("Grep", hits=("Grep",), native=True),
    "ListMcpResources": Call("ListMcpResourcesTool", hits=("ListMcpResourcesTool",),
                             gap="Claude's ListMcpResourcesTool fields have not been shown"),
    "Read": Call("Read", fields={"path": "file_path"}, hits=("Read",), native=True),
    "Shell": Call("Bash", "PowerShell", fields={"working_directory": "cwd"},
                  hits=("Bash",), native=True, native_fields=("block_until_ms", "notify_on_output")),
    "StrReplace": Call("Edit", "MultiEdit", fields={"path": "file_path"},
                       hits=_EDIT_HITS, native=True),
    "SwitchMode": Call(),
    "Task": Call("Agent", "Task", hits=("Agent", "Task"), native=True,
                 native_fields=("background",)),
    "TodoWrite": Call("TodoWrite", hits=("TodoWrite",), native=True, native_fields=("merge",),
                      gap=_NORMAL["todo_write"].gap),
    "Write": Call("Write", fields={"contents": "content", "path": "file_path"},
                  hits=("Write",), native=True),
    "workflow": _NORMAL["workflow"],
}

_CODEX = {name: _NORMAL[name] for name in (
    "ask_user_question",
    "enter_plan_mode",
    "exit_plan_mode",
    "get_command_or_subagent_output",
    "image_edit",
    "image_gen",
    "image_to_video",
    "kill_command_or_subagent",
    "reference_to_video",
    "run_terminal_command",
    "search_tool",
    "todo_write",
    "use_tool",
    "write",
)} | {
    "apply_patch": Call("Edit", "Write", "MultiEdit", fields={"patch": "patch"},
                        gap="apply_patch sends a patch without old_string and new_string"),
    "grep_files": Call("Grep", fields={"include": "glob"}),
    "list_dir": Call("LS", "Glob", fields={"dir_path": "path"}, hits=("Glob", "LS"),
                     gap=_LIST_GAP, native_fields=("depth",)),
    "read_file": Call("Read", hits=("Read",), native=True, native_fields=("indentation", "mode")),
}

_HASHLINE = {name: row for name, row in _NORMAL.items() if name not in (
    "grep", "read_file", "search_replace",
)} | {
    "hashline_edit": Call("Edit", "MultiEdit", hits=_EDIT_HITS,
                         native_fields=("edits",),
                         gap="hashline_edit sends edits without old_string and new_string"),
    "hashline_grep": Call("Grep", hits=("Grep",)),
    "hashline_read": Call("Read", fields={"target_file": "file_path"}, hits=("Read",),
                          native_fields=("format", "pages")),
}

SETS = {
    "codex": _CODEX,
    "cursor": _CURSOR,
    "hashline": _HASHLINE,
    "normal": _NORMAL,
}

#: Every shape for a native name. A payload's keys distinguish the two shapes of
#: read_file and list_dir. Most tools have only the one shape.
CALLS = {}
for _tools in SETS.values():
    for _name, _row in _tools.items():
        _rows = CALLS.setdefault(_name, [])
        if _row not in _rows:
            _rows.append(_row)

#: The event and the limit that still holds with a runner between Grok and the hook.
EVENTS = {
    "Notification": "",
    "PostCompact": "",
    "PostToolUse": "tool_response still has Grok's fields",
    "PostToolUseFailure": "only MCP errors start this hook in Grok",
    "PreCompact": "Grok compacts even when the hook refuses",
    "PreToolUse": "",
    "SessionEnd": "Grok also starts this hook for each subagent",
    "SessionStart": "Grok drops text the hook adds",
    "Stop": "",
    "SubagentStart": "Grok ignores a stop at subagent start",
    "SubagentStop": "a stop ends only the subagent in Grok",
    "UserPromptSubmit": "Grok drops text the hook adds and can start this hook in a subagent",
}
EVENT_VALUES = {
    "Notification": ("permission_prompt",),
    "PostCompact": ("auto", "manual"),
    "PreCompact": ("auto", "manual"),
    "SessionEnd": ("other",),
    "SessionStart": ("startup",),
}

#: Field and value names used by a matcher on a non-tool event.
EVENT_FIELDS = {
    "Notification": "notification_type",
    "PostCompact": "trigger",
    "PreCompact": "trigger",
    "SessionEnd": "reason",
    "SessionStart": "source",
    "SubagentStart": "agent_type",
    "SubagentStop": "agent_type",
}
EVENT_RENAMES = {
    "SessionEnd": {"shutdown": "other"},
    "SessionStart": {"load": "resume", "new": "startup"},
    "SubagentStart": {"explore": "Explore"},
    "SubagentStop": {"explore": "Explore"},
}
NO_MATCHER = ("Stop", "UserPromptSubmit")
