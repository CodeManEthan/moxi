"""Tool lists: the acts a session may do, written once in one form, and the one map from
each entry to each harness's calls.

**The form.** A tool list is a list of entries, each one of:

- `read`: read a file's text;
- `search`: find files by name, or lines by their text;
- `edit`: write or change a file inside the session's starting folder;
- `command:<words>`: run a command that starts with these words, word for word;
- `codemode`: run a script that calls the other tools, on a harness that has such a tool
  (Pi's `codemode`).

Every list also admits the harness's bookkeeping call, which touches nothing outside the
session. `read-only` is the list `["read", "search"]` (`READ_ONLY`). An entry outside the
form is refused (`entry_problem`, the refusal `tool-list-entry`).

**The map** (`tool_map(harness)`) is a `Column` per harness: the tools each entry admits by
name, the bookkeeping tools, and the tool name of the harness's shell call, which every
shell-part entry admits through the shell part.

| entry | Claude Code | Codex | Pi |
|---|---|---|---|
| `read` | `Read`; the shell part | the shell part | `read` |
| `search` | `Grep`, `Glob`; the shell part | the shell part | `grep`, `find`, `ls` |
| `edit` | `Write`, `Edit`, `NotebookEdit`, every path inside the folder | `apply_patch`, every path inside the folder | `write`, `edit`, every path inside the folder |
| `command:<words>` | the shell part | the shell part | the shell part (`bash`) |
| `codemode` | none | none | `codemode` |
| every list | `TodoWrite` | `update_plan` | `tool_search` |

On Pi, `read` and `search` admit Pi's own reading tools and no shell call
(`Column.shell_reads` false): its shell, `bash`, is reached only by a command entry. Pi's
`powershell` is in no column, so no list admits it. Every list admits `tool_search`, which
touches no file. Only a list that names `codemode` admits `codemode`, whose script reaches
only the tools the list admits: each call the script makes comes to the guard as its own
call, under the tool's own name, and is judged as the model's would be. Its script can
also call Pi's `models.classify()` and `models.generateImages()`, which are model calls,
not tool calls, so no guard sees them.

Codex's column is written and not live (`Column.live` false): a list on Codex is refused
`not-yet` (`list_problems`). An entry the map can't express on a harness is refused
`tool-list-unmapped`: a shell-part entry where the harness has no shell turns can read
(`Column.shell` None), `edit` where the column names no edit tool, and `codemode` where
it names no `codemode` tool.

**The shell part** (`shell_admits`), the same on every harness. A shell call is admitted
when its text reads whole as a plain pipeline (`plain_pipeline`) and every command of the
pipeline is admitted by an entry: `read` admits `READ_COMMANDS`, `search` admits
`SEARCH_COMMANDS`, and `command:<words>` a command whose leading words are those words,
matched word for word with quotes taken off. A plain pipeline's every character prints,
quoted or not. Outside quotes it holds none of `REFUSED_CHARS`, and turns' shell reader
gives no mark there but a glob, a tilde and a lone `|` between commands, so no
redirection, substitution, chaining, comment or background; no command is empty or
starts with an assignment. Text the shell reads as literal is never refused for its
characters.

**The quoting rule**, one rule for the plain pipeline and the report command (`_QUOTED`):
a quoted part is `'...'` holding any character but `'`, or `"..."` holding any character
but `"`, a backslash, `$` and a backtick, each of those four written backslash-escaped.
So text holding `;`, `&`, parentheses or `!` passes inside either quotes, and `$`, a
backtick and a backslash pass in double quotes only escaped. A `!` in double quotes is
literal: a harness runs its shell call non-interactively, where bash and zsh expand no
history. Only the `sh` dialect is read: PowerShell is in no column, so no list admits a
PowerShell call. The refusal check below reads every command with its quotes taken off,
so quoting never gets a refused command past it.

A call that asks to run in the background or with a timeout of its own
(`run_in_background`, `timeout`) is not admitted, nor one whose command is not text. One
narrow exception lets the listed `moxi turns report` command take one quoted argument, its
text, and its finding words. A single-quoted argument keeps the old form. A double-quoted
argument may hold apostrophes. Its only other words are `--finding`, `--done`, and
`--topic` or `--topics` followed by a quoted argument or a plain name (letters, digits,
`_`, `.` and `-`, not starting with `-`). A quoted argument that starts with `-` is
refused, unless a space follows the dash or it is a negative number, so a quoted `--file`,
a prefix of it or `--file=PATH` never reaches the command as an option. No other command
or argument may follow it.

**Paths.** `edit` admits a write call only when every file it touches (`touched_files`,
and a `NotebookEdit`'s `notebook_path`) resolves, against the call's directory, inside
the session's starting folder. A Pi path is first read as Pi's tools read it, by the
core's reader (`moxi.paths.pi_path`, its tool form, in the call's environment): odd
spaces made plain, one leading `@` dropped, on Windows a Git Bash, MSYS, Cygwin or WSL
drive path made the drive's, a leading `~` placed in Pi's home, and a `file://` URL made
its path as Node makes it. A path the reader can't place (it raises `LookupError`) is
not admitted, so the call is refused. Its `..` is taken before any link is followed, as
Node's `path.resolve` takes it before Pi writes.

**The guard.** `turns.tool-list` covers every call of every harness whose column is live
(Claude Code and Pi), main loop and agents alike. It runs in a session whose launch stamped
an admit list, a parent refusal list, or both. `TOOLS_ENV` (`MOXI_TURNS_TOOLS`) holds the
admit list as `{"list": [entries], "dir": "<starting folder>"}` (`stamp`). `REFUSE_ENV`
(`MOXI_TURNS_REFUSE`) holds children and the calls each one reserves for itself. A
`command:<words>` refusal matches any shell command the reader finds, including chained,
piped and nested commands. The command name is matched by basename without a Windows
`.exe` suffix; `uv run`, `uvx`, `python -m` and `xargs` are unwrapped, and option words
between the named words are skipped. An unreadable shell call falls back to the words in
its text. A `tool:<name>` refusal matches that exact harness tool name. The refusal names
the child and the command that asks it instead.

After the refusal check, the admit list refuses every call it does not admit with `not in
this session's tool list: <tool>`. A refused shell call also names every cause it hit, in
this order, each with the form that would pass: `run_in_background` set, `timeout` set,
characters (a refused character outside quotes or unescaped in double quotes, an unclosed
quote, a character that does not print), form (a comment, `||`, an assignment, an empty
command) and each command no entry admits, by its first word. Then it names the shell
forms the list admits (`admitted_forms`, which a Claude Code fork's start note shares). A
refused call with no cause the guard can name gets the whole plain-pipeline rule instead.
The report command's refusal is headed by the `run_in_background` or `timeout` it hit,
then gives its form (`REPORT_REFUSAL`). A stamp of either
kind that does not read refuses every call. The guard fails closed:
`on_error = "deny"`, and a stamped session whose table lacks the guard refuses every
call by its stand-in (`guards.run.GuardRunner`, and the Claude runner's own copy).

Standard library at import; turns' shell reader is imported at use.
"""

