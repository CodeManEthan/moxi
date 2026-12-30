r"""What a session past its limit may still do: hand off, commit, return.

`allowed(tool, tool_input, cwd, *, handoff_roots, work_roots, commands, home)` answers
`(True, "")` for a call that wraps the work up and `(False, reason)` for anything else,
the reason short and naming the rule that refused it. It reaches turns at use, for its
shell reader, and runs no subprocess and reads or writes no file; its only contact with
the filesystem is on the paths it judges: `os.path.realpath`, and for a new words file
whether it or a link is there. The ceiling (`moxi_usage.ceiling`) asks it for every call
of an agent whose hard marker has latched, after its own return-tool check, so the return
tools are not handled here; the stop (`moxi_usage.stop`) asks it for every call of a main
session whose stop has latched.

Allowed:

* `Write` and `Edit` of a `.md` file under one of `handoff_roots`;
* with `words_files`, `Write` of a `.json` file under one of `handoff_roots`, the words
  file `moxi comms send --message-file` reads (no `Edit` of one, and no other type), and
  of a new one directly in the folder the caller's `words_dir` answers;
* `Read` of the same paths, with `limit` a whole number from 1 to 200 and `offset`
  absent or a whole number of at least 0;
* `apply_patch` (Codex's file tool) whose patch text, in `command`, adds or updates only
  `.md` files under one of `handoff_roots`, and deletes and moves nothing; with
  `words_files` it may also add a new `.json` file there or directly in `words_dir`'s
  folder;
* `Bash` running one of git's wrap-up forms as `git [-C <dir>] <form>` or
  `cd <dir> && git <form>`: the fixed status, diff and read forms in `GIT_FORMS`;
  `add -A`, `add -u` or `add [--] <path>...`; and a non-rewriting `commit` with
  `-a`/`--all`, `-i`/`--include` or `-o`/`--only`, at least one `-m`/`--message`,
  and an optional `-- <path>...` tail. `--amend` and every other commit option are
  refused;
* `Bash` running a command whose words are, whole, one of `commands`, the word lists
  the user adds (`ceiling.allow_commands`, `stop.allow_commands`), bare or after
  `cd <dir> &&`. A listed word
  `<handoff>` stands for a path that passes the hand-off file rule below (a `.md` file
  under one of `handoff_roots`, a relative one read from the directory the command runs
  in); `<work-paths>` stands for one or more paths, each passing the path rule under
  the directory the command runs in and none starting with `-` (at most one such word a
  command; a listed command with two matches nothing); any other listed word written
  `<...>`, such as `<key>`, stands for one name word there (`NAME_WORD`); every other
  word must match as written, and a command with a word more or a word fewer is refused.

Claude's `Bash` and Codex's shell tool, which Codex's hooks also name `Bash`, both carry
the shell text in `command`. The directory a command runs in is `<dir>` when named, else
`cwd`; it must be `cwd` or lie under it or under one of `work_roots`.

**What Codex's hook hands over** (Codex 0.153.0, read from its source). The shell tool
takes a `workdir` argument, but Codex resolves it after the hook runs and leaves it out of
the hook's input, so a Codex `Bash` call is judged against `cwd` alone, and a latched
agent can point git's wrap-up forms at a repository outside every root through
`workdir`. The git forms bound that: no push and no other command. Should a later Codex
send `workdir`, it is held to the same directory rule and is where the command starts;
one that is not a path is refused. `apply_patch` takes no `workdir` at all: its patch
text is `command`, its relative paths resolve against the hook's `cwd`, and an
`apply_patch` input that carries a `workdir` is refused, since its paths could then mean
other files than the ones judged here.

**What OpenCode's plugin hands over** (OpenCode 1.19.5, read from its code). turns'
plugin passes each call with OpenCode's own tool name and arguments; `view` reads it as
the tools above: `bash` (`command`, and `workdir`, held to the directory rule as Codex's
would be) as `Bash`; `write`, `edit` and `read` as `Write`, `Edit` and `Read`, their file
from `filePath` (the older tools) or `path` (the newer), a call naming two different
files refused; `apply_patch` (`patchText`, Codex's patch grammar) as `apply_patch`. A
relative path joins `cwd`, the session's folder, as OpenCode resolves it. Every other
OpenCode tool is refused by its own name, one spelled as a tool above (`Bash`, say: a
plugin's or a server's) as `OpenCode's <name>`.

**What Antigravity's calls carry** (read from turns' Antigravity profile). `view` reads
`run_command` as `Bash`, by the `command` turns adds or else Antigravity's own
`CommandLine`, and `write_file` and `edit_file` as `Write` and `Edit`, by the `file_path`
turns adds or else Antigravity's own `Path`; a call whose two fields differ is refused. No
field of `run_command` that names a working folder is known, so its command is judged
against `cwd` alone. `read_file` is not read as `Read`, so past a mark it is refused.
Every other Antigravity tool is refused by its own name, one spelled as a tool above
(`Bash`, `Write`, `Edit`, `Read`, `apply_patch`) as `Antigravity's <name>`.

**What Muse Code's and Grok Build's calls carry** (read from turns' profiles). `view`
reads Muse's `bash` as `Bash`, by its `command` and `workdir` (held to the directory rule
as Codex's would be), and `write_file` and `edit_file` as `Write` and `Edit`, by their
`path`. It reads Grok's `run_terminal_command` and `Shell` as `Bash`, by their `command`,
judged against `cwd` alone, and `write` and `search_replace` as `Write` and `Edit`, by
their `file_path`. Neither has a read here: Muse's `read_file` is refused, as
Antigravity's is. Muse's `powershell` is refused too, since the shell reader reads `sh`.
Every other tool of theirs is refused by its own name, one spelled as a tool above as
`Muse's <name>` or `Grok's <name>`.

**What GitHub Copilot CLI's calls carry** (read from turns' Copilot profile). Copilot's
hooks name its tools as Claude Code's are named, with the file in `path`. `view` reads
`Bash` by its `command`, judged against `cwd` alone, and `Write`, `Edit` and `Read` by
their `path` as `file_path`, a `Read` with the `limit` and `offset` it gives; an input
with no `path` gives no `file_path` and is refused. Every other Copilot tool is refused
by its own name.

**The patch.** Codex's patch grammar: `*** Begin Patch`, then file sections, then
`*** End Patch`. A section is `*** Add File: <path>` followed by `+` lines, or
`*** Update File: <path>` followed by change lines (`@@`, ` `, `+`, `-`, or empty) and an
optional `*** End of File`. Any `*** Delete File:` or `*** Move to:` refuses the call, and
so does a line this reading does not place (a heredoc wrapper, a line before the first
section, a header it doesn't know, an update with no change). Relative paths join `cwd`,
as Codex resolves them for its `apply_patch` tool, which has no `workdir`. Where this
reading and Codex's own parser differ, this one refuses or Codex's fails, so every file
Codex would touch is one judged here.

**The path rule.** Every path accepted but a words file in `words_dir`'s folder (a
hand-off file, a `<dir>`, an `add` path or a commit path) joins its base as typed and with
`..` removed lexically. The real path of both readings must lie under the real path of one
root. Thus a root and a path may use different aliases for the same place, while a link
that lands outside still refuses the call. `cd` and git's pathspecs read `..` lexically,
while `git -C` and the file tools follow links, so both readings are required. On Windows
comparison ignores case and a leading extended-length prefix (`\\?\` or `\\?\UNC\`), and a
`<dir>`, git path or `<handoff>` path in Git Bash's drive form (`/c/Users/...`) is read as
the drive path it names (`C:/Users/...`). A backslash outside quotes is still refused by
the lexer, whose reason says to quote the path or write it with `/`.

**A words file in `words_dir`'s folder** (`_directly_in`) must be new and lie directly in
that folder: the folder of both readings, resolved, is that folder resolved. A link in the
folder, a link in place of the folder, a file that is there, one in a folder below and, on
Windows, a file stream are refused.

**The lexer.** The shell text is read by turns' shell reader (`read_shell`), and `lex`
refuses every control operator but the one `&&` after `cd <dir>`, every redirection, `$`
and backticks outside single quotes, newlines outside quotes, and the expansion
characters (glob, brace, subshell, and a tilde other than a leading `~/`). Without turns
every `Bash` call is refused. This limits work; it is not a security boundary: the hooks
`git commit` runs still run.
"""

