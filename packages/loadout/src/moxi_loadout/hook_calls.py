"""What every harness's hook calls have in common, read by placement, the reach and the
runner. Each harness's own calls stand in a module of their own (`grok_calls`, `muse_calls`),
so that the runner loads only the table of the harness it was called for."""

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
    """A harness tool's Claude names, field renames, and the parts a hook can receive.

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


#: Field and value names used by a matcher on a non-tool event, in Claude's input.
EVENT_FIELDS = {
    "Notification": "notification_type",
    "PostCompact": "trigger",
    "PreCompact": "trigger",
    "SessionEnd": "reason",
    "SessionStart": "source",
    "SubagentStart": "agent_type",
    "SubagentStop": "agent_type",
}
#: Events whose matcher Claude ignores.
NO_MATCHER = ("Stop", "UserPromptSubmit")