from __future__ import annotations

import itertools
import json
import os
import re
import shutil
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

#: The variable a launch stamps a session's tool list in.
TOOLS_ENV = "MOXI_TURNS_TOOLS"
#: The variable a launch stamps calls reserved for its children in.
REFUSE_ENV = "MOXI_TURNS_REFUSE"
#: The tool-list guard's table id.
GUARD_ID = "turns.tool-list"
#: The stand-in's name on the leg (`stand_in`) for a stamped session whose table lacks the
#: guard.
STAND_IN = "tool_list"
#: The entry kinds of the form, beside `command:<words>`.
KINDS = ("read", "search", "edit", "codemode")
#: The prefix of a command entry.
COMMAND_PREFIX = "command:"
#: The prefix of an exact tool-name refusal.
TOOL_PREFIX = "tool:"
#: `read-only`, as a list.
READ_ONLY = ("read", "search")
#: The shell commands `read` and `search` admit, each as a command's first word.
READ_COMMANDS = ("cat", "head", "tail", "wc", "cut")
SEARCH_COMMANDS = ("grep", "ls")
#: Characters a plain pipeline never holds outside quotes.
REFUSED_CHARS = frozenset(";&<>(){}`$\\!")
#: The refusals.
REFUSAL = "not in this session's tool list: {tool}"
REPORT_REFUSAL = ("a report's text goes in one quoted argument: single quotes, or double "
                  "quotes with each backslash, dollar sign, backtick and double quote "
                  "backslash-escaped; the only other words are --finding, --done, and "
                  "--topic or --topics with a quoted or plain name; a quoted argument "
                  "may not start with a dash")
#: The causes a shell refusal names, each with the form that would pass, in the order it
#: names them; the command cause, which names each command, is built where it is found.
_BACKGROUND = "run it in the foreground: leave out run_in_background"
_TIMEOUT = "leave out timeout: a listed command runs under the harness's own"
_CHARACTERS = ("text holding ; & < > ( ) { } $ ` \\ ! goes inside quotes: single quotes, "
               "or double quotes with each backslash, dollar sign, backtick and double "
               "quote backslash-escaped")
_UNCLOSED = "close each quote"
_UNPRINTABLE = "write the command on one line, with no tab or control character"
_FORM = "use only a lone '|' between commands, with no comment and no assignment"
_NOT_TEXT = "the command must be text"
#: The whole rule, which a shell refusal gives when it hits no cause the guard can name.
_RULE = ("plain pipelines only: start each command with the bare words shown, not an "
         "executable path; use only '|' between commands, never ';', with no redirection, "
         "substitution, comment, or background operator")
BAD_STAMP = "this session's tool list does not read, so every call is refused"
BAD_REFUSE_STAMP = "this session's parent refusal list does not read, so every call is refused"
NO_GUARD = ("turns' tool-list guard didn't load, so this session's tool list can't be "
            "checked; nothing ran")
#: The refusal codes `list_problems` gives.
ENTRY = "tool-list-entry"
UNMAPPED = "tool-list-unmapped"
NOT_YET = "not-yet"