from __future__ import annotations

import ntpath
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence

#: The suffix a hand-off file must have.
HANDOFF_SUFFIX = ".md"
#: The suffix of a words file, which a caller that allows them lets be written beside a
#: hand-off.
WORDS_SUFFIX = ".json"
#: The most lines one hand-off `Read` may ask for.
READ_LIMIT_MAX = 200

#: The shape of the one word a `<...>` word of an allowed command stands for: a letter or
#: digit, then up to 127 letters, digits, dots, underscores and hyphens.
NAME_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
#: The word of an allowed command that stands for a hand-off file's path.
HANDOFF_WORD = "<handoff>"
#: The word of an allowed command that stands for one or more paths under the directory
#: the command runs in.
WORK_PATHS_WORD = "<work-paths>"

#: git's fixed wrap-up forms, as the words after `git` (and after `-C <dir>`). The
#: argument-bearing `add` and `commit` forms are matched apart.
GIT_FORMS = frozenset({
    ("status", "--short"),
    ("status", "--porcelain"),
    ("diff", "--stat"),
    ("diff", "--cached", "--stat"),
    ("diff", "--check"),
    ("diff", "--cached", "--check"),
    ("diff",),
    ("diff", "--cached"),
    ("add", "-A"),
    ("add", "--all"),
    ("add", "-u"),
    ("add", "--update"),
    ("rev-parse", "HEAD"),
    ("log", "-1", "--oneline"),
    ("branch", "--show-current"),
})

#: Outside quotes, each of these starts an operator, a redirection, an expansion or a
#: subshell.
_UNQUOTED_REFUSED = {
    ";": "control operator ';'",
    "|": "control operator '|'",
    "<": "redirection",
    ">": "redirection",
    "(": "subshell or pattern '('",
    ")": "subshell or pattern ')'",
    "$": "'$' outside single quotes",
    "`": "backtick outside single quotes",
    "*": "glob '*'",
    "?": "glob '?'",
    "[": "glob '['",
    "{": "brace '{'",
    "}": "brace '}'",
    "\\": "backslash outside quotes",
}

#: The `&&` token among a command's words.
AND = object()


class Refused(Exception):
    """A call the allowlist does not accept; the message says which rule refused it."""


