"""Guards: values that refuse a tool call before it runs, or add a line after it, and
the loader that reads them.

A guard is a `Guard`, built from plain data. It names the tool calls it covers per
harness (`calls`), whose calls (`who`: the main loop's, a subagent's, or both), an
optional in-process pre-filter on the tool's input (`match`), and either a `judge`, Python
code that decides, or a `deny` text that refuses every covered, matched call with no code.
The judge is `fn(call: ToolCall) -> None | Allow | Deny`: None or `Allow()` lets the call
run, `Allow(line)` lets it run and adds one line to what the model reads after the tool,
and `Deny(reason)` refuses it with `reason`. A judge that can't check a call raises: None
means it looked and lets the call run, and in a Claude Code cloud session that can be the
only yes a call needs.

A guard runs at one of two steps (`step`). The call step, the default, is before a tool
call runs. The ask step is the moment the harness puts a call to the person for approval
(Claude Code's permission request): matching is the same, `ToolCall.permission_mode`
carries the session's permission mode, and `Deny(reason)` refuses the ask, so the harness
denies the call and the model reads `reason`. None leaves the ask to the harness, which
asks the person. A guard at the ask step approves nothing: an `Allow` there reads as None.
A data-only guard at the ask step refuses every ask it covers. Breaks follow the call
step's rule: `on_error = "allow"` leaves the ask to the harness, `deny` refuses it. Only
Claude has an ask step: Codex runs under turns with approval policy `never`, so it asks no
one, opencode has no such event, and Pi has no permission system at all (it runs every
enabled tool and asks no one). The loader refuses an ask-step guard that names a Codex,
opencode or Pi pattern.

Guards come from two places:

- a module's entry in the group `moxi.turns.guards`, named by the module, whose target is
  a Python module holding `GUARDS`, a tuple of `Guard` values. The guard's id is
  `<module>.<name>`;
- a custom file on turns' `guards.run` list: a `.toml` file of `[[guard]]` tables, each a
  data-only guard (every field but `judge`), or a `.py` file holding `GUARDS`, whose
  `judge` may name a function of the same file as `":fn"`. Its id is
  `file:<stem>.<name>`.

Beside its `GUARDS` a module's file may hold `SETTING_KEYS`, a dict from a guard's name to
the dotted names of the module's settings that can move its verdict. The loader never
reads it; `setting_keys` does, for the cloud setup script and its seal. It may also hold
`LOG_ONLY_BREAKS`, a tuple of its guards' names: a failed check of a guard named there
goes to the log and the doctor alone, and no agent reads a line about it. `is_log_only`
reads it. And it may hold `LOADS_FIRST`, a dict from a guard's name to a function,
`"package.module:function"`, that takes the `ToolCall` and imports what the guard's judge
imports as it judges: a process that judges one call and ends runs it before the judge's
time starts (`loads_first`, `run.GuardRunner.load_judges`). All are names of their own and no field of `Guard`, since a loader refuses a
guard that sets a field it doesn't know, and ignores a name.

A guard runs only when its id or its file is on `guards.run`, or its `switch` passes the
core's switch check and reads true, or its `sessions` function says yes for the session.
A switch is a setting of the offering module: a bool read at use, with no `env` and
default false, or an entry of a switch table. One that fails the check reads off and is a
problem, listed or not. A `sessions` function, `"package.module:function"`, is called with
the session's environment and answers True or False; an endpoint calls it once at the
session's start and keeps the answer for the session's life. One that does not import,
raises or answers something other than a bool reads off and is a problem, listed or not.
A custom file has no module and is on the list already, so a `switch` or `sessions` there
is refused.

A guard may say `cloud_carried = False`: `moxi_turns.claude_cloud.cloud_guards` then
leaves it out of a Claude Code cloud session altogether, and it does not run there.

A harness may give one tool another name in another version. `TOOL_NAMES` holds, per
harness, each tool's names, a pair going in only once a run or the harness's own source
showed it: OpenCode's shell tool is `bash` on 1.x and `shell` on 2.x, its tool that starts
a subagent `task` and `subagent`, and its patch tool `apply_patch` and `patch`. A guard's
pattern that matches any name of such a tool covers the tool under all its names
(`tool_names`); the call keeps the name the harness gave it.

Codex's hook matcher also selects by alias (`Agent` for `spawn_agent`, `Write` and `Edit`
for `apply_patch`), but turns matches the canonical tool name the hook input carries, so a
guard naming an alias would never cover the call. `calls.codex` holds canonical names
only: the loader refuses an alias and names the canonical name, and maps none.

Pi (`calls.pi`) names its tools in lower case, as Pi 1.9.0 spells them: `bash`, and
`powershell` where it is enabled (Pi offers it for Windows), are the shell tools, each
with its `command`; `write` (`path`, `content`) and `edit` (`path`, and `edits`, a list of
`oldText` and `newText` pairs) are the writers; `read`, `grep`, `find` and `ls` read by
`path`; `codemode` runs a script that calls the other tools; `tool_search` declares tools
and touches no file; an MCP tool is `mcp__<server>__<tool>`. Each call a `codemode` script
makes reaches the guards as its own call, with the tool's own name and input, so a guard
judges a nested call as it judges the model's. Pi has no subagents and no question tool.

A `match` regex is held to what Python's `re` and JavaScript's `RegExp` both read the
same: no inline flags, no lookbehind, no named, atomic or conditional groups, no
possessive quantifiers, no `\\A` or `\\Z`. `match_flags = "i"` makes every regex of the
guard case-blind. Both sides compile without Unicode classes (Python with `re.ASCII`).

This module imports nothing beyond the standard library when it is imported, so a guard
module that imports it pays for nothing else; the loader reaches the core only when it
runs.

`touched_files(call)` reads which files a write call touches, each a `TouchedFile`, so
a judge that asks where a call writes need not parse a Codex patch itself.
`read_only_command(name, args)` says whether a command only reads the paths it
names. `connected_tool(call)` reads the MCP server and tool name from a call.
`moxi_turns.guards.shell` reads a shell call's command text the same way for every
judge (`read_shell`, `command_word_index`, `shell_scripts`), so a judge that asks what a
command runs need not split shell text itself. `moxi_turns.guards.paths` reads the paths
that text names (`shell_paths`, `glob_links`), for a judge that guards a folder.

It also holds turns' own `GUARDS`, the seven it ships (removal, kill, no-nested-agents and
question mode, each off by default; the tool-list and run-limit guards, each on only
in a session whose launch stamped it; and own-pane-keys, on in every session unless its
one setting turns it off), and `LISTENERS`, question mode's prompt reminder
and the session id start line (`moxi_turns.startline`).
Their judges live in `removal`, `kill`, `question` and `own_pane` beside it, and in
`moxi_turns.tool_list` and `moxi_turns.run_limit`, imported only when asked.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import re
import sys
import threading
import time
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

log = logging.getLogger("moxi.turns.guards")

#: The entry-point group modules declare their guards in.
GROUP = "moxi.turns.guards"
#: turns' config key: the guard ids and custom files that are on.
ON_KEY = "guards.run"
#: turns' config key: the most any judge may take, in milliseconds.
MAX_WAIT_KEY = "guards.max_wait_ms"
#: The harnesses a guard may name in `calls`, in the order the docs and the doctor's rows
#: follow.
HARNESSES = ("acp", "antigravity", "claude", "codex", "copilot", "grok", "muse",
             "opencode", "pi")
#: Whose calls a guard covers.
WHO = ("any", "main", "agents")
#: The facts a judge may ask for beyond the call.
WANTS = ("prompts",)
#: What a broken guard does with its call.
ON_ERROR = ("allow", "deny")
#: The `match_flags` a guard may give: none, or case-blind.
MATCH_FLAGS = ("", "i")
#: When a guard runs: `call`, before a tool call runs; `ask`, when the harness puts a call
#: to the person for approval.
STEPS = ("call", "ask")
#: The harnesses with an ask step.
ASK_HARNESSES = ("acp", "antigravity", "claude", "copilot", "grok", "muse")
#: A judge's bound when its guard names none, in milliseconds.
DEADLINE_MS = 500
#: `guards.max_wait_ms`'s default.
MAX_WAIT_MS = 3000
#: Codex's hook-matcher aliases and the canonical tool name each selects, as Codex 0.153.0
#: spells them (`hooks/src/events/hook_names.rs`). A later Codex's new alias is a change
#: to this table.
CODEX_ALIASES = {"Agent": "spawn_agent", "Write": "apply_patch", "Edit": "apply_patch"}
#: The Codex version `CODEX_ALIASES` was read from.
CODEX_ALIASES_VERSION = "0.153.0"
#: Per harness, the names one tool has had across the harness's versions, each tuple one
#: tool's, its oldest name first. A pair goes in only once a run or the harness's own source
#: showed it.
TOOL_NAMES = {"opencode": (("bash", "shell"), ("task", "subagent"),
                           ("apply_patch", "patch"))}
#: The custom file forms.
FILE_SUFFIXES = (".toml", ".py")
#: Where a guard came from: a module's entry, or a custom file of either form.
SOURCES = ("module", "toml", "py")
#: Command names the kill classifier can turn into an action. The kill guard's
#: pre-filter builds its command-word expression from this same list.
KILL_COMMAND_WORDS = (
    "find",
    "fuser",
    "halt",
    "invoke-cimmethod",
    "kill",
    "killall",
    "launchctl",
    "loginctl",
    "logoff",
    "osascript",
    "pkill",
    "poweroff",
    "reboot",
    "remove-ciminstance",
    "restart-computer",
    "screen",
    "shutdown",
    "spps",
    "ssh",
    "stop-computer",
    "stop-process",
    "systemctl",
    "taskkill",
    "tmux",
    "wmic",
    "xargs",
)
#: The programs whose commands the own-pane-keys judge reads. Its pre-filter builds its
#: command-word expression from this same list.
OWN_PANE_KEYS_COMMAND_WORDS = (
    "tmux",
    "wezterm",
)

_NAME = re.compile(r"[a-z0-9-]+")
_TARGET = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*:[A-Za-z_]\w*")
_OWN_TARGET = re.compile(r":[A-Za-z_]\w*")
_SWITCH = re.compile(r"[a-z0-9_-]+(\.[a-z0-9_-]+)+")
_MODULE = re.compile(r"[a-z][a-z0-9]*")


# -- the values --------------------------------------------------------------------------

@dataclass(frozen=True)
class Prompt:
    """One prompt of the current main turn, as the harness gave it: its origin kind
    (`composer`, `plugin`, ...; None where the harness gives none) and its text."""

    origin: str | None
    text: str


@dataclass(frozen=True)
class ToolCall:
    """The call a judge decides.

    `agent_id` is None on the main loop. `cwd` is the directory the call runs in, absolute:
    on Claude what the runner read in the call's hook (a subagent's own in a subagent, and
    meant to follow a shell `cd`); where the harness gives none, or a relative one, the
    launch directory. A listener event's `cwd` is always the launch directory.
    `record_path` is the file the harness writes the session's records to, None where it
    has none; at the ask step, the record path the ask carries. `env` is the endpoint's
    environment, which is the launch's. `prompts` holds the current main turn's prompts
    when the guard `wants` them, else nothing. `permission_mode` is the session's
    permission mode as an ask carries it (`bypassPermissions`, `plan`, ...), None at the
    call step. `turn_started_at` is the endpoint ledger's wall-clock start of the open
    main turn, or None when no start was reported. `limit_started_at` is when the run
    limit's seconds last started again in that turn, or None when nothing restarted them;
    `limit_start` reads it now, for a judge that decides some time after the call was
    asked, and is None where the harness cannot.
    """

    harness: str
    session_id: str | None
    agent_id: str | None
    tool: str
    tool_use_id: str | None = None
    input: Mapping[str, object] = field(default_factory=dict)
    cwd: str | None = None
    record_path: str | None = None
    env: Mapping[str, str] = field(default_factory=dict, repr=False)
    prompts: tuple[Prompt, ...] = ()
    permission_mode: str | None = None
    #: The endpoint ledger's wall-clock start of the open main turn, or None when no turn
    #: is open or its start was not reported.
    turn_started_at: float | None = None
    limit_started_at: float | None = None
    limit_start: Callable[[], float | None] | None = field(default=None, repr=False,
                                                           compare=False)


@dataclass(frozen=True)
class Allow:
    """Let the call run; `line`, when given, is added to what the model reads after it."""

    line: str | None = None


@dataclass(frozen=True)
class Deny:
    """Refuse the call; the model reads `reason`."""

    reason: str


@dataclass(frozen=True)
class Guard:
    """One guard, as plain data. Building one checks nothing: `problems()` says what is
    wrong with it, and the loader refuses a guard with any. `cloud_carried` is the one
    option about where the guard runs rather than what it judges: False keeps the guard
    out of a Claude Code cloud session altogether (see `moxi_turns.claude_cloud`)."""

    #: Lower-case letters, digits and `-`; unique within its module.
    name: str
    #: `{harness: (pattern, ...)}`; `*` in a pattern matches any run of characters.
    calls: Mapping[str, tuple[str, ...]]
    #: `any`, `main` or `agents`.
    who: str = "any"
    #: `{input field: regex}`: every named field must be a string the regex finds; `*`
    #: finds a matching string at any depth of the input. It must accept every call the
    #: judge could refuse; it only spares the trip.
    match: Mapping[str, str] | None = None
    #: "" or "i" (case-blind).
    match_flags: str = ""
    #: `"package.module:function"`; `":function"` in a custom `.py` file; None makes the
    #: guard data-only.
    judge: str | None = None
    #: A data-only guard's refusal.
    deny: str = ""
    #: Facts the judge needs beyond the call: `prompts`.
    wants: tuple[str, ...] = ()
    #: What a break does: `allow` lets the call through, `deny` refuses it.
    on_error: str = "allow"
    #: The judge's bound, clamped to `guards.max_wait_ms`.
    deadline_ms: int = DEADLINE_MS
    #: A setting of the offering module that turns the guard on when it reads true.
    switch: str | None = None
    #: `"package.module:function"`, called with a session's environment: True turns the
    #: guard on in that session. Decided once, at the session's start.
    sessions: str | None = None
    #: One line for the doctor and the install text.
    doc: str = ""
    #: `call` (before a tool call runs) or `ask` (when the harness puts a call to the person
    #: for approval). At the ask step a guard can refuse the ask and never approve it.
    step: str = "call"
    #: Whether `cloud_guards` carries this guard into a Claude Code cloud session. True,
    #: the default, carries it as today; False leaves it out of the cloud script and its
    #: expectations altogether, and the guard does not run in a cloud session.
    cloud_carried: bool = True

    def problems(self, source: str = "module") -> list[str]:
        """What is wrong with this guard, in plain words; empty when nothing is.
        `source` is where it came from: `module`, `toml` or `py`."""
        return _problems(self, source)

    def patterns(self, harness: str) -> tuple[str, ...]:
        """The patterns it covers on `harness`; none when it names no such harness."""
        calls = self.calls if isinstance(self.calls, Mapping) else {}
        return tuple(calls.get(harness, ()))

    def patterns_for(self, harness: str, *, reads_name: bool = False) -> tuple[str, ...]:
        """The patterns for one ACP call: `calls.<harness>` where the guard has that
        entry and the profile reads the harness's tool name, else `calls.acp`."""
        calls = self.calls if isinstance(self.calls, Mapping) else {}
        if reads_name and tuple(calls.get(harness, ())):
            return tuple(calls.get(harness, ()))
        return tuple(calls.get("acp", ()))

    def deadline(self, max_wait_ms: int = MAX_WAIT_MS) -> int:
        """The judge's bound in milliseconds, clamped to `max_wait_ms`."""
        return max(1, min(int(self.deadline_ms), int(max_wait_ms)))