#: The marks of turns' shell reader a plain pipeline may hold: a glob and a tilde, which the
#: shell expands to names only. A lone `|` is the one operator.
_PLAIN_MARKS = frozenset({"glob", "tilde"})
#: A quoted part, by the one quoting rule the plain pipeline and the report command share:
#: a literal single-quoted part, or a double-quoted one whose shell-active characters are
#: backslash-escaped.
_QUOTED = r'''(?:'[^']*'|"(?:[^"\\$`]|\\["\\$`])*")'''
_QUOTED_RE = re.compile(_QUOTED)
#: The listed report command's leading words.
_REPORT_HEAD_RE = re.compile(r"[ \t]*moxi[ \t]+turns[ \t]+report")
#: One word of the report command: `--finding`, `--done`, `--topic`/`--topics` with a
#: quoted argument or a plain name, or a quoted argument, the report's text.
_REPORT_WORD_RE = re.compile(
    r"[ \t]+(?:--finding|--done|--topics?[ \t]+(?:(?P<value>" + _QUOTED
    + r")|[A-Za-z0-9_][A-Za-z0-9_.-]*)|(?P<text>" + _QUOTED + r"))(?=[ \t]|\Z)")
#: A negative number, which argparse reads as an argument, not an option.
_NEGATIVE_RE = re.compile(r"-\d+|-\d*\.\d+")


@dataclass(frozen=True)
class Column:
    """One harness's column of the map.

    `tools` maps `read`, `search`, `edit` and `codemode` to the tools each admits by name,
    and `always` to the bookkeeping tools every list admits. `shell` is the tool name of the
    shell call the shell part reads, None where the harness has no shell turns can read.
    `live` is false for a column written and not yet proven, whose lists are refused
    `not-yet`. `shell_reads` is whether `read` and `search` admit shell calls through the
    shell part; false where the harness's own tools do their work, so only a command
    entry reaches the shell."""

    harness: str
    tools: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    shell: str | None = "Bash"
    live: bool = True
    shell_reads: bool = True

    def named(self, kind: str) -> tuple[str, ...]:
        """The tools entry kind `kind` (or `always`) admits by name here."""
        return tuple(self.tools.get(kind, ()))

    #: `read-only`, as a list.
    read_only = READ_ONLY

    def problems(self, entries: Iterable[object]) -> list[tuple[str, str]]:
        """What refuses the list `entries` here, as `list_problems` gives it."""
        entries = list(entries)
        out = [(ENTRY, why) for why in map(entry_problem, entries) if why]
        if out:
            return out
        if not self.live:
            return [(NOT_YET, f"tool lists on {self.harness} are not built yet")]
        for entry in entries:
            kind = entry_kind(entry)
            if kind in ("read", "search") and not self.named(kind) \
                    and (self.shell is None or not self.shell_reads):
                out.append((UNMAPPED, f"{entry} needs a shell turns can read, and "
                                      f"{self.harness} has none here"))
            elif kind == "command" and self.shell is None:
                out.append((UNMAPPED, f"{entry} needs a shell turns can read, and "
                                      f"{self.harness} has none here"))
            elif kind == "edit" and not self.named("edit"):
                out.append((UNMAPPED, f"{self.harness} has no edit call turns maps"))
            elif kind == "codemode" and not self.named("codemode"):
                out.append((UNMAPPED, f"{self.harness} has no codemode tool turns maps"))
        return out

    def stamp(self, entries: Iterable[str], start_dir: str | os.PathLike | None) -> str:
        """The value of `TOOLS_ENV` for the list `entries` and the starting folder
        `start_dir` (`stamp`)."""
        return stamp(entries, start_dir)

    def allowed_tools(self, entries: Iterable[str]) -> tuple[str, ...]:
        """Every tool name the list `entries` admits a call of here, the shell's when an
        entry has a shell part: what a harness's flags allow by name. In first-seen
        order."""
        out: list[str] = list(self.named("always"))
        for entry in entries:
            kind = entry_kind(entry)
            if kind in KINDS:
                out.extend(self.named(kind))
            if kind in self.shell_kinds() and self.shell is not None:
                out.append(self.shell)
        return tuple(dict.fromkeys(out))

    def shell_kinds(self) -> tuple[str, ...]:
        """The entry kinds with a shell part here."""
        return ("read", "search", "command") if self.shell_reads else ("command",)

    def shell_entries(self, entries: Iterable[str]) -> list[str]:
        """The entries of `entries` the shell part reads here."""
        kinds = self.shell_kinds()
        return [e for e in entries if entry_kind(e) in kinds]


def _claude_shell(env: Mapping[str, str] | None) -> str | None:
    """Claude Code's shell call: `Bash`, except on Windows where no bash is found (Claude
    Code's `CLAUDE_CODE_GIT_BASH_PATH`, else `bash` on the path)."""
    if sys.platform != "win32":
        return "Bash"
    env = os.environ if env is None else env
    if env.get("CLAUDE_CODE_GIT_BASH_PATH") or shutil.which("bash"):
        return "Bash"
    return None


def tool_map(harness: str, *, env: Mapping[str, str] | None = None) -> Column | None:
    """The map's column for `harness`, None for a harness turns has no column for. `env`
    is the environment a launch runs in (this process's when None)."""
    if harness == "claude":
        return Column("claude", {"read": ("Read",), "search": ("Grep", "Glob"),
                                 "edit": ("Write", "Edit", "NotebookEdit"),
                                 "always": ("TodoWrite",)}, shell=_claude_shell(env))
    if harness == "codex":
        return Column("codex", {"read": (), "search": (), "edit": ("apply_patch",),
                                "always": ("update_plan",)}, shell="Bash", live=False)
    if harness == "pi":
        return Column("pi", {"read": ("read",), "search": ("grep", "find", "ls"),
                             "edit": ("write", "edit"), "codemode": ("codemode",),
                             "always": ("tool_search",)},
                      shell="bash", shell_reads=False)
    return None