def allowed(tool: object, tool_input: object, cwd: object, *,
            handoff_roots: Iterable[str] | str = (), work_roots: Iterable[str] | str = (),
            commands: Iterable[Sequence[str]] = (), home: str | None = None,
            words_files: bool = False, words_dir: Callable[[], str | None] | None = None,
            recorded: bool = False) -> tuple[bool, str]:
    """Is this call a wrap-up operation? `(True, "")`, or `(False, reason)`.

    `handoff_roots` and `work_roots` are absolute directories (a relative one is
    ignored); `commands` are the allowed commands' word lists; `home` is what a leading `~/`
    expands to, the process's home when None; `words_files` lets a `.json` words file be
    written under a hand-off root. `words_dir`, with it, answers one more folder a new
    words file may go directly in, an absolute path, or None; it is called only for a
    `.json` write outside the hand-off roots. `recorded` says the call was made already,
    so its words file is not looked for on disk. A malformed argument never allows a call.
    """
    try:
        if not isinstance(tool_input, Mapping):
            raise Refused("the tool's input is not an object")
        if tool == "Write" and words_files and _is_words_file(tool_input.get("file_path")):
            _words_file(tool_input.get("file_path"), cwd, handoff_roots, words_dir,
                        recorded=recorded)
        elif tool in ("Write", "Edit"):
            _handoff_path(tool_input, cwd, handoff_roots, words_files=words_files)
        elif tool == "Read":
            _handoff_path(tool_input, cwd, handoff_roots)
            _read_bounds(tool_input)
        elif tool == "apply_patch":
            if "workdir" in tool_input:
                raise Refused("apply_patch with a workdir: its paths would not resolve "
                              "against cwd")
            _patch(tool_input.get("command"), cwd, handoff_roots, words_files=words_files,
                   words_dir=words_dir, recorded=recorded)
        elif tool == "Bash":
            _bash(tool_input.get("command"), cwd, work_roots, commands, home,
                  start=_workdir(tool_input, cwd, work_roots), handoff_roots=handoff_roots)
        else:
            raise Refused(f"{tool or 'this tool'} is not a wrap-up operation")
    except Refused as exc:
        return False, str(exc)
    except Exception as exc:  # noqa: BLE001 - a malformed argument never allows a call
        return False, f"the call could not be checked ({type(exc).__name__})"
    return True, ""


# --- OpenCode's calls ---------------------------------------------------------------------

#: OpenCode's file tools, by OpenCode's names, as the allowlist's.
OPENCODE_FILE_TOOLS = {"edit": "Edit", "read": "Read", "write": "Write"}
#: The two names OpenCode's file tools give the file: the older tools' and the newer's.
OPENCODE_PATH_FIELDS = ("filePath", "path")
#: Antigravity's shell and file tools, by Antigravity's names, as the allowlist's.
ANTIGRAVITY_TOOLS = {"edit_file": "Edit", "run_command": "Bash", "write_file": "Write"}
#: The two names an Antigravity call gives its command, and its file: the one turns adds
#: and Antigravity's own.
ANTIGRAVITY_COMMAND_FIELDS = ("command", "CommandLine")
ANTIGRAVITY_PATH_FIELDS = ("file_path", "Path")
#: The allowlist's own tool names, which no Antigravity, Muse or Grok tool carries.
_ALLOWLIST_TOOLS = frozenset({"Bash", "Edit", "Read", "Write", "apply_patch"})
#: Muse Code's shell and file tools, by Muse's names, as the allowlist's: `bash` by its
#: `command` and `workdir`, the file tools by their `path`.
MUSE_TOOLS = {"bash": "Bash", "edit_file": "Edit", "write_file": "Write"}
#: Grok Build's shell and file tools, by Grok's names, as the allowlist's: the shell tools
#: by their `command`, the file tools by their `file_path`.
GROK_TOOLS = {"Shell": "Bash", "run_terminal_command": "Bash", "search_replace": "Edit",
              "write": "Write"}
#: How a harness whose tools `view` reads by `_named_view` names itself in a tool spelled
#: as one of the allowlist's.
_OWNERS = {"grok": "Grok", "muse": "Muse"}
#: GitHub Copilot CLI's shell and file tools, which its hooks name as the allowlist does:
#: `Bash` by its `command`, the file tools by their `path`.
COPILOT_FILE_TOOLS = frozenset({"Edit", "Read", "Write"})


def view(harness: object, tool: object, tool_input: object) -> tuple[object, object]:
    """`(tool, tool_input)` as `allowed` reads them: an OpenCode, Antigravity, Muse or
    Grok call by its harness's names as the tools above, and a Copilot call by its own
    fields (`_copilot_view`); any other call (Claude's, Codex's) as given. A tool of those
    four harnesses that the tools above don't name passes on under its own name, one
    spelled as one of the allowlist's as `<harness>'s <name>`, so both are refused. An
    input this can't read passes on as given, for `allowed` to refuse."""
    if harness == "antigravity" and isinstance(tool_input, Mapping):
        return _antigravity_view(tool, tool_input)
    if harness == "copilot" and isinstance(tool_input, Mapping):
        return _copilot_view(tool, tool_input)
    if harness in _OWNERS and isinstance(tool_input, Mapping):
        return _named_view(harness, tool, tool_input)
    if harness != "opencode" or not isinstance(tool_input, Mapping):
        return tool, tool_input
    if tool == "bash":
        out = {"command": tool_input.get("command")}
        if tool_input.get("workdir") is not None:
            out["workdir"] = tool_input["workdir"]
        return "Bash", out
    if tool == "apply_patch":
        return "apply_patch", {"command": tool_input.get("patchText")}
    if tool in OPENCODE_FILE_TOOLS:
        named = {tool_input[k] for k in OPENCODE_PATH_FIELDS if tool_input.get(k) is not None}
        if len(named) > 1:
            return tool, None
        out = {"file_path": named.pop() if named else None}
        out.update({k: tool_input[k] for k in ("limit", "offset") if k in tool_input})
        return OPENCODE_FILE_TOOLS[tool], out
    if tool in OPENCODE_FILE_TOOLS.values() or tool == "Bash":
        return f"OpenCode's {tool}", tool_input
    return tool, tool_input