def tool_names(harness: str, tool: str) -> tuple[str, ...]:
    """Every name `harness` has given the tool `tool` names, oldest first; `(tool,)` for a
    tool with one name."""
    for names in TOOL_NAMES.get(harness, ()):
        if tool in names:
            return names
    return (tool,)


def opencode_input(tool: str, given: Mapping) -> Mapping:
    """An OpenCode call's input as guards read it: an `edit`'s and a `write`'s path, which
    OpenCode 2 names `path`, under OpenCode 1's `filePath` too."""
    if tool in ("edit", "write") and "filePath" not in given \
            and isinstance(given.get("path"), str):
        return {**given, "filePath": given["path"]}
    return given


# -- the files a call touches ------------------------------------------------------------

#: The kinds of `TouchedFile`: a whole write by a write tool, and each section kind of a
#: Codex patch, an update with `*** Move to:` giving two.
TOUCH_KINDS = ("write", "add", "update", "delete", "moved-from", "moved-to")

#: Each write tool's path fields, the first its input holds counting, and its text field,
#: per harness. Antigravity's are the names its ACP profile adds. OpenCode 1 names the path `filePath`, OpenCode 2 `path`. Pi's `edit` and
#: Claude Code's `MultiEdit`, which hold their new text in a list, are read by
#: `_pi_edit_text` and `_multi_edit_text`. Copilot names the path `path` and the new text
#: `file_text` or `new_str`. Muse's `write_file` and `edit_file` name the path `path` and
#: the new text `content` or `replace`.
_WRITE_FIELDS = {("antigravity", "edit_file"): (("file_path",), "content"),
                 ("antigravity", "write_file"): (("file_path",), "content"),
                 ("claude", "Write"): (("file_path",), "content"),
                 ("claude", "Edit"): (("file_path",), "new_string"),
                 ("claude", "NotebookEdit"): (("notebook_path",), "new_source"),
                 ("copilot", "Edit"): (("path",), "new_str"),
                 ("copilot", "Write"): (("path",), "file_text"),
                 ("muse", "edit_file"): (("path",), "replace"),
                 ("muse", "write_file"): (("path",), "content"),
                 ("opencode", "write"): (("filePath", "path"), "content"),
                 ("opencode", "edit"): (("filePath", "path"), "newString"),
                 ("pi", "write"): (("path",), "content")}