# -- the form ----------------------------------------------------------------------------

def entry_kind(entry: object) -> str | None:
    """`read`, `search`, `edit`, `codemode` or `command` for an entry of the form, else
    None."""
    if not isinstance(entry, str):
        return None
    if entry in KINDS:
        return entry
    if entry.startswith(COMMAND_PREFIX) and command_words(entry):
        return "command"
    return None


def command_words(entry: str) -> list[str]:
    """A `command:<words>` entry's words, split at blanks; empty when it holds none."""
    return entry[len(COMMAND_PREFIX):].split() if entry.startswith(COMMAND_PREFIX) else []


def entry_problem(entry: object) -> str | None:
    """Why `entry` is outside the form, or None when it is an entry of it."""
    if entry_kind(entry) is not None:
        return None
    if isinstance(entry, str) and entry.startswith(COMMAND_PREFIX):
        return f"{entry!r} names no command words"
    return (f"{entry!r} is not an entry of the form: use read, search, edit, codemode "
            "or command:<words>")


def refuse_entry_problem(entry: object) -> str | None:
    """Why `entry` is outside the parent-refusal form, or None: a nonempty
    `command:<words>` entry or an exact, nonblank `tool:<name>` entry."""
    if isinstance(entry, str) and entry.startswith(COMMAND_PREFIX) and command_words(entry):
        return None
    if isinstance(entry, str) and entry.startswith(TOOL_PREFIX):
        name = entry[len(TOOL_PREFIX):]
        if name and not any(char.isspace() for char in name):
            return None
    return f"{entry!r} is not a parent refusal: use command:<words> or tool:<name>"


def list_problems(entries: Iterable[object], harness: str, *,
                  env: Mapping[str, str] | None = None) -> list[tuple[str, str]]:
    """What refuses the list `entries` on `harness`, as `(code, text)` pairs: `ENTRY` for
    an entry outside the form, `UNMAPPED` for one the map can't express there, `NOT_YET`
    for a column not yet live. Empty when the list runs there."""
    entries = list(entries)
    out = [(ENTRY, why) for why in map(entry_problem, entries) if why]
    if out:
        return out
    column = tool_map(harness, env=env)
    if column is None:
        return [(UNMAPPED, f"turns maps no tool list on {harness}")]
    return column.problems(entries)


# -- the stamp ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Stamp:
    """A session's tool list as its launch stamped it: the entries and the starting
    folder (None when the stamp names none)."""

    entries: tuple[str, ...]
    dir: str | None = None


@dataclass(frozen=True)
class ChildRefusals:
    """One child's preset name and the calls its parent reserves for it."""

    name: str
    entries: tuple[str, ...]


@dataclass(frozen=True)
class RefuseStamp:
    """The children whose calls are refused in their parent session."""

    children: tuple[ChildRefusals, ...]


def stamp(entries: Iterable[str], start_dir: str | os.PathLike | None) -> str:
    """The value of `TOOLS_ENV` for the list `entries` and the starting folder
    `start_dir`."""
    data: dict[str, object] = {"list": list(entries)}
    if start_dir is not None:
        data["dir"] = os.fspath(start_dir)
    return json.dumps(data, separators=(",", ":"))


def read_stamp(value: object) -> Stamp | None:
    """The stamp `value` holds, or None when it does not read: not a JSON object with a
    `list` of entries of the form, and a `dir` that is text when given."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        data = json.loads(value)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    entries = data.get("list")
    start_dir = data.get("dir")
    if not isinstance(entries, list) or any(entry_problem(e) for e in entries):
        return None
    if start_dir is not None and not isinstance(start_dir, str):
        return None
    return Stamp(tuple(entries), start_dir)


def refuse_stamp(children: Iterable[tuple[str, Iterable[str]]]) -> str:
    """The value of `REFUSE_ENV` for `(child name, entries)` pairs."""
    data = {"children": [
        {"name": str(name), "list": list(entries)} for name, entries in children
    ]}
    return json.dumps(data, separators=(",", ":"))


def read_refuse_stamp(value: object) -> RefuseStamp | None:
    """The parent-refusal stamp in `value`, or None when it does not read."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        data = json.loads(value)
    except ValueError:
        return None
    children = data.get("children") if isinstance(data, dict) else None
    if not isinstance(children, list):
        return None
    out: list[ChildRefusals] = []
    for child in children:
        if not isinstance(child, dict):
            return None
        name, entries = child.get("name"), child.get("list")
        if not isinstance(name, str) or not name or not isinstance(entries, list) \
                or not entries or any(refuse_entry_problem(entry) for entry in entries):
            return None
        out.append(ChildRefusals(name, tuple(entries)))
    return RefuseStamp(tuple(out)) if out else None


