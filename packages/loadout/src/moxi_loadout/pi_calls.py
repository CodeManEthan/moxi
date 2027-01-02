"""Pi's hook protocol beside Claude's: tool names and fields, events and values, and the
fields the runner answers each event with, in loadout's own form for its Pi extension.

Every name and field here is one Pi's shipped docs and source show (the extension
and tool references Pi installs with the package). A field Pi sends that means
something else than Claude's of that name is left out of what a guard gets, and
the row says so in the call's `gap`.
"""

from __future__ import annotations

from moxi_loadout.hook_calls import Call

#: Reserved runner argument for the permission rules, as Muse's way names it.
RULES_HOOK = "_rules"
#: Pi's shell tools, the ones the permission rules judge.
SHELLS = ("bash", "powershell")


class PiCall(Call):
    """A Pi tool. `parts` names the field that holds an edit with several parts, whose own
    fields are renamed by `part_fields`; `keep` names the Pi fields a guard gets under
    Claude's names besides the renamed ones."""

    __slots__ = ("keep", "part_fields", "parts")

    def __init__(self, *names: str, parts: str = "", part_fields: dict[str, str] | None = None,
                 keep: tuple[str, ...] = (), **kwargs):
        super().__init__(*names, **kwargs)
        self.parts = parts
        self.part_fields = part_fields or {}
        self.keep = keep


CALLS: dict[str, PiCall] = {
    "bash": PiCall("Bash", keep=("command",),
                   gap="Pi's bash timeout is in seconds and Claude's is not, so a guard "
                       "doesn't get it"),
    "edit": PiCall("Edit", fields={"path": "file_path"}, parts="edits",
                   part_fields={"newText": "new_string", "oldText": "old_string"}),
    "find": PiCall("Glob", keep=("pattern", "path"),
                   gap="Pi's find limit has no Claude Glob field, so a guard doesn't get it"),
    "grep": PiCall("Grep", keep=("pattern", "path", "glob"),
                   gap="Pi's grep ignoreCase, literal, context and limit have no Claude "
                       "Grep fields, so a guard doesn't get them"),
    "ls": PiCall("LS", keep=("path",),
                 gap="Pi's ls limit has no Claude LS field, so a guard doesn't get it"),
    "powershell": PiCall("PowerShell", "Bash", keep=("command",),
                         gap="Pi's powershell timeout is in seconds and Claude's is not, "
                             "so a guard doesn't get it"),
    "read": PiCall("Read", fields={"path": "file_path"}, keep=("offset", "limit")),
    "write": PiCall("Write", fields={"path": "file_path"}, keep=("content",)),
}

#: The events Pi's extension can start a hook on, each with what doesn't hold there behind
#: the runner; empty where it holds as in Claude. No live run through this extension has
#: shown one yet, so every row reads `partly` until one does.
_LIVE = "No live run has shown this event through loadout's Pi extension yet"
EVENTS = {
    "PostCompact": _LIVE,
    "PostToolUse": _LIVE,
    "PostToolUseFailure": _LIVE,
    "PreCompact": f"{_LIVE}, and text for the summary is lost there",
    "PreToolUse": f"{_LIVE}, and Pi stops early only when every call of a batch is refused "
                  "with terminate",
    "SessionEnd": _LIVE,
    "SessionStart": _LIVE,
    "Stop": _LIVE,
    "UserPromptSubmit": _LIVE,
}

#: Events of Claude's Pi has no place for, with why.
OFF_EVENTS = {
    "Notification": "Pi starts no Notification hook; only extension dialogs come near it",
    "PermissionRequest": "Pi asks nobody by itself, so no PermissionRequest hook starts",
    "SubagentStart": "Pi has no subagents for loadout's extension to report",
    "SubagentStop": "Pi has no subagents for loadout's extension to report",
}
#: The values shown for an event, in Claude's words, where they aren't all of Claude's.
EVENT_VALUES = {
    "PostCompact": ("auto", "manual"),
    "PreCompact": ("auto", "manual"),
    "SessionEnd": ("clear", "other", "resume"),
    "SessionStart": ("clear", "compact", "fork", "resume", "startup"),
}
#: Pi's own words for an event's value, in Claude's.
EVENT_RENAMES = {
    "PostCompact": {"overflow": "auto", "threshold": "auto"},
    "PreCompact": {"overflow": "auto", "threshold": "auto"},
    "SessionEnd": {"fork": "other", "new": "clear", "quit": "other"},
    "SessionStart": {"new": "clear"},
}
#: The fields of the runner's answer for each event, in loadout's own form for the
#: extension. A field outside an event's list is a fault and never a yes.
ANSWER_FIELDS = {
    "PostCompact": (),
    "PostToolUse": ("additionalContext", "updatedToolOutput"),
    "PostToolUseFailure": ("additionalContext", "updatedToolOutput"),
    "PreCompact": ("additionalContext", "reason"),
    "PreToolUse": ("additionalContext", "decision", "reason", "updatedInput"),
    "SessionEnd": (),
    "SessionStart": ("additionalContext",),
    "Stop": ("additionalContext", "reason"),
    "UserPromptSubmit": ("additionalContext", "reason"),
}

__all__ = [
    "ANSWER_FIELDS",
    "CALLS",
    "EVENTS",
    "EVENT_RENAMES",
    "EVENT_VALUES",
    "OFF_EVENTS",
    "PiCall",
    "RULES_HOOK",
    "SHELLS",
]