def _antigravity_view(tool: object, tool_input: Mapping) -> tuple[object, object]:
    """An Antigravity call as `allowed` reads it: `run_command` as `Bash`, `write_file`
    and `edit_file` as `Write` and `Edit`, each by the field turns adds or, without it, by
    Antigravity's own; a call whose two differ keeps its name and no input, which
    `allowed` refuses. A tool spelled as
    one of the allowlist's is `Antigravity's <name>`; every other tool passes as given."""
    if tool in ANTIGRAVITY_TOOLS:
        fields = (ANTIGRAVITY_COMMAND_FIELDS if tool == "run_command"
                  else ANTIGRAVITY_PATH_FIELDS)
        named: list = []
        for value in (tool_input[k] for k in fields if tool_input.get(k) is not None):
            if value not in named:
                named.append(value)
        if len(named) > 1:
            return tool, None
        key = "command" if tool == "run_command" else "file_path"
        return ANTIGRAVITY_TOOLS[tool], {key: named[0] if named else None}
    if tool in _ALLOWLIST_TOOLS:
        return f"Antigravity's {tool}", tool_input
    return tool, tool_input


def _copilot_view(tool: object, tool_input: Mapping) -> tuple[object, object]:
    """A Copilot call as `allowed` reads it: `Bash` by its `command`; `Write`, `Edit` and
    `Read` by their `path` as `file_path`, a `Read` with the `limit` and `offset` it
    gives. An input with no `path` gives no `file_path`, so `allowed` refuses it. Copilot's
    hooks name these tools as the allowlist does, so none is `Copilot's <name>`; every
    other tool passes on under its own name."""
    if tool == "Bash":
        return "Bash", {"command": tool_input.get("command")}
    if tool in COPILOT_FILE_TOOLS:
        out = {"file_path": tool_input.get("path")} if "path" in tool_input else {}
        if tool == "Read":
            out.update({k: tool_input[k] for k in ("limit", "offset") if k in tool_input})
        return tool, out
    return tool, tool_input


def _named_view(harness: str, tool: object, tool_input: Mapping) -> tuple[object, object]:
    """A Muse or Grok call as `allowed` reads it (`MUSE_TOOLS`, `GROK_TOOLS`): its shell
    tool as `Bash`, by `command`, with Muse's `workdir` when it is given; its write and
    edit as `Write` and `Edit`, by Muse's `path` or Grok's `file_path`. A tool spelled as
    one of the allowlist's is `<harness>'s <name>`; every other tool passes as given."""
    tools = MUSE_TOOLS if harness == "muse" else GROK_TOOLS
    named = tools.get(tool) if isinstance(tool, str) else None
    if named == "Bash":
        out = {"command": tool_input.get("command")}
        if harness == "muse" and tool_input.get("workdir") is not None:
            out["workdir"] = tool_input["workdir"]
        return named, out
    if named is not None:
        key = "path" if harness == "muse" else "file_path"
        return named, {"file_path": tool_input.get(key)}
    if tool in _ALLOWLIST_TOOLS:
        return f"{_OWNERS[harness]}'s {tool}", tool_input
    return tool, tool_input


# --- paths ------------------------------------------------------------------------------

_WINDOWS = sys.platform == "win32"
#: Git Bash's spelling of a drive path: `/c` or `/c/rest`.
_MSYS_DRIVE = re.compile(r"/([A-Za-z])(/.*)?", re.DOTALL)


def _real(path: str) -> str:
    return os.path.realpath(path)


def _drive_form(path: str) -> str:
    """On Windows, a path a Bash command gives in Git Bash's drive form (`/c/Users/you`) as
    the drive path it names (`C:/Users/you`), as Git Bash and the programs it starts read
    it; any other path, and every path elsewhere, as it is."""
    found = _MSYS_DRIVE.fullmatch(path) if _WINDOWS else None
    if found is None:
        return path
    return f"{found.group(1).upper()}:{found.group(2) or '/'}"


def _under(path: str, root: str, *, flavour=os.path) -> bool:
    """True when `path` is `root` or lies under it, compared as `flavour` (the running
    OS's path module) compares paths: by its own separator, and on Windows without case
    or the extended-length prefix."""
    path, root = flavour.normcase(path), flavour.normcase(root)
    if flavour is ntpath:
        path, root = _plain_windows_path(path), _plain_windows_path(root)
    if path == root:
        return True
    seps = flavour.sep + (flavour.altsep or "")
    return path.startswith(root.rstrip(seps) + flavour.sep)


def _same(path: str, other: str) -> bool:
    """True when the two paths are one, compared as `_under` compares them."""
    return _under(path, other) and _under(other, path)


def _is_link(path: str) -> bool:
    return os.path.islink(path) or os.path.isjunction(path)


def _plain_windows_path(path: str) -> str:
    """A Windows path without its extended-length prefix, when it has one."""
    prefix = "\\\\?\\"
    if not path.startswith(prefix):
        return path
    plain = path[len(prefix):]
    if plain.startswith("unc\\"):
        return "\\\\" + plain[4:]
    return plain


