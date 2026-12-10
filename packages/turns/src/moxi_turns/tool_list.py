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
when its text reads whole as a plain pipeline (`plain_pipeline`: every character prints,
none of `REFUSED_CHARS`, and turns' shell reader gives no mark but a glob, a tilde and a
lone `|` between commands, so no redirection, substitution, chaining, comment or
background), and every command of the pipeline is admitted by an entry: `read` admits
`READ_COMMANDS`, `search` admits `SEARCH_COMMANDS`, and `command:<words>` a command whose
leading words are those words. A call that asks to run in the background or with a
timeout of its own (`run_in_background`, `timeout`) is not admitted, nor one whose
command is not text. One narrow exception lets the listed `moxi turns report` command
take exactly one quoted argument. A single-quoted argument keeps the old form. A
double-quoted argument may hold apostrophes and uses a backslash before a backslash,
dollar sign, backtick or double quote so the shell treats it as report text. No other
command or argument may follow it.

**Paths.** `edit` admits a write call only when every file it touches (`touched_files`,
and a `NotebookEdit`'s `notebook_path`) resolves, against the call's directory, inside
the session's starting folder. A Pi path is first read as Pi reads it (`_pi_path`): its
odd spaces made plain, one leading `@` dropped, on Windows a Git Bash, MSYS, Cygwin or WSL
drive path made the drive's, a leading `~` placed in Pi's home (`USERPROFILE` on Windows,
else `HOME`), and a `file://` URL made its path as Node's URL parser and `fileURLToPath`
make it (`_pi_file_path`); one Pi can't make a path of is not admitted. Its `..` is taken
before any link is followed, as Node's `path.resolve` takes it before Pi writes.

**The guard.** `turns.tool-list` covers every call of every harness whose column is live
(Claude Code and Pi), main loop and agents alike. It runs in a session whose launch stamped `TOOLS_ENV`
(`MOXI_TURNS_TOOLS`) with a JSON object, `{"list": [entries], "dir": "<starting
folder>"}` (`stamp`), and refuses every call the list does not admit with
`not in this session's tool list: <tool>`. A refused shell call also names the shell
forms the list admits (`admitted_forms`, which a Claude Code fork's start note shares). A
stamp that does not read refuses every call. It fails closed:
`on_error = "deny"`, and a stamped session whose table lacks the guard refuses every
call by its stand-in (`guards.run.GuardRunner`, and the Claude runner's own copy).

Standard library at import; turns' shell reader is imported at use.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import urllib.parse
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

#: The variable a launch stamps a session's tool list in.
TOOLS_ENV = "MOXI_TURNS_TOOLS"
#: The tool-list guard's table id.
GUARD_ID = "turns.tool-list"
#: The stand-in's name on the leg (`stand_in`) for a stamped session whose table lacks the
#: guard.
STAND_IN = "tool_list"
#: The entry kinds of the form, beside `command:<words>`.
KINDS = ("read", "search", "edit", "codemode")
#: The prefix of a command entry.
COMMAND_PREFIX = "command:"
#: `read-only`, as a list.
READ_ONLY = ("read", "search")
#: The shell commands `read` and `search` admit, each as a command's first word.
READ_COMMANDS = ("cat", "head", "tail", "wc", "cut")
SEARCH_COMMANDS = ("grep", "ls")
#: Characters a plain pipeline never holds, quoted or not.
REFUSED_CHARS = frozenset(";&<>(){}`$\\!")
#: The refusals.
REFUSAL = "not in this session's tool list: {tool}"
REPORT_REFUSAL = ("a report's text goes in one quoted argument: single quotes, or double "
                  "quotes with each backslash, dollar sign, backtick and double quote "
                  "backslash-escaped")
BAD_STAMP = "this session's tool list does not read, so every call is refused"
NO_GUARD = ("turns' tool-list guard didn't load, so this session's tool list can't be "
            "checked; nothing ran")
#: The refusal codes `list_problems` gives.
ENTRY = "tool-list-entry"
UNMAPPED = "tool-list-unmapped"
NOT_YET = "not-yet"

#: The marks of turns' shell reader a plain pipeline may hold: a glob and a tilde, which the
#: shell expands to names only. A lone `|` is the one operator.
_PLAIN_MARKS = frozenset({"glob", "tilde"})
#: A listed report command with one literal single-quoted argument, or one double-quoted
#: argument whose shell-active characters are backslash-escaped.
_REPORT_COMMAND_RE = re.compile(
    r'''^[ \t]*moxi[ \t]+turns[ \t]+report[ \t]+(?:'[^']*'|"(?:[^"\\$`]|\\["\\$`])*")[ \t]*\Z''')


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


def stamped(env: Mapping[str, str]) -> bool:
    """Whether a session runs the tool-list guard: its launch stamped `TOOLS_ENV`. `env` is
    the session's environment, read once at its start."""
    return bool((env or {}).get(TOOLS_ENV, "").strip())


# -- the shell part ----------------------------------------------------------------------

def plain_pipeline(command: object) -> list[list[str]] | None:
    """The commands of shell text `command` as word lists when it reads whole as a plain
    pipeline, else None. See the module's docstring."""
    if not isinstance(command, str) or not command.strip():
        return None
    if not command.isprintable() or any(c in REFUSED_CHARS for c in command):
        return None
    from .guards.shell import read_shell

    read = read_shell(command)
    for mark in read.marks:
        if mark.kind in _PLAIN_MARKS:
            continue
        if mark.kind == "operator" and command[mark.position] == "|" \
                and command[mark.position + 1:mark.position + 2] != "|":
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
    """Whether `command` is the report command with its one safe quoted text argument."""
    if not isinstance(command, str):
        return False
    report = ("moxi", "turns", "report")
    if not any(tuple(command_words(entry)) == report for entry in entries):
        return False
    return _REPORT_COMMAND_RE.fullmatch(command) is not None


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


def _shell_refusal(tool: str, entries: Iterable[str]) -> str:
    """A shell refusal that names its plain-pipeline rule and admitted forms."""
    rule = ("plain pipelines only: start each command with the bare words shown, not "
            "an executable path; use only '|' between commands, never ';', with no "
            "redirection, substitution, comment, or background operator")
    return (f"{REFUSAL.format(tool=tool)}; admitted shell forms ({rule}): "
            + admitted_forms(entries))


# -- the judge ---------------------------------------------------------------------------

def _inside(path: str, base: str, start_dir: str, *, pi: bool = False) -> bool:
    """Whether `path`, joined to `base`, lies inside `start_dir`: a Claude Code path with
    its `~` expanded; a Pi path, already read by `_pi_path`, with its `..` taken before any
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


#: The spaces Pi reads in a path as a plain space.
_PI_SPACES = dict.fromkeys((0xA0, *range(0x2000, 0x200B), 0x202F, 0x205F, 0x3000), " ")
#: A Git Bash, MSYS, Cygwin or WSL drive path, which Pi reads on Windows as the drive's.
_PI_SHELL_DRIVE = re.compile(r"/(?:mnt/|cygdrive/)?([a-zA-Z])(?:/(.*))?", re.DOTALL)


def _pi_home(env: Mapping[str, str] | None) -> str:
    """Pi's home, as Node's `os.homedir()` finds it: `USERPROFILE` on Windows, else
    `HOME`, from `env`; else this account's."""
    env = os.environ if env is None else env
    return env.get("USERPROFILE" if sys.platform == "win32" else "HOME") \
        or os.path.expanduser("~")


def _pi_path(value: str, env: Mapping[str, str] | None) -> str | None:
    """A Pi `write` or `edit` path as Pi 1.9.0 reads it before it joins it to the working
    directory: odd spaces made plain, one leading `@` dropped, on Windows a shell drive
    path (`/c/x`, `/mnt/c/x`, `/cygdrive/c/x`) made `C:\\x`, a leading `~` placed in Pi's
    home, else a `file://` URL made its path (`_pi_file_path`). None for a URL Pi can't
    make a path of."""
    windows = sys.platform == "win32"
    value = value.translate(_PI_SPACES)
    if value.startswith("@"):
        value = value[1:]
    if windows and value.startswith("/") and not value.startswith("//") \
            and "\\" not in value:
        found = _PI_SHELL_DRIVE.fullmatch(value)
        if found:
            value = found[1].upper() + ":\\" + (found[2] or "").replace("/", "\\")
    if value == "~" or value.startswith("~/") or (windows and value.startswith("~\\")):
        return os.path.join(_pi_home(env), value[2:])
    if value.startswith("file://"):
        return _pi_file_path(value[len("file://"):], windows=windows)
    return value


#: What Node's URL parser drops from a URL's end: a control character or a space.
_URL_TRAILING = "".join(map(chr, range(0x21)))
#: A host Node's URL parser refuses: one holding a forbidden domain code point.
_URL_BAD_HOST = re.compile(r"[\x00-\x20\x7f#%/:<>?@\[\\\]^|]")
#: A Windows drive letter as a URL reads one, `C:` or `C|`.
_URL_DRIVE = re.compile(r"[a-zA-Z][:|]")


def _url_host(given: str) -> str | None:
    """A `file:` URL's host as Node's URL parser reads it: percent escapes decoded, a name
    mapped to lower-case ASCII (IDNA), `localhost` read as no host; None where the parser
    refuses it."""
    if not given:
        return ""
    if given.startswith("["):
        return given.lower() if given.endswith("]") else None
    try:
        host = urllib.parse.unquote_to_bytes(given).decode("utf-8")
        host = (host if host.isascii() else host.encode("idna").decode("ascii")).lower()
    except UnicodeError:
        return None
    if not host or _URL_BAD_HOST.search(host):
        return None
    return "" if host == "localhost" else host


def _pi_file_path(rest: str, *, windows: bool) -> str | None:
    """The path a `file://` URL names, given what follows `file://`, as Node reads it.
    First its URL parser: a trailing control character or space dropped, every tab, LF
    and CR removed, a backslash a separator on every system, the host read by `_url_host`
    or, when it is a drive letter, taken as the path's first segment, and `.` and `..`
    segments (escaped too) removed, never past a leading drive. Then `fileURLToPath`:
    percent escapes decoded, on Windows a host a share. None where Node refuses the URL (a
    host off Windows, an escaped separator or a bad escape, on Windows a path with no drive
    and no host)."""
    rest = re.sub(r"[\t\n\r]", "", rest.rstrip(_URL_TRAILING)).replace("\\", "/")
    rest = re.split(r"[?#]", rest, maxsplit=1)[0]
    host, slash, path = rest.partition("/")
    if _URL_DRIVE.fullmatch(host):
        host, path = "", host + slash + path
    else:
        host = _url_host(host)
        if host is None:
            return None
    segments: list[str] = []
    parts = path.split("/")
    for n, part in enumerate(parts):
        last = n == len(parts) - 1
        if part.lower() in ("..", ".%2e", "%2e.", "%2e%2e"):
            if segments and not (len(segments) == 1
                                 and re.fullmatch(r"[a-zA-Z]:", segments[0])):
                segments.pop()
            if last:
                segments.append("")
        elif part.lower() in (".", "%2e"):
            if last:
                segments.append("")
        else:
            if not segments and _URL_DRIVE.fullmatch(part):
                part = part[0] + ":"
            segments.append(part)
    path = "/" + "/".join(segments)
    if not windows and host:
        return None
    bad = r"%(?![0-9a-fA-F]{2})|%2[fF]|%5[cC]" if windows else r"%(?![0-9a-fA-F]{2})|%2[fF]"
    if re.search(bad, path):
        return None
    try:
        path = urllib.parse.unquote(path, errors="strict")
    except UnicodeDecodeError:
        return None
    if not windows:
        return path
    path = path.replace("/", "\\")
    if host:
        return "\\\\" + host + path
    return path[1:] if re.match(r"\\[a-zA-Z]:", path) else None


def _edit_paths(call) -> list[str] | None:
    """The paths a write call touches, or None when it names none it can read."""
    from .guards import touched_files

    if getattr(call, "tool", None) == "NotebookEdit":
        path = (call.input or {}).get("notebook_path")
        return [path] if isinstance(path, str) and path else None
    paths = [t.path for t in touched_files(call)]
    if getattr(call, "harness", None) == "pi":
        read = [_pi_path(p, getattr(call, "env", None)) for p in paths]
        return None if any(p is None for p in read) else read or None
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
    """The judge of `turns.tool-list`: refuse every call the session's list does not
    admit."""
    from .guards import Deny

    the_stamp = read_stamp((call.env or {}).get(TOOLS_ENV))
    if the_stamp is None:
        return Deny(BAD_STAMP)
    column = tool_map(call.harness, env=call.env)
    if column is None or not admits(call, the_stamp, column):
        if column is not None and call.tool == column.shell \
                and report_attempt((call.input or {}).get("command"), the_stamp.entries):
            return Deny(REPORT_REFUSAL)
        if column is not None and call.tool == column.shell:
            return Deny(_shell_refusal(call.tool, column.shell_entries(the_stamp.entries)))
        return Deny(REFUSAL.format(tool=call.tool))
    return None


__all__ = ["TOOLS_ENV", "GUARD_ID", "STAND_IN", "KINDS", "COMMAND_PREFIX", "READ_ONLY",
           "READ_COMMANDS", "SEARCH_COMMANDS", "REFUSED_CHARS", "REFUSAL",
           "REPORT_REFUSAL", "BAD_STAMP",
           "NO_GUARD", "ENTRY", "UNMAPPED", "NOT_YET", "Column", "tool_map", "entry_kind",
           "command_words", "entry_problem", "list_problems", "Stamp", "stamp",
           "read_stamp", "stamped", "plain_pipeline", "report_admitted", "report_attempt",
           "shell_admits", "admitted_forms", "admits", "judge"]