def refused_command(env: Mapping[str, str] | None, words: str | Iterable[str]) -> str | None:
    """The name of the child whose refusal in the session's refuse stamp covers the
    command `words` (a string split at blanks, or its words), or None.

    `env` is the session's environment, read for `REFUSE_ENV`. A `command:<words>` entry
    covers the command exactly when the guard (`judge`) would refuse it run as a plain
    shell command, read by the guard's own word rules: the entry's words start the
    command (`command:moxi memory` covers `moxi memory search`), its first word and the
    command's compared by executable name (a path's last part, without `.exe`), past
    known launchers (`uv run`, `uvx`, `python -m`, `xargs`) and option words between.
    A `tool:<name>` entry covers no command. No stamp, or a stamp that does not read,
    answers None. This is what a module asks before its text tells a session to run a
    command."""
    the_stamp = read_refuse_stamp((env or {}).get(REFUSE_ENV))
    if the_stamp is None:
        return None
    found = _unwrapped_command(list(words.split() if isinstance(words, str) else words))
    if not found:
        return None
    for child in the_stamp.children:
        for entry in child.entries:
            entry_words = tuple(command_words(entry))
            if entry_words and _command_prefix(found, entry_words):
                return child.name
    return None


def stamped(env: Mapping[str, str]) -> bool:
    """Whether a session runs the tool-list guard: its launch stamped `TOOLS_ENV` or
    `REFUSE_ENV`. `env` is the session's environment, read once at its start."""
    return any((env or {}).get(name, "").strip() for name in (TOOLS_ENV, REFUSE_ENV))


# -- the shell part ----------------------------------------------------------------------

@dataclass(frozen=True)
class _Scan:
    """Shell text scanned from its start by the quoting rule: the spans of its quoted
    parts, and what of it the rule refuses. Text that scans whole refuses nothing."""

    quoted: tuple[tuple[int, int], ...]
    #: A refused character outside quotes, or an unescaped `$`, backtick or `\` inside
    #: double quotes.
    refused: bool
    unclosed: bool
    unprintable: bool

    def whole(self) -> bool:
        """Whether the text scans whole."""
        return not (self.refused or self.unclosed or self.unprintable)

    def inside(self, position: int) -> bool:
        """Whether `position` lies inside a quoted part."""
        return any(start <= position < end for start, end in self.quoted)


def _scan(text: str) -> _Scan:
    """`text` scanned once from its start: blanks, a lone `|`, a quoted part (`_QUOTED`),
    or bare characters that are none of `REFUSED_CHARS`, a quote or a blank. Past a part
    the rule refuses it scans on, so every cause in the text is found."""
    quoted: list[tuple[int, int]] = []
    refused = unclosed = False
    position, end = 0, len(text)
    while position < end:
        char = text[position]
        if char not in "'\"":
            refused = refused or char in REFUSED_CHARS
            position += 1
            continue
        part = _QUOTED_RE.match(text, position)
        if part is not None:
            quoted.append((position, part.end()))
            position = part.end()
            continue
        close = _double_close(text, position) if char == '"' else -1
        if close < 0:
            unclosed = True
            quoted.append((position, end))
            break
        refused = True
        quoted.append((position, close + 1))
        position = close + 1
    return _Scan(tuple(quoted), refused=refused, unclosed=unclosed,
                 unprintable=not text.isprintable())


def _double_close(text: str, start: int) -> int:
    """Where the double-quoted part that opens at `start` closes, as `sh` reads it, or -1
    when it never closes."""
    position = start + 1
    while position < len(text):
        char = text[position]
        if char == '"':
            return position
        position += 2 if char == "\\" else 1
    return -1


def _lone_pipe(command: str, mark) -> bool:
    """Whether the shell reader's `mark` is a lone `|` between commands."""
    return mark.kind == "operator" and command[mark.position] == "|" \
        and command[mark.position + 1:mark.position + 2] not in ("|", "&")


def plain_pipeline(command: object) -> list[list[str]] | None:
    """The commands of shell text `command` as word lists when it reads whole as a plain
    pipeline, else None. See the module's docstring."""
    if not isinstance(command, str) or not command.strip():
        return None
    scan = _scan(command)
    if not scan.whole():
        return None
    from .guards.shell import read_shell

    read = read_shell(command)
    for mark in read.marks:
        if mark.kind in _PLAIN_MARKS or scan.inside(mark.position) \
                or _lone_pipe(command, mark):
            continue
        return None
    out: list[list[str]] = []
    for one in read.commands:
        argv = [w.text for w in one.words]
        if not argv or "=" in argv[0]:
            return None
        out.append(argv)
    return out or None


def _command_admitted(argv: list[str], entries: Iterable[str]) -> bool:
    for entry in entries:
        kind = entry_kind(entry)
        if kind == "read" and argv[0] in READ_COMMANDS:
            return True
        if kind == "search" and argv[0] in SEARCH_COMMANDS:
            return True
        if kind == "command":
            words = command_words(entry)
            if argv[:len(words)] == words:
                return True
    return False