_PATCH_SECTION = re.compile(r"\*\*\* (Add File|Update File|Delete File|Move to): (.*)")
_PATCH_KINDS = {"Add File": "add", "Update File": "update", "Delete File": "delete"}


@dataclass(frozen=True)
class TouchedFile:
    """One file a tool call touches. `path` is as the call names it, never joined with
    the call's `cwd`; `kind` is one of `TOUCH_KINDS`; `text` is what the call puts in the
    file (a write's whole text or new string, a patch section's added lines joined by a
    newline), `""` for a deletion."""

    path: str
    kind: str
    text: str


def touched_files(call: object) -> tuple[TouchedFile, ...]:
    """The files `call` (a `ToolCall`) touches, in the call's order.

    Claude Code's `Write`, `Edit` and `NotebookEdit` (its `notebook_path` and
    `new_source`) and OpenCode's `write` and `edit` give one `write` entry, its path from
    OpenCode 1's `filePath` or OpenCode 2's `path`. Claude Code's `MultiEdit` gives one
    from `file_path` and its edits' `new_string`, each on its own line. Pi's `write`
    gives one `write` entry from `path` and `content`, and Pi's `edit` one from `path`
    and its edits' `newText`, each edit's on its own line in the call's order. Copilot's
    `Write` and `Edit` give one from `path` and `file_text` or `new_str`, and Muse's
    `write_file` and `edit_file` one from `path` and `content` or `replace`. A Codex
    `apply_patch` gives one entry per section of its `command`: `add`,
    `update` or `delete`, and an update with `*** Move to:` gives `moved-from` for its old
    path and `moved-to` for the target, each with the section's added lines. A line of a
    patch it does not place is skipped. A tool it does not know, or input of the wrong
    shape, gives `()`. It never raises."""
    try:
        harness, tool = getattr(call, "harness", None), getattr(call, "tool", None)
        tool_input = getattr(call, "input", None)
        if not isinstance(tool_input, Mapping):
            return ()
        if (harness, tool) == ("codex", "apply_patch"):
            return _patch_files(tool_input.get("command"))
        if (harness, tool) in (("pi", "edit"), ("claude", "MultiEdit")):
            if harness == "pi":
                path, text = tool_input.get("path"), _pi_edit_text(tool_input)
            else:
                path, text = tool_input.get("file_path"), _multi_edit_text(tool_input)
            if not isinstance(path, str) or not path or text is None:
                return ()
            return (TouchedFile(path, "write", text),)
        fields = _WRITE_FIELDS.get((harness, tool))
        if fields is None:
            return ()
        path_fields, text_field = fields
        path = next((tool_input[f] for f in path_fields if f in tool_input), None)
        text = tool_input.get(text_field)
        if not isinstance(path, str) or not path or not isinstance(text, str):
            return ()
        return (TouchedFile(path, "write", text),)
    except Exception:  # noqa: BLE001 - a reader for guards, which must never break on one
        return ()


_READ_ONLY_COMMANDS = frozenset({
    "basename",
    "bat",
    "cat",
    "cd",
    "chdir",
    "cmp",
    "cut",
    "diff",
    "dir",
    "dirname",
    "du",
    "echo",
    "egrep",
    "eza",
    "fd",
    "fgrep",
    "file",
    "findstr",
    "gc",
    "gci",
    "get-childitem",
    "get-content",
    "get-item",
    "gi",
    "grep",
    "head",
    "hexdump",
    "jq",
    "less",
    "ls",
    "md5sum",
    "more",
    "nl",
    "od",
    "popd",
    "printf",
    "push-location",
    "pushd",
    "pwd",
    "readlink",
    "realpath",
    "resolve-path",
    "rg",
    "select-string",
    "set-location",
    "sha1sum",
    "sha256sum",
    "sha512sum",
    "shasum",
    "sl",
    "sls",
    "stat",
    "strings",
    "tac",
    "tail",
    "test",
    "test-path",
    "tree",
    "type",
    "wc",
    "where",
    "which",
    "write-host",
    "write-output",
    "xxd",
})
_FIND_WRITES = frozenset({
    "-delete",
    "-exec",
    "-execdir",
    "-fls",
    "-fprint",
    "-fprint0",
    "-fprintf",
    "-ok",
    "-okdir",
})
_GIT_READS = frozenset({
    "add",
    "blame",
    "commit",
    "describe",
    "diff",
    "grep",
    "log",
    "ls-files",
    "rev-parse",
    "shortlog",
    "show",
    "status",
})


def read_only_command(name: str, args: Iterable[str] = ()) -> bool:
    """Whether a shell command only reads the paths it names, apart from redirects.

    `name` is the command word. The reader looks at the options of `sed` and `find`
    and at the subcommand of `git`. The caller checks shell redirects separately.
    """
    name = name.replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".exe")
    if name in _READ_ONLY_COMMANDS:
        return True
    if name == "sed":
        return not any(arg.startswith(("-i", "--in-place")) for arg in args)
    if name == "find":
        return _FIND_WRITES.isdisjoint(args)
    if name == "git":
        subcommand = next((arg for arg in args if not arg.startswith("-")), "")
        return subcommand in _GIT_READS
    return False