def _abs_roots(roots: object) -> list[str]:
    """The usable roots as given: absolute strings only."""
    if isinstance(roots, str):
        roots = [roots]
    if not isinstance(roots, (list, tuple)):
        return []
    return [r for r in roots if isinstance(r, str) and os.path.isabs(r)]


def _inside(path: str, base: str, roots: list[str]) -> tuple[str, str] | None:
    """The one path rule. `path` is as typed (a relative one joins `base`); `roots` are
    absolute.

    The real path of the path as typed and the real path of its lexical reading,
    `normpath(base/path)`, must each lie under a root's real path. Returns (lexical,
    real), or None when either reading is outside every root. This judges where aliases
    land rather than requiring their spelling to share a root's spelling.
    """
    joined = path if os.path.isabs(path) else os.path.join(base, path)
    lexical = os.path.normpath(joined)
    real_roots = [_real(r) for r in roots]
    for p in (joined, lexical):
        if not any(_under(_real(p), r) for r in real_roots):
            return None
    return lexical, _real(joined)


def _cwd(cwd: object) -> str:
    if not isinstance(cwd, str) or not os.path.isabs(cwd):
        raise Refused("the working directory is not an absolute path")
    return cwd


# --- Write, Edit, Read ------------------------------------------------------------------

def _handoff_path(tool_input: Mapping, cwd: object, roots: object, *,
                  words_files: bool = False) -> None:
    p = tool_input.get("file_path")
    if not isinstance(p, str) or not p:
        raise Refused("no file_path")
    _handoff_file(p, cwd, roots, words_files=words_files)


#: The refusal of a file that is no hand-off file, and, where words files are allowed,
#: of one that is neither.
NOT_HANDOFF = "a hand-off file must end in .md"
NOT_HANDOFF_OR_WORDS = ("a hand-off file must end in .md; a words file for "
                        "`moxi comms send --message-file` ends in .json and is written "
                        "with Write (on Codex added with apply_patch) under a hand-off "
                        "root, or as a new file directly in the folder comms names for "
                        "message files, where it names one")


def _handoff_file(p: str, cwd: object, roots: object, *, words_files: bool = False) -> None:
    """`p`, as typed (a relative one joins `cwd`), is a `.md` file under a hand-off root
    by the path rule; else `Refused`, whose reason names the words file too where
    `words_files` allows them."""
    if not p.endswith(HANDOFF_SUFFIX):
        raise Refused(NOT_HANDOFF_OR_WORDS if words_files else NOT_HANDOFF)
    base = cwd if os.path.isabs(p) else _cwd(cwd)
    handoff_roots = _abs_roots(roots)
    got = _inside(p, base, handoff_roots)
    if got is None:
        raise Refused(f"the hand-off file {p!r} is outside the hand-off roots "
                      f"{handoff_roots!r}")
    lexical, real = got
    if not (lexical.endswith(HANDOFF_SUFFIX) and real.endswith(HANDOFF_SUFFIX)
            and _real(lexical).endswith(HANDOFF_SUFFIX)):
        raise Refused("a hand-off file must end in .md")


def _is_words_file(p: object) -> bool:
    return isinstance(p, str) and p.endswith(WORDS_SUFFIX)


def _words_file(p: str, cwd: object, roots: object,
                words_dir: Callable[[], str | None] | None = None, *,
                new: bool = False, recorded: bool = False) -> str:
    """`p`, as typed, is a `.json` words file under a hand-off root by the path rule, or
    a new one directly in the folder `words_dir` answers; else `Refused`. `new` asks for a
    new file under a hand-off root too. Returns its real path, as two are compared."""
    base = cwd if os.path.isabs(p) else _cwd(cwd)
    joined = p if os.path.isabs(p) else os.path.join(base, p)
    handoff_roots = _abs_roots(roots)
    got = _inside(p, base, handoff_roots)
    if got is None:
        places = _abs_roots(words_dir()) if words_dir is not None else []
        if places and isinstance(cwd, str) and os.path.isabs(cwd):
            try:
                if os.path.samefile(cwd, places[0]):
                    places = []
            except OSError:
                if _same(_real(cwd), _real(places[0])):
                    places = []
        got = _directly_in(joined, places[0]) if places else None
        if got is None:
            also = f" and not directly in the message-file folder {places[0]!r}" \
                if places else ""
            raise Refused(f"the words file {p!r} is outside the hand-off roots "
                          f"{handoff_roots!r}{also}")
        new = True
    lexical, real = got
    if not (lexical.endswith(WORDS_SUFFIX) and real.endswith(WORDS_SUFFIX)
            and _real(lexical).endswith(WORDS_SUFFIX)):
        raise Refused("a words file must end in .json")
    if new:
        if _WINDOWS and ":" in ntpath.splitdrive(joined)[1]:
            raise Refused(f"the words file {p!r} names a file stream")
        if not recorded:
            _not_there(p, (joined, lexical, real))
    destination = os.path.normcase(real)
    return _plain_windows_path(destination) if _WINDOWS else destination


def _directly_in(joined: str, place: str) -> tuple[str, str] | None:
    """The (lexical, real) paths of the absolute path `joined` when it names a file
    directly in the folder `place`, else None. The folder of the path as typed and of its
    lexical reading must each be `place` once resolved, and neither they nor `place` may
    be a link themselves; a link further up is followed."""
    lexical = os.path.normpath(joined)
    parents = [os.path.dirname(joined), os.path.dirname(lexical)]
    if any(_is_link(d) for d in (place, *parents)):
        return None
    if not all(_same(_real(d), _real(place)) for d in parents):
        return None
    return lexical, _real(joined)