def _report_admitted(command: object, entries: Iterable[str]) -> bool:
    """Whether `command` is the report command with at most one safe quoted text argument
    and its finding words, no quoted argument reading as an option."""
    if not isinstance(command, str):
        return False
    report = ("moxi", "turns", "report")
    if not any(tuple(command_words(entry)) == report for entry in entries):
        return False
    end = len(command.rstrip(" \t"))
    head = _REPORT_HEAD_RE.match(command, 0, end)
    if head is None:
        return False
    at, words, texts = head.end(), 0, 0
    while at < end:
        word = _REPORT_WORD_RE.match(command, at, end)
        if word is None:
            return False
        quoted = word.group("value") or word.group("text")
        if quoted is not None and _reads_as_option(quoted[1:-1]):
            return False
        texts += word.group("text") is not None
        at, words = word.end(), words + 1
    return words > 0 and texts <= 1


def _reads_as_option(argument: str) -> bool:
    """Whether argparse could read the quoted `argument` as an option, such as `--file`,
    a prefix of one, or `--file=PATH`. A dash followed by a space, or a negative number,
    stays an argument."""
    return (argument.startswith("-") and not argument.startswith("- ")
            and _NEGATIVE_RE.fullmatch(argument) is None)


def report_attempt(command: object, entries: Iterable[str]) -> bool:
    """Whether text appears to invoke the listed report command."""
    if not isinstance(command, str):
        return False
    report = ("moxi", "turns", "report")
    if not any(tuple(command_words(entry)) == report for entry in entries):
        return False
    return command.lstrip().startswith("moxi turns report")


def report_admitted(tool_input: Mapping[str, object], entries: Iterable[str]) -> bool:
    """Whether a shell call with `tool_input` is the listed report command in its one safe
    quoted form, with no backgrounding or custom timeout."""
    if tool_input.get("run_in_background") or tool_input.get("timeout") is not None:
        return False
    return _report_admitted(tool_input.get("command"), entries)


def shell_admits(tool_input: Mapping[str, object], entries: Iterable[str]) -> bool:
    """Whether a shell call with input `tool_input` is admitted by the shell part of the
    list `entries`."""
    if tool_input.get("run_in_background") or tool_input.get("timeout") is not None:
        return False
    entries = list(entries)
    if report_attempt(tool_input.get("command"), entries):
        return _report_admitted(tool_input.get("command"), entries)
    commands = plain_pipeline(tool_input.get("command"))
    if commands is None:
        return False
    return all(_command_admitted(argv, entries) for argv in commands)


def admitted_forms(entries: Iterable[str]) -> str:
    """The shell forms the list `entries` admits, in list order and joined by `; `:
    `read` and `search` with the commands they admit, a command entry as its bare words;
    `none` when no entry admits a shell call (`edit` admits none)."""
    forms = []
    for entry in entries:
        kind = entry_kind(entry)
        if kind == "read":
            forms.append("read (" + ", ".join(READ_COMMANDS) + ")")
        elif kind == "search":
            forms.append("search (" + ", ".join(SEARCH_COMMANDS) + ")")
        elif kind == "command":
            forms.append(" ".join(command_words(entry)))
    return "; ".join(forms) if forms else "none"


def _field_causes(tool_input: Mapping[str, object]) -> list[str]:
    """The causes a shell call's own fields hit: background, then timeout."""
    causes = []
    if tool_input.get("run_in_background"):
        causes.append(_BACKGROUND)
    if tool_input.get("timeout") is not None:
        causes.append(_TIMEOUT)
    return causes


def _shell_causes(tool_input: Mapping[str, object], entries: Iterable[str]) -> list[str]:
    """Every cause a refused shell call hit, in order (background, timeout, characters,
    form, each command no entry admits), each with the form that would pass. Found apart
    from the admit decision: the fields from the call's input, the characters from the
    scan, the rest from what turns' shell reader reads, which it reads even when the scan
    fails."""
    causes = _field_causes(tool_input)
    command = tool_input.get("command")
    if not isinstance(command, str):
        return [*causes, _NOT_TEXT]
    if not command.strip():
        return [*causes, _FORM]
    scan = _scan(command)
    causes += [cause for hit, cause in ((scan.refused, _CHARACTERS),
                                        (scan.unclosed, _UNCLOSED),
                                        (scan.unprintable, _UNPRINTABLE)) if hit]
    from .guards.shell import read_shell

    read = read_shell(command)
    form = any(_form_mark(command, mark, scan) for mark in read.marks)
    entries = list(entries)
    unadmitted: list[str] = []
    before = ""
    for one in read.commands:
        argv = [w.text for w in one.words]
        if not argv:
            # Empty beside a `|`; one beside `;` or `&` is the characters cause's.
            form = form or "|" in (before, one.ended_by)
            before = one.ended_by
            continue
        before = one.ended_by
        if "=" in argv[0]:
            form = True
        rest = list(itertools.dropwhile(lambda word: "=" in word, argv))
        rest = list(itertools.dropwhile(_refused_only, rest))
        if rest and not _command_admitted(rest, entries) and rest[0] not in unadmitted:
            unadmitted.append(rest[0])
    if form:
        causes.append(_FORM)
    if unadmitted:
        verb = "is not an admitted command" if len(unadmitted) == 1 \
            else "are not admitted commands"
        causes.append(f"{', '.join(unadmitted)} {verb}; start each command with the bare "
                      "words shown, not an executable path")
    return causes