def connected_tool(call: ToolCall) -> tuple[str, str] | None:
    """An MCP call's (server, tool), or None for a call with no identifiable server.

    Antigravity carries the names in separate fields. Grok gives the compound name
    as the hook's tool or in its `use_tool` input. Hooks can use the `mcp__` prefix.
    A browser navigation tool may carry just the server prefix before its known name.
    """
    name = call.tool
    if (call.harness, name) == ("antigravity", "call_mcp_tool"):
        server, tool = call.input.get("ServerName"), call.input.get("ToolName")
        if isinstance(server, str) and server and isinstance(tool, str) and tool:
            return server, tool
        return None
    if call.harness == "grok" and "tool_name" in call.input:
        name = call.input["tool_name"]
    if not isinstance(name, str):
        return None
    if name.startswith("mcp__"):
        name = name.removeprefix("mcp__")
        server, _, tool = name.partition("__")
        return (server, tool) if server and tool else None
    if call.harness == "grok":
        server, _, tool = name.partition("__")
        if server and tool:
            return server, tool
    for tool in ("browser_navigate", "browser_tabs"):
        if name.endswith(tool) and (server := name[:-len(tool)].rstrip("_")):
            return server, tool
    return None


def _pi_edit_text(tool_input: Mapping) -> str | None:
    """A Pi `edit`'s new text: each edit's `newText` joined by a newline, in the call's
    order, or None when an edit doesn't read. Like Pi, it takes a single edit given
    in place of the list, and a top-level `oldText` and `newText` pair as one more edit."""
    edits = tool_input.get("edits")
    if isinstance(edits, Mapping):
        edits = [edits]
    elif edits is None:
        edits = []
    if not isinstance(edits, list):
        return None
    edits = list(edits)
    if isinstance(tool_input.get("oldText"), str) and isinstance(tool_input.get("newText"),
                                                                 str):
        edits.append({"newText": tool_input["newText"]})
    texts = [e.get("newText") if isinstance(e, Mapping) else None for e in edits]
    if not texts or not all(isinstance(t, str) for t in texts):
        return None
    return "\n".join(texts)


def _multi_edit_text(tool_input: Mapping) -> str | None:
    """A Claude Code `MultiEdit`'s new text: each edit's `new_string` joined by a newline,
    in the call's order, or None when an edit doesn't read."""
    edits = tool_input.get("edits")
    if not isinstance(edits, list) or not edits:
        return None
    texts = [e.get("new_string") if isinstance(e, Mapping) else None for e in edits]
    if not all(isinstance(t, str) for t in texts):
        return None
    return "\n".join(texts)


def _patch_files(command: object) -> tuple[TouchedFile, ...]:
    if not isinstance(command, str):
        return ()
    # Each section: [kind, path, added lines, the Move to target or None].
    sections: list[list] = []
    current: list | None = None
    for raw in command.split("\n"):
        line = raw[:-1] if raw.endswith("\r") else raw
        m = _PATCH_SECTION.match(line.strip())
        if m:
            what, path = m.group(1), m.group(2).strip()
            if what == "Move to":
                if current is not None and current[0] == "update" and current[3] is None \
                        and path:
                    current[3] = path
                continue
            current = [_PATCH_KINDS[what], path, [], None] if path else None
            if current is not None:
                sections.append(current)
            continue
        if current is not None and current[0] != "delete" and line.startswith("+"):
            current[2].append(line[1:])
    out: list[TouchedFile] = []
    for kind, path, lines, moved_to in sections:
        text = "\n".join(lines)
        if moved_to is not None:
            out += [TouchedFile(path, "moved-from", text),
                    TouchedFile(moved_to, "moved-to", text)]
        else:
            out.append(TouchedFile(path, kind, text))
    return tuple(out)


# -- checks ------------------------------------------------------------------------------

def _problems(g: Guard, source: str) -> list[str]:
    out: list[str] = []
    if source not in SOURCES:
        raise ValueError(f"source {source!r}: use one of {', '.join(SOURCES)}")
    if not isinstance(g.name, str) or not _NAME.fullmatch(g.name):
        out.append(f"name {g.name!r} must be lower-case letters, digits and '-'")
    out.extend(_calls_problems(g.calls))
    if g.who not in WHO:
        out.append(f"who {g.who!r} must be one of {', '.join(WHO)}")
    if g.match_flags not in MATCH_FLAGS:
        out.append(f"match_flags {g.match_flags!r} must be \"\" or \"i\"")
    if g.match is not None:
        if not isinstance(g.match, Mapping) or not g.match:
            out.append("match must be a table of input fields to regexes, or absent")
        else:
            for name, rx in g.match.items():
                if not isinstance(name, str) or not name:
                    out.append(f"match names the field {name!r}; name a field of the "
                               "tool's input")
                    continue
                why = regex_problem(rx)
                if why is not None:
                    out.append(f"match.{name}: {why}")
    if g.judge is None:
        if not isinstance(g.deny, str) or not g.deny.strip():
            out.append("a guard with no judge refuses every call it covers, so it needs "
                       "a deny text")
    elif source == "toml":
        out.append("a .toml guard is data-only and names no judge; write a .py file for "
                   "a judge")
    elif not isinstance(g.judge, str) or not (
            _TARGET.fullmatch(g.judge) or (source == "py" and _OWN_TARGET.fullmatch(g.judge))):
        own = ', or ":function" for a function of the same file' if source == "py" else ""
        out.append(f'judge {g.judge!r} must be "package.module:function"{own}')
    if not isinstance(g.deny, str):
        out.append("deny must be text")
    if not isinstance(g.wants, (tuple, list)) or any(w not in WANTS for w in g.wants):
        out.append(f"wants {g.wants!r} must be a tuple of {', '.join(WANTS)}")
    if g.on_error not in ON_ERROR:
        out.append(f"on_error {g.on_error!r} must be \"allow\" or \"deny\"")
    if (not isinstance(g.deadline_ms, int) or isinstance(g.deadline_ms, bool)
            or g.deadline_ms <= 0):
        out.append(f"deadline_ms {g.deadline_ms!r} must be a whole number of "
                   "milliseconds above 0")
    if g.switch is not None:
        if source != "module":
            out.append("a custom guard file has no module, so it can name no switch; put "
                       "the file on guards.run to turn its guards on")
        elif not isinstance(g.switch, str) or not _SWITCH.fullmatch(g.switch):
            out.append(f"switch {g.switch!r} must name a setting of the module "
                       "(a dotted key such as guards.removal)")
    if g.sessions is not None:
        if source != "module":
            out.append("a custom guard file has no module, so it can name no sessions "
                       "function; its guards run in every session while the file is on "
                       "guards.run")
        elif not isinstance(g.sessions, str) or not _TARGET.fullmatch(g.sessions):
            out.append(f'sessions {g.sessions!r} must be "package.module:function"')
    if not isinstance(g.doc, str) or "\n" in g.doc:
        out.append("doc must be one line")
    if not isinstance(g.cloud_carried, bool):
        out.append(f"cloud_carried {g.cloud_carried!r} must be True or False")
    if g.step not in STEPS:
        out.append(f"step {g.step!r} must be \"call\" or \"ask\"")
    elif g.step == "ask" and isinstance(g.calls, Mapping):
        for harness in HARNESSES:
            if harness not in ASK_HARNESSES and g.calls.get(harness):
                out.append(f"turns has no ask step on {harness}")
    return out


def _calls_problems(calls: object) -> list[str]:
    if not isinstance(calls, Mapping):
        return ["calls must be a table of harnesses to tuples of tool-name patterns"]
    out: list[str] = []
    for harness, patterns in calls.items():
        if harness not in HARNESSES:
            out.append(f"calls names the harness {harness!r}; use "
                       f"{', '.join(HARNESSES)}")
            continue
        if not isinstance(patterns, (tuple, list)):
            out.append(f"calls.{harness} must be a tuple of tool-name patterns, not "
                       f"{type(patterns).__name__}")
            continue
        for p in patterns:
            if not isinstance(p, str) or not p or any(c.isspace() for c in p):
                out.append(f"calls.{harness} holds {p!r}; a pattern is a tool name, "
                           "with * for any run of characters")
            elif harness == "codex" and p in CODEX_ALIASES:
                out.append(f"calls.codex names {p!r}, Codex's alias of "
                           f"{CODEX_ALIASES[p]!r}; name {CODEX_ALIASES[p]!r}: turns "
                           "matches the canonical tool name a Codex hook carries")
    return out