def _not_there(p: str, candidates: Iterable[str]) -> None:
    """Refuse the words file `p` when one of its paths, `candidates`, names anything, a
    link too."""
    for candidate in dict.fromkeys(candidates):
        try:
            os.lstat(candidate)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise Refused(f"can't check whether the words file {p!r} is new") from exc
        raise Refused(f"the words file {p!r} already exists")


def _is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _read_bounds(tool_input: Mapping) -> None:
    limit = tool_input.get("limit")
    if not _is_int(limit) or not 1 <= limit <= READ_LIMIT_MAX:
        raise Refused(f"a hand-off Read needs a limit from 1 to {READ_LIMIT_MAX}")
    offset = tool_input.get("offset")
    if offset is not None and (not _is_int(offset) or offset < 0):
        raise Refused("a hand-off Read's offset must be a whole number of at least 0")


# --- apply_patch ------------------------------------------------------------------------

#: What Codex's patch parser trims from a line (Rust's `trim`): Unicode White_Space.
_WS = ("\t\n\x0b\x0c\r \x85\xa0 " + "".join(chr(c) for c in range(0x2000, 0x200B))
       + "\u2028\u2029\u202f\u205f\u3000")
BEGIN_PATCH, END_PATCH = "*** Begin Patch", "*** End Patch"
ADD_FILE, UPDATE_FILE = "*** Add File: ", "*** Update File: "
DELETE_FILE, MOVE_TO = "*** Delete File:", "*** Move to:"
END_OF_FILE = "*** End of File"


def patch_files(text: object) -> list[str]:
    """The paths, as written, of the files a Codex patch adds or updates, in order.
    Raises `Refused` for a patch that deletes or moves a file, and for any text this
    reading does not place."""
    return [path for _kind, path in patch_sections(text)]


def patch_sections(text: object) -> list[tuple[str, str]]:
    """Each file section of a Codex patch, in order: `add` or `update`, and its path as
    written. Raises as `patch_files` does."""
    if not isinstance(text, str) or not text.strip(_WS):
        raise Refused("no patch text in command")
    lines = [line[:-1] if line.endswith("\r") else line
             for line in text.strip(_WS).split("\n")]
    if (len(lines) < 2 or lines[0].strip(_WS) != BEGIN_PATCH
            or lines[-1].strip(_WS) != END_PATCH):
        raise Refused("the patch is not one '*** Begin Patch' ... '*** End Patch'")
    paths: list[tuple[str, str]] = []
    section: str | None = None          # before the first header, then "add" or "update"
    changes = 0                         # change lines in the current update section
    for n, line in enumerate(lines[1:-1], start=2):
        if section == "add" and line.startswith("+"):
            continue
        if section == "update" and not line.startswith("***"):
            if line[:1] in ("", " ", "+", "-") or line.startswith("@@"):
                changes += 1
                continue
            raise Refused(f"patch line {n} is not a change line")
        header = line.strip(_WS)
        if header.startswith(DELETE_FILE):
            raise Refused("the patch deletes a file")
        if header.startswith(MOVE_TO):
            raise Refused("the patch moves a file")
        if section == "update" and header == END_OF_FILE and changes:
            continue
        if section == "update" and not changes:
            raise Refused(f"patch line {n}: an update with no change")
        if header.startswith(ADD_FILE):
            section = "add"
            paths.append((section, header[len(ADD_FILE):]))
        elif header.startswith(UPDATE_FILE):
            section, changes = "update", 0
            paths.append((section, header[len(UPDATE_FILE):]))
        else:
            raise Refused(f"patch line {n} is not a line of a file section")
    if section == "update" and not changes:
        raise Refused("the patch ends in an update with no change")
    if not paths:
        raise Refused("the patch changes no file")
    return paths


def _patch(text: object, cwd: object, roots: object, *, words_files: bool = False,
           words_dir: Callable[[], str | None] | None = None,
           recorded: bool = False) -> None:
    added_words: set[str] = set()
    for kind, path in patch_sections(text):
        if words_files and kind == "add" and _is_words_file(path):
            destination = _words_file(path, cwd, roots, words_dir, new=True,
                                      recorded=recorded)
            if destination in added_words:
                raise Refused(f"the words file {path!r} already exists in this patch")
            added_words.add(destination)
        else:
            _handoff_file(path, cwd, roots, words_files=words_files)


# --- Bash -------------------------------------------------------------------------------

def lex(text: str, home: str) -> list:
    """Shell text as words and `AND` tokens, refusing everything else the allowlist does.

    turns' shell reader (`read_shell`) reads the text; every mark it gives refuses the
    call, the first in the text giving the reason, but the one kind allowed: `&&`. So
    single quotes are literal (newlines, `$` and backticks allowed inside), double quotes
    allow newlines and the usual backslash escapes but no `$` or backtick, and outside
    quotes only spaces and tabs part words. An unclosed quote refuses after every other
    mark, as it stops reading only at the end. A word that starts with an unquoted `~/` is
    expanded with `home`, as the shell does. Raises `Refused`, also when turns can't be
    loaded.
    """
    read = _turns().read_shell(text)
    unclosed = None
    for mark in read.marks:
        pair = text[mark.position:mark.position + 2]
        if mark.kind == "operator" and pair == "&&":
            continue
        if mark.kind == "unclosed":
            unclosed = unclosed or mark
            continue
        raise Refused(_reason(mark.kind, text[mark.position], pair))
    if unclosed is not None:
        c = text[unclosed.position]
        raise Refused(_UNCLOSED.get(c) or _UNQUOTED_REFUSED.get(c, "unterminated quote"))
    tokens: list = []
    for k, command in enumerate(read.commands):
        if k:
            tokens.append(AND)
        for w in command.words:
            if text.startswith("~/", w.position):
                tokens.append(home + w.text[1:])
            else:
                tokens.append(w.text)
    return tokens