def _form_mark(command: str, mark, scan: _Scan) -> bool:
    """Whether the shell reader's `mark` refuses the text for its form (a comment, `||`)
    and not for a character the characters cause names."""
    if mark.kind in _PLAIN_MARKS or mark.kind == "unclosed" or scan.inside(mark.position) \
            or _lone_pipe(command, mark):
        return False
    char = command[mark.position:mark.position + 1]
    return bool(char) and char.isprintable() and char not in REFUSED_CHARS


def _refused_only(word: str) -> bool:
    """Whether `word` is made of refused characters alone (`{`, `!`), which the
    characters cause names."""
    return bool(word) and all(char in REFUSED_CHARS for char in word)


def _shell_refusal(tool: str, entries: Iterable[str],
                   tool_input: Mapping[str, object]) -> str:
    """A shell refusal that names every cause the call hit, then the admitted forms; the
    whole plain-pipeline rule when it hit no cause the guard can name."""
    entries = list(entries)
    causes = _shell_causes(tool_input, entries)
    if not causes:
        return (f"{REFUSAL.format(tool=tool)}; admitted shell forms ({_RULE}): "
                + admitted_forms(entries))
    return (f"{REFUSAL.format(tool=tool)}; " + "; ".join(causes)
            + "; admitted shell forms: " + admitted_forms(entries))


def _report_refusal(tool_input: Mapping[str, object]) -> str:
    """The report command's refusal, headed by the field causes it hit."""
    return "; ".join([*_field_causes(tool_input), REPORT_REFUSAL])


# -- the parent refusal -----------------------------------------------------------------

def _command_name(word: str) -> str:
    """A command word's portable executable name: its basename, without `.exe`."""
    name = re.split(r"[/\\]", word)[-1]
    return name[:-4] if name.lower().endswith(".exe") else name


def _unwrapped_command(words: list[str]) -> list[str]:
    """`words` past the known launchers that put another command after themselves."""
    out = list(words)
    while out:
        name = _command_name(out[0])
        if name == "uv" and len(out) > 1 and out[1] == "run":
            out = out[2:]
        elif name == "uvx":
            out = out[1:]
        elif re.fullmatch(r"python(?:\d+(?:\.\d+)*)?", name, re.IGNORECASE) \
                and len(out) > 1 and out[1] == "-m":
            out = out[2:]
        elif name == "xargs":
            out = out[1:]
        else:
            break
    if out:
        out[0] = _command_name(out[0])
    return out


def _command_prefix(found: list[str], wanted: tuple[str, ...]) -> bool:
    """Whether `found` starts with `wanted`, ignoring option words between its words."""
    if not wanted:
        return False
    expected = (_command_name(wanted[0]), *wanted[1:])
    position = 0
    for word in found:
        if word == expected[position]:
            position += 1
            if position == len(expected):
                return True
        elif not word.startswith("-"):
            return False
    return False


def _starts_with(command, words: tuple[str, ...], *, dialect: str) -> bool:
    """Whether the command the shell reader found starts with `words`, past assignments,
    reserved words, known launchers and option words."""
    from .guards.shell import command_word_index

    position = command_word_index(command, dialect=dialect)
    if position is None:
        return False
    found = _unwrapped_command([word.text for word in command.words[position:]])
    return _command_prefix(found, words)


def _text_holds_words(text: str, words: tuple[str, ...]) -> bool:
    """Whether unreadable shell `text` holds `words` as whitespace-separated words."""
    phrase = r"[ \t\r\n]+".join(re.escape(word) for word in words)
    return re.search(r"(?<![A-Za-z0-9_])" + phrase + r"(?![A-Za-z0-9_])", text) is not None


def _shell_starts_with(text: object, words: tuple[str, ...], *, dialect: str = "sh",
                       depth: int = 0) -> bool:
    """Whether shell `text` runs a command starting with `words`, including commands in
    substitutions and shell scripts. An unclosed read falls back to its text."""
    if not isinstance(text, str) or not text.strip():
        return False
    if depth >= 32:
        return _text_holds_words(text, words)
    from .guards.shell import read_shell, shell_scripts

    shell_text = read_shell(text, dialect=dialect)
    unreadable = any(mark.kind == "unclosed" for mark in shell_text.marks)
    if unreadable and _text_holds_words(text, words):
        return True
    for command in shell_text.commands:
        if _starts_with(command, words, dialect=dialect):
            return True
        nested = [sub for word in command.words for sub in word.subs]
        for redirect in command.redirects:
            if redirect.target is not None:
                nested.extend(redirect.target.subs)
            nested.extend(redirect.subs)
        if any(_shell_starts_with(sub, words, dialect=dialect, depth=depth + 1)
               for sub in nested):
            return True
    return any(_shell_starts_with(script.text, words, dialect=script.dialect,
                                  depth=depth + 1)
               for script in shell_scripts(shell_text, dialect=dialect))


#: The shell tool names a `command:` refusal reads, lowercased: Claude Code's `Bash` and
#: `PowerShell`, Pi's `bash` and `powershell`, and a harness's plain `shell`.
_SHELL_TOOLS = frozenset({"bash", "powershell", "shell"})