def regex_problem(rx: object) -> str | None:
    """Why `rx` is not a regex both Python's `re` and JavaScript's `RegExp` read the same,
    or None when it is."""
    if not isinstance(rx, str) or not rx:
        return f"{rx!r} is not a regex"
    try:
        re.compile(rx, re.ASCII)
    except re.error as exc:
        return f"{rx!r} does not compile: {exc}"
    i, n, in_class = 0, len(rx), False
    quantified = False
    while i < n:
        c = rx[i]
        if c == "\\":
            if not in_class and rx[i + 1:i + 2] in ("A", "Z"):
                return f"{rx!r} uses \\{rx[i + 1]}, which JavaScript lacks; use ^ or $"
            i += 2
            quantified = False
            continue
        if in_class:
            in_class = c != "]"
            i += 1
            continue
        if c == "+" and quantified:
            return f"{rx!r} uses a possessive quantifier, which JavaScript lacks"
        quantified = False
        if c == "[":
            i += 1
            if rx[i:i + 1] == "^":
                i += 1
            if rx[i:i + 1] == "]":
                return f"{rx!r} opens a class with ], which JavaScript reads as an empty " \
                       "class; write \\]"
            in_class = True
            continue
        if c == "(" and rx[i + 1:i + 2] == "?":
            kind = rx[i + 2:i + 4]
            if kind[:1] in (":", "=", "!"):
                i += 3
                continue
            if kind in ("<=", "<!"):
                return f"{rx!r} uses a lookbehind, which the shared subset leaves out"
            if kind[:1] in ("P", "<"):
                return f"{rx!r} uses a named group, which the two dialects spell apart"
            if kind[:1] == ">":
                return f"{rx!r} uses an atomic group, which JavaScript lacks"
            if kind[:1] in ("#", "("):
                return f"{rx!r} uses a comment or conditional group, which JavaScript lacks"
            return f"{rx!r} uses inline flags; set match_flags = \"i\" instead"
        if c in "*+?":
            quantified = rx[i - 1:i] != "(" if i else False
        elif c == "}":
            quantified = re.search(r"\{\d+(,\d*)?$", rx[:i]) is not None
        i += 1
    return None


def compile_match(guard: Guard) -> dict[str, re.Pattern]:
    """The guard's `match` regexes, compiled as the runner's engine reads them: ASCII
    classes, and case-blind under `match_flags = "i"`. Raises `re.error`."""
    flags = re.ASCII | (re.IGNORECASE if guard.match_flags == "i" else 0)
    return {name: re.compile(rx, flags) for name, rx in (guard.match or {}).items()}


# -- the loader --------------------------------------------------------------------------

@dataclass(frozen=True)
class Found:
    """One guard the loader read, and where from."""

    id: str
    guard: Guard
    source: str
    #: The offering module; None for a custom file.
    module: str | None = None
    #: The custom file, as the list names it; None for a module's guard.
    path: str | None = None
    #: What its `GUARDS` was read from: the offering module's object, or a custom `.py`
    #: file's own namespace, where `":fn"` judges resolve. None for a `.toml` file.
    space: object = field(default=None, repr=False, compare=False)
    #: The bytes of the custom file it was made from, when `load` read `from_source`;
    #: else None.
    raw: bytes | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class On:
    """A guard that runs, and what turned it on: any of `list` (`guards.run`), `switch`
    and `sessions` (its `sessions` function said yes)."""

    found: Found
    by: tuple[str, ...]

    @property
    def id(self) -> str:
        return self.found.id

    @property
    def guard(self) -> Guard:
        return self.found.guard


@dataclass(frozen=True)
class Problem:
    """Why a guard, a list entry or a module's guards could not be read.

    `kind` is `shape` (a field is wrong), `switch` (the switch fails the core's check or
    its module's config does not load), `sessions` (the `sessions` function does not
    import, raises or answers something other than a bool), `load` (the module's guards
    or the custom file do not load), or `missing` (a list entry naming a module that
    offers no guards). `on` is whether something else turned the guard on; a `switch` or
    `sessions` problem counts whether or not it did. `id` is the guard's id, or the list entry, or the module's
    name for a module whose guards do not load.
    """

    id: str
    kind: str
    reason: str
    on: bool = False


@dataclass(frozen=True)
class Loaded:
    """What the loader read: the guards that run, those available and off, and every
    problem."""

    on: tuple[On, ...] = ()
    off: tuple[Found, ...] = ()
    problems: tuple[Problem, ...] = ()
    #: How long each offering module's guards took to import, in milliseconds.
    import_ms: Mapping[str, float] = field(default_factory=dict)
    #: The guards the caller had no need of: whether they run was not read.
    skipped: tuple[Found, ...] = ()

    def get(self, guard_id: str) -> On | None:
        for o in self.on:
            if o.id == guard_id:
                return o
        return None


#: `(module, key) -> (value, problem)`: a switch's reading, with why it reads off when it
#: can't be read.
SwitchReader = Callable[[str, str], "tuple[bool, str | None]"]
#: `(target) -> (value, problem)`: a `sessions` function's answer for the session, with
#: why it reads off when it can't be had.
SessionsReader = Callable[[str], "tuple[bool, str | None]"]


def is_file_entry(entry: str) -> bool:
    """A `guards.run` entry naming a file: it holds a path separator or starts with `~`."""
    return entry.startswith("~") or "/" in entry or os.sep in entry \
        or bool(os.altsep and os.altsep in entry)


def load(on: Iterable[str] | None = None, *, entries: Iterable | None = None,
         switches: SwitchReader | None = None, sessions: SessionsReader | None = None,
         env: Mapping[str, str] | None = None, from_source: bool = False,
         needs: Callable[[Found], bool] | None = None) -> Loaded:
    """Read every module's guards and the custom files on the list, and say which run.

    `on` is `guards.run`, read from turns' config when None. `entries`, each with `.name`
    and `.load()`, stand in for the group (tests); `switches` reads a module's switch
    (`read_switch` by default, in `env`); `sessions` answers a guard's `sessions`
    function (`read_sessions` by default, with `env`, else this process's environment).
    With `from_source` a custom file is read once and run from those bytes, which each of
    its guards keeps (`Found.raw`), and Python's bytecode cache is neither read nor
    written for it; a module's guards, and what a file imports, come through Python's own
    import either way. `needs` says whether the caller wants to know if a guard runs: one
    it answers False for has neither its switch nor its `sessions` function read, and is in
    `Loaded.skipped`. Never raises."""
    if on is None:
        on = _list_setting(env)
    listed = list(dict.fromkeys(e for e in on if isinstance(e, str)))
    if entries is None:
        from moxi import modules

        entries = modules.extensions(GROUP)
    if switches is None:
        schemas: dict[str, object] = {}

        def switches(module: str, key: str) -> tuple[bool, str | None]:
            if module not in schemas:
                try:
                    schemas[module] = _schema_of(module)
                except Exception:  # noqa: BLE001 - `read_switch` reads it and says why
                    return read_switch(module, key, env=env)
            # None is a module with no settings, which `read_switch` reads for itself.
            return read_switch(module, key, env=env, schema=schemas[module])
    if sessions is None:
        def sessions(target: str) -> tuple[bool, str | None]:
            return read_sessions(target, env=env)

    problems: list[Problem] = []
    found: list[tuple[Found, list[str]]] = []
    import_ms: dict[str, float] = {}
    loaded_modules: set[str] = set()
    by_name: dict[str, list] = {}
    for ep in entries:
        by_name.setdefault(ep.name, []).append(ep)
    ids = [e for e in listed if not is_file_entry(e)]
    for module in sorted(by_name):
        claims = by_name[module]
        why = None
        if len(claims) > 1:
            why = (f"{len(claims)} distributions declare guards named {module!r}; "
                   "uninstall all but one")
        elif not _MODULE.fullmatch(module):
            why = f"{module!r} is not a Moxi module name"
        if why is None:
            t0 = time.perf_counter()
            try:
                target = claims[0].load()
                rows = _guards_of(target)
            except Exception as exc:  # noqa: BLE001 - a broken module costs its own guards
                why = f"its guards do not load: {type(exc).__name__}: {exc}"
            import_ms[module] = (time.perf_counter() - t0) * 1000
        if why is not None:
            problems.append(Problem(module, "load", why))
            problems.extend(Problem(i, "load", why, on=True) for i in ids
                            if i.partition(".")[0] == module)
            loaded_modules.add(module)
            continue
        loaded_modules.add(module)
        found.extend(_named(rows, module, problems, source="module",
                            prefix=f"{module}.", path=None, space=target))
    known = {f.id for f, _ in found}
    for entry in listed:
        module = entry.partition(".")[0]
        if is_file_entry(entry):
            found.extend(_file_guards(entry, problems, from_source=from_source))
        elif module not in loaded_modules:
            problems.append(Problem(entry, "missing", f"guards.run names {entry}, but "
                                    f"module {module} offers no guards: it is not "
                                    "installed, or declares none", on=True))
        elif entry not in known and not any(p.id == entry for p in problems):
            problems.append(Problem(entry, "load", f"guards.run names {entry}, but module "
                                    f"{module} declares no such guard", on=True))
    return _select(found, listed, switches, sessions, problems, import_ms, needs)


