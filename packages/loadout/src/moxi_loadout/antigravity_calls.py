"""Antigravity's hook protocol beside Claude's: tool names and fields, events, and the fields
the runner answers each event with. Read by the reach, by placement and by the runner.

Every name and field here is one a run of Antigravity's CLI 1.6.7 showed on Linux. A field
agy sends that has no counterpart in Claude keeps its own name; a field of Claude's that agy
has no name for is in `claude_only`, so that a hook that changes it refuses the call.
"""

from __future__ import annotations

from moxi_loadout.hook_calls import Call

#: The tool agy sends every MCP call through, and the fields that name the server, the tool
#: and its input.
MCP_TOOL = "call_mcp_tool"
MCP_FIELDS = ("ServerName", "ToolName", "Arguments")
#: The tool that types into a running command, beside the shell.
SHELL = "run_command"
TASK_TOOL = "manage_task"


class AntigravityCall(Call):
    """An Antigravity tool. `parts` names the field that holds an edit with several parts;
    `claude_only` Claude's fields that agy has no name for; `changes` the fields agy's own
    `overwrite` was shown to take for this tool, none where a changed input is refused."""

    __slots__ = ("changes", "claude_only", "parts")

    def __init__(self, *names: str, parts: str = "", claude_only: tuple[str, ...] = (),
                 changes: tuple[str, ...] = (), **kwargs):
        super().__init__(*names, **kwargs)
        self.parts = parts
        self.claude_only = claude_only
        self.changes = changes


_PATH = {"Path": "file_path"}
_UNSHOWN = "Claude's {} fields have not been shown"

CALLS: dict[str, AntigravityCall] = {
    "ask_question": AntigravityCall("AskUserQuestion", gap=_UNSHOWN.format("AskUserQuestion")),
    "call_mcp_tool": AntigravityCall(),
    "define_subagent": AntigravityCall(),
    "edit_file": AntigravityCall("Edit", fields={"Path": "file_path", "Replacement": "new_string",
                                                 "Target": "old_string"},
                                 parts="Edits", claude_only=("replace_all",)),
    "generate_image": AntigravityCall(),
    "invoke_subagent": AntigravityCall("Agent", "Task", fields={"Prompt": "prompt"},
                                       gap="Antigravity sends TypeName and Role, not Claude's "
                                           "subagent_type and description"),
    "list_resources": AntigravityCall("ListMcpResourcesTool",
                                      gap=_UNSHOWN.format("ListMcpResourcesTool")),
    "manage_subagents": AntigravityCall(),
    "manage_task": AntigravityCall(),
    "read_file": AntigravityCall("Read", fields=_PATH,
                                 gap="Antigravity's read_file sends StartLine and EndLine, not "
                                     "Claude's offset and limit"),
    "read_resource": AntigravityCall("ReadMcpResourceTool",
                                     gap=_UNSHOWN.format("ReadMcpResourceTool")),
    "run_command": AntigravityCall("Bash", "PowerShell", fields={"CommandLine": "command"},
                                   claude_only=("description", "run_in_background", "timeout"),
                                   changes=("CommandLine",)),
    "run_workflow": AntigravityCall(),
    "schedule": AntigravityCall(),
    "search_web": AntigravityCall("WebSearch", "WebFetch",
                                  gap="Antigravity's search_web sends a query and one domain, "
                                      "not Claude's url or domain lists"),
    "send_message": AntigravityCall("SendMessage", gap=_UNSHOWN.format("SendMessage")),
    "swarm": AntigravityCall(),
    "update_steps": AntigravityCall(),
    "write_file": AntigravityCall("Write", fields={"Content": "content", "Path": "file_path"}),
}

#: The events a run showed agy start a hook on, each with what doesn't hold there behind the
#: runner. None holds as in Claude.
EVENTS = {
    "PostToolUse": "Antigravity takes only a replaced result after a call, so a block's reason, "
                   "a stop's reason and added text follow the tool's result, nothing follows a "
                   "failed call, and nothing after a call stops Antigravity",
    "PreToolUse": "Antigravity drops text a hook adds before a call, and a changed input is "
                  "refused except a command's",
    "SessionStart": "Nothing at SessionStart stops an Antigravity session, and only added text "
                    "reaches it",
    "Stop": "Antigravity drops text a Stop hook adds, and a block runs one more model call",
}
#: Claude's events that no run showed agy start a hook on, or that it starts with no field
#: to tell them apart.
OFF_EVENTS = {
    "UserPromptSubmit": "No run has shown Antigravity start a UserPromptSubmit hook",
    "SessionEnd": "No run has shown Antigravity start a SessionEnd hook",
}
#: What the runner writes for each event, by agy's names: the fields of a refusal, of a
#: changed command, of a replaced result, of added text, and of a continuation.
ANSWER_FIELDS = {
    "PostToolUse": ("overwriteResult",),
    "PreToolUse": ("decision", "overwrite", "reason"),
    "SessionStart": ("injectSteps",),
    "Stop": ("decision", "reason"),
}
#: The version and system every fact here was shown with.
SHOWN = "1.6.7 on Linux"


def mcp_name(args: dict) -> str | None:
    """Claude's name for an MCP call agy sends through call_mcp_tool, or None when a field is
    missing."""
    server, tool = (args.get(key) for key in MCP_FIELDS[:2])
    if not (isinstance(server, str) and server and isinstance(tool, str) and tool):
        return None
    if not isinstance(args.get(MCP_FIELDS[2], {}), dict):
        return None
    return f"mcp__{server}__{tool}"


__all__ = [
    "ANSWER_FIELDS",
    "AntigravityCall",
    "CALLS",
    "EVENTS",
    "MCP_FIELDS",
    "MCP_TOOL",
    "OFF_EVENTS",
    "SHELL",
    "SHOWN",
    "TASK_TOOL",
    "mcp_name",
]