def _refused_entry(call, the_stamp: RefuseStamp) -> tuple[str, str] | None:
    """The `(child, entry)` that refuses `call`, or None."""
    tool = str(getattr(call, "tool", "") or "")
    command = (call.input or {}).get("command")
    dialect = "powershell" if tool.lower() == "powershell" else "sh"
    shell_tool = tool.lower() in _SHELL_TOOLS
    for child in the_stamp.children:
        for entry in child.entries:
            if entry.startswith(TOOL_PREFIX) and tool == entry[len(TOOL_PREFIX):]:
                return child.name, entry
            if shell_tool and entry.startswith(COMMAND_PREFIX):
                words = tuple(command_words(entry))
                if _shell_starts_with(command, words, dialect=dialect):
                    return child.name, entry
    return None


def _parent_refusal(child: str, entry: str) -> str:
    """The refusal line for an act reserved for `child`."""
    return (f"{entry} is refused while child {child} is on: ask it with "
            f"`moxi launcher child {child} \"<what>\"`")


# -- the judge ---------------------------------------------------------------------------

def _inside(path: str, base: str, start_dir: str, *, pi: bool = False) -> bool:
    """Whether `path`, joined to `base`, lies inside `start_dir`: a Claude Code path with
    its `~` expanded; a Pi path, already read by the core's reader, with its `..` taken before any
    link is followed, as Node's `path.resolve` takes it before Pi writes."""
    if pi:
        full = os.path.normpath(os.path.join(base, path))
    else:
        full = os.path.join(base, os.path.expanduser(path))
    full = os.path.realpath(full)
    root = os.path.realpath(start_dir)
    try:
        common = os.path.commonpath([os.path.normcase(full), os.path.normcase(root)])
    except ValueError:
        return False
    return common == os.path.normcase(root)


def _edit_paths(call) -> list[str] | None:
    """The paths a write call touches, or None when it names none it can read."""
    from .guards import touched_files

    if getattr(call, "tool", None) == "NotebookEdit":
        path = (call.input or {}).get("notebook_path")
        return [path] if isinstance(path, str) and path else None
    paths = [t.path for t in touched_files(call)]
    if getattr(call, "harness", None) == "pi":
        from moxi.paths import pi_path

        try:
            return [pi_path(p, getattr(call, "env", None), tool=True) for p in paths] or None
        except LookupError:
            return None
    return paths or None


def admits(call, the_stamp: Stamp, column: Column) -> bool:
    """Whether the list `the_stamp` holds admits `call` (a `ToolCall`) on `column`."""
    tool = call.tool
    entries = the_stamp.entries
    if tool in column.named("always"):
        return True
    kinds = {entry_kind(e) for e in entries}
    for kind in ("read", "search", "codemode"):
        if kind in kinds and tool in column.named(kind):
            return True
    if "edit" in kinds and tool in column.named("edit"):
        start_dir = the_stamp.dir or call.cwd
        paths = _edit_paths(call)
        if not start_dir or not paths:
            return False
        base = call.cwd or start_dir
        pi = call.harness == "pi"
        return all(_inside(p, base, start_dir, pi=pi) for p in paths)
    shell_entries = column.shell_entries(entries)
    if column.shell is not None and tool == column.shell and shell_entries:
        return shell_admits(call.input or {}, shell_entries)
    return False


def judge(call):
    """The judge of `turns.tool-list`: refuse a call reserved for a child, then refuse
    every call the session's admit list does not admit."""
    from .guards import Deny

    env = call.env or {}
    refuse_value = env.get(REFUSE_ENV)
    if isinstance(refuse_value, str) and refuse_value.strip():
        refuse_rules = read_refuse_stamp(refuse_value)
        if refuse_rules is None:
            return Deny(BAD_REFUSE_STAMP)
        found = _refused_entry(call, refuse_rules)
        if found is not None:
            return Deny(_parent_refusal(*found))
    tool_value = env.get(TOOLS_ENV)
    if not isinstance(tool_value, str) or not tool_value.strip():
        return None
    the_stamp = read_stamp(tool_value)
    if the_stamp is None:
        return Deny(BAD_STAMP)
    column = tool_map(call.harness, env=call.env)
    if column is None or not admits(call, the_stamp, column):
        tool_input = call.input or {}
        if column is not None and call.tool == column.shell \
                and report_attempt(tool_input.get("command"), the_stamp.entries):
            return Deny(_report_refusal(tool_input))
        if column is not None and call.tool == column.shell:
            return Deny(_shell_refusal(call.tool, column.shell_entries(the_stamp.entries),
                                       tool_input))
        return Deny(REFUSAL.format(tool=call.tool))
    return None


__all__ = ["TOOLS_ENV", "REFUSE_ENV", "GUARD_ID", "STAND_IN", "KINDS", "COMMAND_PREFIX",
           "TOOL_PREFIX", "READ_ONLY",
           "READ_COMMANDS", "SEARCH_COMMANDS", "REFUSED_CHARS", "REFUSAL",
           "REPORT_REFUSAL", "BAD_STAMP", "BAD_REFUSE_STAMP",
           "NO_GUARD", "ENTRY", "UNMAPPED", "NOT_YET", "Column", "tool_map", "entry_kind",
           "command_words", "entry_problem", "refuse_entry_problem", "list_problems",
           "Stamp", "ChildRefusals", "RefuseStamp", "stamp", "read_stamp", "refuse_stamp",
           "read_refuse_stamp", "refused_command", "stamped", "plain_pipeline",
           "report_admitted", "report_attempt", "shell_admits", "admitted_forms", "admits",
           "judge"]