#: The reason an unclosed quote gives, by its opening character.
_UNCLOSED = {"'": "unterminated single quote", '"': "unterminated double quote"}
#: The reason each kind of mark gives that the character at it doesn't decide.
_MARK_REASONS = {
    "redirect": "redirection",
    "heredoc": "redirection",
    "dollar": "'$' outside single quotes",
    "ansi-c": "'$' outside single quotes",
    "backtick": "backtick outside single quotes",
    "backslash": "backslash outside quotes; quote the path or write it with /",
    "tilde": "tilde other than a leading '~/'",
    "comment": "comment '#'",
    "control": "control character outside quotes",
}


def _reason(kind: str, c: str, pair: str) -> str:
    """The reason a mark of `kind` gives, `c` the character at it and `pair` the two
    characters from it."""
    if kind == "operator":
        if c == "\n":
            return "newline outside quotes"
        if c == "&":
            return "control operator '&'"
        return _UNQUOTED_REFUSED.get(c, f"control operator {pair!r}")
    if kind in ("glob", "brace", "arithmetic"):
        return _UNQUOTED_REFUSED.get(c, f"{kind} {c!r}")
    return _MARK_REASONS.get(kind, kind)


def _turns():
    """turns' API, reached at use: usage installs turns only as an extra."""
    from moxi import modules

    found = modules.load("turns")
    if not found.ok or found.api is None:
        raise Refused(f"the shell reader is off: turns is {found.state}")
    return found.api


def _resolve_dir(d: str, cwd: str, work_roots: object, *, logical: bool,
                 base: str | None = None) -> str:
    """The directory `<dir>` names: absolute, `~/` (the lexer expanded it) or relative to
    `base` (`cwd` when None); by the path rule it must be `cwd` or lie under it or a work
    root. Returns the
    directory the command runs in: for `cd` (logical, as `cd -L` moves) the real path of
    the lexical reading, for `git -C` (a physical change of directory) the real path of
    the path as typed."""
    if not d:
        raise Refused("empty directory")
    if d.startswith("-"):
        raise Refused("a directory may not start with '-'")
    d = _drive_form(d)
    got = _inside(d, cwd if base is None else base, [cwd] + _abs_roots(work_roots))
    if got is None:
        raise Refused("the repository directory is outside the working directory and "
                      "every work root")
    lexical, real = got
    return _real(lexical) if logical else real


def _workdir(tool_input: Mapping, cwd: object, work_roots: object) -> str | None:
    """The directory a shell call starts in when the input names one, which must pass
    the directory rule; None when it names none. Codex 0.153.0 resolves a shell call's
    `workdir` after its hook runs and never sends it, so this holds only for a later
    version that does."""
    workdir = tool_input.get("workdir")
    if workdir is None:
        return None
    if not isinstance(workdir, str):
        raise Refused("workdir is not a path")
    return _resolve_dir(workdir, _cwd(cwd), work_roots, logical=False)


def _git_form(args: list[str], repo: str) -> None:
    """`args`: the words after `git` and any `-C <dir>`. `repo`: the directory git runs
    in (a real path); git reads each staged path lexically from there."""
    t = tuple(args)
    if t in GIT_FORMS:
        return
    if t[:1] == ("add",):
        paths = t[2:] if t[1:2] == ("--",) else t[1:]
        if paths and (t[1:2] == ("--",) or not any(p.startswith("-") for p in paths)):
            for path in paths:
                _git_path(path, repo, act="add")
            return
        raise Refused("git add takes -A, --all, -u, --update, or [--] <path>...")
    if t[:1] == ("commit",):
        _git_commit(list(t[1:]), repo)
        return
    if not t:
        raise Refused("git with no subcommand")
    raise Refused("wrap-up git takes status, diff, add [--] <path>... or -A/-u, "
                  "commit [-a] -m <text> [-- <path>...], rev-parse HEAD, "
                  "log -1 --oneline, or branch --show-current")


def _git_path(path: str, repo: str, *, act: str) -> None:
    """One path `act` may stage, held inside `repo` without pathspec magic."""
    if not path:
        raise Refused(f"git {act}: empty path")
    if path.startswith(":"):
        raise Refused(f"git {act}: pathspec magic is not allowed")
    if _inside(_drive_form(path), repo, [repo]) is None:
        raise Refused(f"git {act}: a path outside the repository directory")