def _list_setting(env) -> list[str]:
    try:
        from moxi.config import ConfigError

        from .. import config
    except ImportError as exc:  # pragma: no cover - turns always has its core
        log.warning("guards.run not read: %s", exc)
        return []
    try:
        return list(config.load(env)[ON_KEY])
    except ConfigError as exc:
        log.warning("turns' config does not read (%s); no guard is on by the list", exc)
        return []


def _guards_of(target: object) -> list[object]:
    rows = getattr(target, "GUARDS", None)
    if not isinstance(rows, (tuple, list)):
        raise ValueError("it defines no GUARDS tuple")
    return list(rows)


def _named(rows: list[object], owner: str, problems: list[Problem], *, source: str,
           prefix: str, path: str | None, space: object) -> list[tuple[Found, list[str]]]:
    """`rows` as found guards with ids `<prefix><name>`, each with what is wrong beyond
    its own fields (a name declared twice). A row that is not a `Guard` is a problem of
    `owner`'s."""
    guards: list[Guard] = []
    for i, g in enumerate(rows):
        if isinstance(g, Guard):
            guards.append(g)
        else:
            problems.append(Problem(owner, "load", f"GUARDS item {i} is a "
                                    f"{type(g).__name__}, not a Guard"))
    names = [g.name if isinstance(g.name, str) else repr(g.name) for g in guards]
    out = []
    for g, name in zip(guards, names):
        twice = [f"its name {name!r} is declared twice"] if names.count(name) > 1 else []
        out.append((Found(f"{prefix}{name}", g, source,
                          owner if source == "module" else None, path, space), twice))
    return out


def _file_guards(entry: str, problems: list[Problem], *,
                 from_source: bool) -> list[tuple[Found, list[str]]]:
    path = Path(entry).expanduser()
    if not path.is_absolute():
        problems.append(Problem(entry, "load", "not an absolute path; write it from / or ~",
                                on=True))
        return []
    if path.suffix not in FILE_SUFFIXES:
        problems.append(Problem(entry, "load", "a custom guard file is a .toml or a .py "
                                "file", on=True))
        return []
    prefix = f"file:{path.stem}."
    try:
        raw = path.read_bytes() if from_source else None
        if path.suffix == ".toml":
            if raw is None:
                with open(path, "rb") as fh:
                    data = tomllib.load(fh)
            else:
                data = tomllib.loads(raw.decode("utf-8"))
            rows = _toml_guards(data)
            space = None
        else:
            space = _exec_file(path, raw)
            rows = _guards_of(space)
    except Exception as exc:  # noqa: BLE001 - a broken file costs its own guards
        problems.append(Problem(entry, "load", f"the file does not load: "
                                f"{type(exc).__name__}: {exc}", on=True))
        return []
    source = "toml" if path.suffix == ".toml" else "py"
    return [(replace(found, raw=raw), wrong) for found, wrong in _named(
        rows, entry, problems, source=source, prefix=prefix, path=entry, space=space)]


#: The fields a `.toml` guard may set: every field but `judge`, which is refused with a
#: word on why.
_TOML_FIELDS = frozenset(f for f in Guard.__dataclass_fields__) - {"judge"}


def setting_keys(found: Found) -> tuple[str, ...] | None:
    """The settings module guard `found` says it depends on (its file's `SETTING_KEYS`),
    or None when the file doesn't say, or says it in another form."""
    names = getattr(found.space, "SETTING_KEYS", None) if found.source == "module" else None
    keys = names.get(found.guard.name) if isinstance(names, Mapping) else None
    if not isinstance(keys, (tuple, list)) or not all(isinstance(k, str) and k for k in keys):
        return None
    return tuple(dict.fromkeys(keys))


def is_log_only(found: Found) -> bool:
    """Whether module guard `found` is named in its file's `LOG_ONLY_BREAKS`: a failed
    check of it gives no line an agent reads, only the log and the doctor's record. A
    custom file isn't read for the name. A value that isn't a tuple or list of the
    file's own guard names (a bare string among them) names none: the line then stays,
    which tells too much rather than too little."""
    if found.source != "module":
        return False
    names = getattr(found.space, "LOG_ONLY_BREAKS", None)
    if not isinstance(names, (tuple, list)):
        return False
    own = {getattr(g, "name", None) for g in getattr(found.space, "GUARDS", None) or ()}
    if not all(isinstance(n, str) and n in own for n in names):
        return False
    return found.guard.name in names


def loads_first(found: Found) -> Callable[[ToolCall], object] | None:
    """The function module guard `found` names in its file's `LOADS_FIRST`, or None when
    the file names none. Raises when the name does not import."""
    names = getattr(found.space, "LOADS_FIRST", None) if found.source == "module" else None
    target = names.get(found.guard.name) if isinstance(names, Mapping) else None
    if not isinstance(target, str) or not _TARGET.fullmatch(target):
        return None
    module_name, _, attr = target.partition(":")
    return getattr(importlib.import_module(module_name), attr)


def _toml_guards(data: Mapping) -> list[Guard]:
    tables = data.get("guard")
    extra = sorted(set(data) - {"guard"})
    if extra:
        raise ValueError(f"it holds {', '.join(extra)}; a guard file holds only [[guard]] "
                         "tables")
    if not isinstance(tables, list) or not all(isinstance(t, dict) for t in tables):
        raise ValueError("it holds no [[guard]] tables")
    out: list[Guard] = []
    for i, t in enumerate(tables):
        unknown = sorted(set(t) - _TOML_FIELDS - {"judge"})
        if unknown:
            raise ValueError(f"guard {i + 1} has unknown field(s) {', '.join(unknown)}")
        for required in ("name", "calls"):
            if required not in t:
                raise ValueError(f"guard {i + 1} has no {required}")
        values = dict(t)
        if isinstance(values["calls"], dict):
            values["calls"] = {h: tuple(p) if isinstance(p, list) else p
                               for h, p in values["calls"].items()}
        if isinstance(values.get("wants"), list):
            values["wants"] = tuple(values["wants"])
        out.append(Guard(**values))
    return out