def _git_commit(args: list[str], repo: str) -> None:
    """Take the non-rewriting commit flags, at least one message and an optional path tail."""
    k = 0
    while k < len(args):
        word = args[k]
        if word == "--":
            break
        if word in ("-m", "--message", "-am"):
            k += 2
            continue
        if word == "--amend":
            raise Refused("git commit --amend rewrites a commit the queue already holds; "
                          "make a new commit")
        k += 1

    messages = 0
    k = 0
    while k < len(args):
        word = args[k]
        if word == "--":
            paths = args[k + 1:]
            if not paths:
                break
            for path in paths:
                _git_path(path, repo, act="commit")
            k = len(args)
            continue
        if word in ("-a", "--all", "-i", "--include", "-o", "--only"):
            k += 1
            continue
        if word in ("-m", "--message", "-am"):
            if k + 1 >= len(args):
                break
            messages += 1
            k += 2
            continue
        if word.startswith("--message="):
            messages += 1
            k += 1
            continue
        break
    if k == len(args) and messages:
        return
    raise Refused("git commit takes -a/--all, -i/--include or -o/--only in any order, "
                  "at least one -m/--message <text> (or -am <text>), and an optional "
                  "-- <path>... tail")


def _commands(commands: object) -> list[tuple[str, ...]]:
    """The usable allowed commands: non-empty lists of non-empty strings."""
    if not isinstance(commands, (list, tuple)):
        return []
    out = []
    for c in commands:
        if (isinstance(c, (list, tuple)) and c
                and all(isinstance(w, str) and w for w in c)):
            out.append(tuple(c))
    return out


def _is_command(words: Sequence[str], listed: Sequence[str], *,
                is_handoff: Callable[[str], bool] = lambda word: False,
                is_work_path: Callable[[str], bool] = lambda word: False) -> bool:
    """`words` are the allowed command `listed`, word for word: `<handoff>` matching a
    word `is_handoff` accepts, `<work-paths>` one or more words `is_work_path` accepts,
    any other `<...>` word any one name word."""
    spans = [k for k, want in enumerate(listed) if want == WORK_PATHS_WORD]
    if len(spans) > 1:
        return False
    if spans:
        k = spans[0]
        tail = len(listed) - k - 1
        if len(words) < len(listed):
            return False
        middle = words[k:len(words) - tail]
        if not all(is_work_path(word) for word in middle):
            return False
        words = [*words[:k], WORK_PATHS_WORD, *words[len(words) - tail:]]
    if len(words) != len(listed):
        return False
    for word, want in zip(words, listed):
        if want == WORK_PATHS_WORD:
            continue
        if want == HANDOFF_WORD:
            if not is_handoff(word):
                return False
        elif len(want) > 2 and want.startswith("<") and want.endswith(">"):
            if not NAME_WORD.fullmatch(word):
                return False
        elif word != want:
            return False
    return True


def _bash(command: object, cwd: object, work_roots: object, commands: object,
          home: str | None, *, start: str | None = None, handoff_roots: object = ()) -> None:
    """`start` is the directory the shell starts in when it is not `cwd` (a real path
    that already passed the directory rule); relative directories join it. A listed
    command's `<handoff>` word is held to `handoff_roots`."""
    if not isinstance(command, str) or not command.strip():
        raise Refused("no command")
    cwd = _cwd(cwd)
    base = cwd if start is None else start
    if home is None:
        home = os.path.expanduser("~")
    if not isinstance(home, str) or not os.path.isabs(home):
        home = "/nonexistent-home"
    tokens = lex(command, home)
    ands = [k for k, t in enumerate(tokens) if t is AND]
    if ands:
        if len(ands) > 1:
            raise Refused("a second '&&'")
        if ands[0] != 2 or tokens[0] != "cd":
            raise Refused("'&&' is allowed only directly after cd <dir>")
        repo: str | None = _resolve_dir(tokens[1], cwd, work_roots, logical=True, base=base)
        rest = tokens[3:]
        in_cd = True
    else:
        repo = None
        rest = tokens
        in_cd = False
    if not rest:
        raise Refused("nothing after '&&'")
    runs_in = repo if repo is not None else base

    def is_handoff(word: str) -> bool:
        try:
            _handoff_file(_drive_form(word), runs_in, handoff_roots)
        except Refused:
            return False
        return True

    def is_work_path(word: str) -> bool:
        return (bool(word) and not word.startswith("-")
                and _inside(word, runs_in, [runs_in]) is not None)

    for listed in _commands(commands):
        if _is_command(rest, listed, is_handoff=is_handoff, is_work_path=is_work_path):
            return
    if rest[0] != "git":
        raise Refused(f"{rest[0]} is not a wrap-up command")
    args = rest[1:]
    if args[:1] == ["-C"]:
        if in_cd:
            raise Refused("git -C after cd")
        if len(args) < 2:
            raise Refused("git -C with no directory")
        repo = _resolve_dir(args[1], cwd, work_roots, logical=False, base=base)
        args = args[2:]
    elif repo is None:
        repo = _real(base)
    if args[:1] and args[0].startswith("-"):
        raise Refused(f"git option {args[0]} is not allowed")
    _git_form(args, repo)


__all__ = [
    "AND",
    "ANTIGRAVITY_COMMAND_FIELDS",
    "ANTIGRAVITY_PATH_FIELDS",
    "ANTIGRAVITY_TOOLS",
    "GIT_FORMS",
    "GROK_TOOLS",
    "HANDOFF_SUFFIX",
    "HANDOFF_WORD",
    "MUSE_TOOLS",
    "NAME_WORD",
    "NOT_HANDOFF",
    "NOT_HANDOFF_OR_WORDS",
    "OPENCODE_FILE_TOOLS",
    "OPENCODE_PATH_FIELDS",
    "READ_LIMIT_MAX",
    "Refused",
    "WORDS_SUFFIX",
    "WORK_PATHS_WORD",
    "allowed",
    "lex",
    "patch_files",
    "patch_sections",
    "view",
]