def _exec_file(path: Path, raw: bytes | None = None) -> object:
    """The `.py` file at `path` as a module, run from `raw` when given, else as Python
    imports a file, its bytecode cache included."""
    stem = re.sub(r"\W", "_", path.stem)
    name = f"moxi_turns_guard_file_{stem}_{abs(hash(str(path))):x}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"{path} cannot be read as Python")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        if raw is None:
            spec.loader.exec_module(module)
        else:
            exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return module


def _select(found: list[tuple[Found, list[str]]], listed: list[str],
            switches: SwitchReader, sessions: SessionsReader, problems: list[Problem],
            import_ms: dict[str, float],
            needs: Callable[[Found], bool] | None = None) -> Loaded:
    on: list[On] = []
    off: list[Found] = []
    skipped: list[Found] = []
    seen: dict[str, str] = {}
    listed_set = set(listed)
    for f, before in found:
        if needs is not None and not needs(f):
            seen.setdefault(f.id, f.path or f.module or f.id)
            skipped.append(f)
            continue
        g = f.guard
        by: list[str] = []
        if f.id in listed_set or (f.path is not None and f.path in listed_set):
            by.append("list")
        if f.source == "module" and isinstance(g.switch, str) and _SWITCH.fullmatch(g.switch):
            try:
                value, why = switches(f.module, g.switch)
            except Exception as exc:  # noqa: BLE001 - a switch read never breaks the load
                value, why = False, f"{type(exc).__name__}: {exc}"
            if why is not None:
                problems.append(Problem(f.id, "switch", f"switch {f.module} {g.switch} "
                                        f"reads off: {why}", on=bool(by)))
            elif value:
                by.append("switch")
        if (f.source == "module" and isinstance(g.sessions, str)
                and _TARGET.fullmatch(g.sessions)):
            try:
                value, why = sessions(g.sessions)
            except Exception as exc:  # noqa: BLE001 - a sessions read never breaks the load
                value, why = False, f"{type(exc).__name__}: {exc}"
            if why is not None:
                problems.append(Problem(f.id, "sessions", f"sessions {g.sessions} reads "
                                        f"off: {why}", on=bool(by)))
            elif value:
                by.append("sessions")
        shape = before + g.problems(f.source)
        if f.id in seen:
            shape.insert(0, f"its id is taken by {seen[f.id]}")
        else:
            seen[f.id] = f.path or f.module or f.id
        if shape:
            problems.append(Problem(f.id, "shape", "; ".join(shape), on=bool(by)))
            continue
        if by:
            on.append(On(f, tuple(by)))
        else:
            off.append(f)
    return Loaded(tuple(on), tuple(off), tuple(problems), dict(import_ms), tuple(skipped))


def read_switch(module: str, key: str, *, env: Mapping[str, str] | None = None,
                schema=None) -> tuple[bool, str | None]:
    """Module `module`'s switch `key` as the core reads it: `(value, None)`, or
    `(False, why)` when it fails the core's switch check (a bool read at use, no `env`,
    default false; or a switch table's entry) or the module's config does not load.
    `schema` stands in for the module's own (tests)."""
    from moxi import config as moxi_config

    try:
        if schema is None:
            schema = _schema_of(module)
    except Exception as exc:  # noqa: BLE001 - a module that can't be read reads off
        return False, f"its settings do not read: {exc}"
    problem = moxi_config.switch_problem(schema, key)
    if problem is not None:
        return False, problem
    try:
        return bool(moxi_config.load(module, schema, env=env)[key]), None
    except (moxi_config.ConfigError, KeyError) as exc:
        return False, f"its config does not load: {exc}"


def read_sessions(target: str, *, env: Mapping[str, str] | None = None
                  ) -> tuple[bool, str | None]:
    """A `sessions` function's answer for the session whose environment is `env` (this
    process's when None): `(value, None)`, or `(False, why)` when it does not import,
    raises, or answers something other than a bool. Never raises."""
    module_name, _, attr = target.partition(":")
    try:
        fn = getattr(importlib.import_module(module_name), attr)
        value = fn(dict(os.environ) if env is None else env)
    except Exception as exc:  # noqa: BLE001 - the function's own fault reads off
        return False, f"{type(exc).__name__}: {exc}"
    if not isinstance(value, bool):
        return False, f"it answered {type(value).__name__}, not True or False"
    return value, None


def _schema_of(module: str):
    if module == "turns":
        from .. import config

        return config.schema()
    from moxi import config as moxi_config
    from moxi import modules

    # The announcement alone: a switch is read without importing the module's API.
    found = modules.announced(module)
    if found.state != modules.PRESENT:
        raise LookupError(f"module {module} is {found.state}")
    return moxi_config.schema_for(found)


# -- judges ------------------------------------------------------------------------------

_judges: dict[str, Callable] = {}
_judges_lock = threading.Lock()


def judge_of(found: Found) -> Callable[[ToolCall], object]:
    """The function `found`'s `judge` names, imported at the first ask. Raises when the
    guard has none or the target does not import."""
    target = found.guard.judge
    if not isinstance(target, str):
        raise LookupError(f"guard {found.id} has no judge")
    module_name, _, attr = target.partition(":")
    if not module_name:
        if found.space is None:
            raise LookupError(f"guard {found.id} names {target!r}, which needs its own "
                              ".py file")
        return getattr(found.space, attr)
    key = f"{found.id}={target}"
    with _judges_lock:
        fn = _judges.get(key)
    if fn is None:
        # Not under the lock: one judge's import holds up no other's.
        fn = getattr(importlib.import_module(module_name), attr)
        with _judges_lock:
            fn = _judges.setdefault(key, fn)
    return fn


# -- turns' own guards -------------------------------------------------------------------

#: The removal guard's pre-filter on `command`: an `rm` or `rmdir` word, any case, with any
#: run of `\`, `'` and `"` between its letters, since the judge also reads the command with
#: those deleted. It passes every command the judge could refuse.
REMOVAL_MATCH = r"""\b(r[\\'"]*m([\\'"]*d[\\'"]*i[\\'"]*r)?)(?![A-Za-z_])"""
#: What the shell readers take out of a word before the judge names its command: quotes,
#: the escapes of sh (a backslash), PowerShell (a backtick) and cmd (`^`), the `$` of `$'...'`
#: and `$"..."`, and the newline a line continuation joins.
_WORD_DROPS = r"""[\\'"`^$\r\n]*"""


def _kill_match(words: Iterable[str]) -> str:
    """The kill pre-filter for these command words: each word as the judge reads it, so
    any run of what the readers take out of a word may stand between its letters."""
    choices = "|".join(_WORD_DROPS.join(re.escape(c) for c in word) for word in words)
    return (rf"(?:^|[^A-Za-z0-9_-])(?:{choices})(?:[.]exe)?"
            rf"(?=$|[^A-Za-z0-9_-])")


#: The kill guard's pre-filter: a classifier command word, read as the judge reads it,
#: whatever quotes or escapes split it. It ignores shell shape: the judge parses the call
#: and decides whether a matched word is a command.
KILL_MATCH = _kill_match(KILL_COMMAND_WORDS)
#: The own-pane-keys guard's pre-filter: a multiplexer's command word, read as the judge
#: reads it. The judge decides whether the command types into a pane, and into which.
OWN_PANE_KEYS_MATCH = _kill_match(OWN_PANE_KEYS_COMMAND_WORDS)
#: The no-nested-agents guard's refusal.
NO_NESTED_AGENTS_DENY = (
    "Subagents may not start subagents. Finish what you can, then end your turn with a "
    "report to your parent agent saying what else needs doing and why. Your parent decides "
    "whether to start another worker."
)

#: turns' shipped guards, each off until its switch or `guards.run` turns it on, except
#: `tool-list` (admit and parent-refusal stamps) and `run-limit`, which their `sessions`
#: functions turn on in stamped
#: sessions, and `own-pane-keys`, which its `sessions` function turns on in every session
#: unless turns' setting `guards.own_pane_keys_allowed` reads true. `own-pane-keys` names
#: Claude Code's and Pi's shell calls alone, since it is on with no setting: a call-step
#: guard that is on and names Codex's `Bash` brings the plain-shell check to every Codex
#: the launcher started, and one that names an OpenCode call has turns' ACP host refuse
#: an OpenCode launch where turns' OpenCode plugin is not placed. The group entry
#: `turns = "moxi_turns.guards"` names this module. Codex
#: 0.153.0's hook names a subagent spawn `collaborationspawn_agent` (its namespace and
#: name joined), and its own alias table names the spawn tool `spawn_agent`;
#: no-nested-agents names both, and judges by the call's `agent_id` (none on the main
#: loop). On OpenCode a subagent runs in a child session, whose id is the call's agent id.
#: OpenCode 1 names the shell call `bash` and a spawn `task`, OpenCode 2 `shell` and
#: `subagent`; each guard names both, though one name would cover the other
#: (`TOOL_NAMES`). Pi's shell tools are `bash` and `powershell`, the extension's own
#: `SHELL_TOOLS`; Pi has no subagent and no question tool, so no-nested-agents and
#: question mode name nothing there. Antigravity's subagent call never asks, so
#: no-nested-agents names no Antigravity call; its question name is the one its ACP call
#: carries. Muse runs a command by `bash` or `powershell` and `monitor`, and types into a
#: live shell by `bash_input` or `powershell_input`, whose text its profile gives as
#: `command`. Muse starts subagents by `workflow`. Copilot's hooks give Claude Code's tool
#: names.
GUARDS = (
    Guard(name="removal",
          calls={"antigravity": ("run_command",),
                 "claude": ("Bash",), "codex": ("Bash",), "copilot": ("Bash",),
                 "grok": ("run_terminal_command", "monitor", "Shell"),
                 "muse": ("bash", "bash_input", "monitor", "powershell",
                          "powershell_input"),
                 "opencode": ("bash", "shell"), "pi": ("bash", "powershell")},
          match={"command": REMOVAL_MATCH}, match_flags="i",
          judge="moxi_turns.guards.removal:judge", on_error="allow", switch="guards.removal",
          doc="Refuse a shell command with a cd, an rm and a *, which Claude Code would stop "
              "for the user's approval even in bypass mode, and which with nobody watching "
              "can delete files in a folder nobody checked."),
    Guard(name="kill",
          calls={"claude": ("Bash", "Monitor", "PowerShell"), "codex": ("Bash",),
                 "opencode": ("bash", "shell"), "pi": ("bash", "powershell")},
          match={"command": KILL_MATCH}, match_flags="i",
          judge="moxi_turns.guards.kill:judge", on_error="deny", deadline_ms=2000,
          switch="kill_guard.enabled",
          doc="Refuse a shell command that would end the session manager, the login, "
              "another session, or a process this session did not start."),
    Guard(name="no-nested-agents",
          calls={"claude": ("Agent", "Task"),
                 "codex": ("spawn_agent", "collaborationspawn_agent"),
                 "copilot": ("Agent",),
                 "grok": ("spawn_subagent", "Task"),
                 "muse": ("workflow",),
                 "opencode": ("task", "subagent")}, who="agents",
          deny=NO_NESTED_AGENTS_DENY, switch="guards.no_nested_agents",
          doc="Stop subagents from starting subagents of their own."),
    Guard(name="question-mode",
          calls={"antigravity": ("ask_question",), "claude": ("AskUserQuestion",),
                 "copilot": ("AskUserQuestion",), "grok": ("ask_user_question", "AskQuestion")},
          judge="moxi_turns.guards.question:judge", wants=("prompts",), on_error="deny",
          deadline_ms=3000, switch="guards.question_mode",
          doc="Let agents ask the person questions only in a turn where they typed something "
              "about a question."),
    # Claude Code and Pi: a Codex tool list is refused at launch until its column is live,
    # and a Codex pattern here would put every Codex call through the user-level hook.
    Guard(name="tool-list", calls={"claude": ("*",), "grok": ("*",), "pi": ("*",)},
          judge="moxi_turns.tool_list:judge", on_error="deny", deadline_ms=1000,
          sessions="moxi_turns.tool_list:stamped",
          doc="Refuse calls a launch reserves for its children, then every call its tool "
              "list does not admit, in a session whose launch stamped either list."),
    Guard(name="run-limit", calls={"claude": ("*",), "grok": ("*",), "pi": ("*",)},
          judge="moxi_turns.run_limit:judge", on_error="deny", deadline_ms=1000,
          sessions="moxi_turns.run_limit:stamped",
          doc="Refuse further calls after a stamped turn reaches its seconds or tool-call "
              "limit."),
    Guard(name="own-pane-keys",
          calls={"claude": ("Bash", "Monitor", "PowerShell"),
                 "pi": ("bash", "powershell")},
          match={"command": OWN_PANE_KEYS_MATCH}, match_flags="i",
          judge="moxi_turns.guards.own_pane:judge", on_error="allow", deadline_ms=2000,
          sessions="moxi_turns.guards.own_pane:runs", cloud_carried=False,
          doc="Refuse a shell command that sends keys or text to the session's own pane "
              "(tmux send-keys and paste-buffer, WezTerm send-text), which would read as "
              "typed by the person; on in every session unless "
              "guards.own_pane_keys_allowed is true."),
)

#: The settings of turns that can move each guard's verdict, through its switch, its
#: `sessions` function or its judge, by the guard's name; `()` where there is none. A
#: module's file of `GUARDS` holds this name beside them: a guard it doesn't name hasn't
#: said what it reads. Launch stamps and places on this machine are not settings here.
SETTING_KEYS = {
    "kill": ("kill_guard.enabled",),
    "no-nested-agents": ("guards.no_nested_agents",),
    "own-pane-keys": ("guards.own_pane_keys_allowed",),
    "question-mode": ("guards.question_mode", "prompt.own_origins"),
    "removal": ("guards.removal",),
    "run-limit": ("run_limit.warn_percent", "run_limit.warning_text"),
    "tool-list": (),
}

#: turns' listener rows (the group `moxi.turns.listeners`): question mode's reminder at
#: each prompt, and the session's own id at each start, which speaks only while `turns` is
#: on `start.order` (`listed_only`).
LISTENERS = (
    (("prompt",), "moxi_turns.guards.question:on_prompt"),
    (("start",), "moxi_turns.startline:answer", {"listed_only": True}),
)


__all__ = ["GROUP", "ON_KEY", "MAX_WAIT_KEY", "HARNESSES", "WHO", "WANTS", "ON_ERROR",
           "MATCH_FLAGS", "DEADLINE_MS", "MAX_WAIT_MS", "CODEX_ALIASES",
           "CODEX_ALIASES_VERSION", "TOOL_NAMES", "tool_names", "opencode_input",
           "FILE_SUFFIXES", "SOURCES", "Prompt", "ToolCall",
           "Allow", "Deny", "Guard", "Found", "On", "Problem", "Loaded", "SwitchReader",
           "SessionsReader", "regex_problem", "compile_match", "is_file_entry", "load",
           "read_switch", "read_sessions", "TOUCH_KINDS", "TouchedFile", "touched_files",
           "connected_tool", "read_only_command",
           "judge_of", "setting_keys", "is_log_only", "loads_first",
           "REMOVAL_MATCH", "KILL_MATCH", "OWN_PANE_KEYS_COMMAND_WORDS",
           "OWN_PANE_KEYS_MATCH", "NO_NESTED_AGENTS_DENY", "GUARDS",
           "LISTENERS", "SETTING_KEYS"]
