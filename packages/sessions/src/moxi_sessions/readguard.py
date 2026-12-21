"""The transcript-read guard: turns' guard that keeps agents out of harness transcripts.

turns calls `judge(call)` before a covered tool call, in the session's endpoint, when the
guard `sessions.transcript-read` is on: by sessions' switch `guard.transcript_read`, which
the install asks about, or by naming the guard on turns' `guards.run`. It answers None (let
the call run) or turns' `Deny(reason)`, whose reason names `moxi sessions read <session>`.

**What it refuses.** A call that names a path under a transcript root:

- Claude Code's `Read` by its `file_path`; `Grep` by its `path`, or the call's working
  directory when it names none; `Glob` by its `pattern` joined to its `path` (or the
  working directory), up to the pattern's first wildcard.
- Pi's `read` by its `path`; `grep`, `find` and `ls` by their `path`, or the call's
  working directory when they name none (a `find`'s `pattern` is not joined), each path
  read as Pi reads it, by the core's reader (`moxi.paths.pi_path`): one leading `@`
  dropped, a `file://` URL taken as its path and, on Windows, a Git Bash or WSL drive path
  (`/c/...`, `/mnt/c/...`) as `C:\\...`. A path that reader can't place (a `file://` URL
  Pi can't open, or a `~` with no home to put it in) is refused, since where it points
  can't be told. Pi's tool names are lower case and Claude Code's capitalised; each
  harness's tools are judged by the call's harness, so a `Read` under Pi, or a `read`
  under Claude Code, is not judged.
  A call a script of Pi's codemode tool makes is judged as a call of its own; the
  codemode call itself is not judged.
- Copilot's, whose hooks give Claude Code's tool names with Copilot's own inputs: `Read`
  by its `path`, and `Grep` and `Glob` as Claude Code's.
- Muse's `read_file` by its `path`, and `search` by each of its `paths` (or a `path`), or
  the call's working directory when it names none.
- A shell command (Claude Code's `Bash`, Codex's shell tool, which Codex's hooks also
  name `Bash`, Copilot's `Bash`, also read as PowerShell on Windows, Muse's `bash`,
  `monitor` and the text `bash_input` types, in the folder its `workdir` names, and Pi's
  `bash`, read as `sh`, and Pi's and Muse's `powershell` and the text Muse's
  `powershell_input` types, read in turns'
  PowerShell dialect): each simple command, as turns' shell reader (`read_shell`) reads it, is
  judged on its own, and so are the commands of each substitution in it, a `$(...)` in
  double quotes included; one is refused when one of its words, or the file one of its
  redirects names, is such a path. A word is read as a path when it starts with `/`, `~`, `$HOME`
  or `${HOME}`, or holds a `/` (then it is joined to the working directory); a word
  `--name=value` or `NAME=value` is read by its value too, and each word bash splits a
  word into where a `${...}` default or alternate outside double quotes is used (turns'
  `fields`: `cat ${x:- <path> }` names `<path>`) is judged as a word. Each script a command hands a
  shell, as turns' `shell_scripts` finds it (a `-c`, `-Command` or `/c` argument, or a
  heredoc, here-string or literal text piped into a shell), is read the same way in that
  shell's dialect, down to `DEPTH` scripts deep, and the words it was made from are not
  judged as words; past `DEPTH` they are. Codex's list of words is written back into
  shell text (`shlex.join`) and read as `sh`.

**On Windows** a path is absolute when it names a drive (`C:\\` or `C:/`) or a share, either
separator divides it, `~` and `$HOME` take `HOME` (else `USERPROFILE`, as Git Bash does),
paths are compared without regard to case, a word holding a `\\` is read as a path too, and
a program is named with or without its `.exe`.

The roots are each harness's roots in `source.roots()` over the launch's environment
(`transcript_roots`) but its archive folders and Cowork roots: every live root (the
reading process's own and, for Claude, `claude.account_dirs`) and any other root that is
not one of those, compared by path text and by real path. Each archive folder
sessions' config names (`claude.archives`, `codex.archives`) is a transcript root too. An
archive folder is compared by its path as written (normalized by its text alone, as
`archives.archive_dirs` gives it), never resolved, and a path under it is
refused before anything resolves that path, so judging a call touches no archive folder.
A path that reaches an archive folder through a symbolic link gets past the guard.

While sessions' config names a cut list (`cut_list`), each folder its entries were
listed under is a transcript root too: one listed from an archive folder is compared as
an archive folder is, as written (`archive_roots`), and any other as a live root is
(`transcript_roots`). While the list can't be read, the guard can't tell which folders
it holds, so it refuses every call it judges that names a path, saying so and pointing
to `moxi doctor sessions`; it never falls back to the live roots alone.

While sessions' `cowork.enabled` is on, each Cowork root (`guard_cowork_roots`) is a
transcript root too, compared by its path text alone: judging a call opens and stats no
Desktop folder. Under a Cowork root, a session folder's `audit.jsonl` and its
`.claude/projects` (and anything below it) are refused for every tool. The root, a path
under it of fewer than `MAX_DEPTH` segments with no session folder among them, a session
folder and its `.claude` are refused for `Grep`, `Glob`, Pi's `grep`, `find` and `ls`, and
shell words, which reach below them, and pass for `Read` and Pi's `read`. Everything else under it passes, `outputs`, `uploads` and a
session's `.json` file among them. Only a root whose path starts with `/` is kept.

A refusal names `--harness <h>` in its `moxi sessions` commands for every harness but
Claude Code.

**The escape.** A simple command that runs one of this environment's own `moxi` verbs
named on `guard.transcript_read_escapes` (`moxi sessions` by default; as `moxi`, or by the
absolute path of this environment's `moxi`) passes whatever paths its words name. The
command after it on the same line is judged on its own, so `moxi sessions root; cat
<transcript>` is refused. sessions' own reads happen in its own
process, which is no tool call, so the guard never sees them.

**A nudge, not a boundary.** A relative path after `cd`, a variable, a path built at run
time, a heredoc's body fed to anything but a shell, or a script file gets past it. Of a word that holds a
substitution, the text before its first one is judged, and so is the text after each one,
up to the next, when that starts with `/`, `~`, `$HOME` or `${HOME}`.

**The roots a call reaches (`named_under`).** The same reader, opened to other guards: it
gives the roots of a list that a call's paths are at or under, less any folder the caller
names as an exception of a root. Beside the guard's own
calls it reads every file a write call touches as turns' `touched_files` reads them
(Claude Code's `Write`, `Edit`, `MultiEdit` and `NotebookEdit`, OpenCode's and Pi's
`write` and `edit`, and each file of a Codex `apply_patch`, both ends of a move), which
the transcript-read guard does not judge. With `reach` it also gives each root at or under
a path the call searches below (a `Grep` or `Glob` path, Pi's `grep`, `find` and `ls`, and
every shell word), and a shell command searches its working folder too. Paths and roots
are compared as written and by their real paths, and on Windows and macOS in any case. A
shell command passes as an escape only for the verbs its caller names, never by this
guard's setting. With `strict` it reads a call for a guard that must fail closed
(`moxi_sessions.strictread`). The transcript-read guard does not call it, so what it
refuses is unchanged.

**Fail open.** Every error is logged once per kind and the call is allowed; the guard's
`on_error` is `allow` as well, so one fault never refuses every read everywhere. sessions'
doctor shows the fault instead. A cut list that can't be read is the one fault that
refuses (above).

Importing this module imports only the standard library; the core and sessions' own
modules load at the first call that needs them.
"""

from __future__ import annotations

import _thread
import bisect
import ntpath
import os
import posixpath
import shlex
import sys
import sysconfig
from collections.abc import Iterable, Iterator, Mapping

#: The guard's name in sessions' `GUARDS`, its id, and its switch in sessions' settings.
NAME = "transcript-read"
GUARD_ID = f"sessions.{NAME}"
SWITCH = "guard.transcript_read"
#: The tools it covers, per harness.
CALLS = {"claude": ("Read", "Grep", "Glob", "Bash"), "codex": ("Bash",),
         "copilot": ("Bash", "Glob", "Grep", "Read"),
         "muse": ("bash", "bash_input", "monitor", "powershell", "powershell_input",
                  "read_file", "search"),
         "pi": ("read", "grep", "find", "ls", "bash", "powershell")}
#: The tools of `CALLS` that run a shell command, per harness: their `command` is read as
#: shell text.
SHELLS = {"claude": ("Bash",), "codex": ("Bash",), "copilot": ("Bash",),
          "muse": ("bash", "bash_input", "monitor", "powershell", "powershell_input"),
          "pi": ("bash", "powershell")}
#: The logger a problem goes to.
LOGGER = "moxi.sessions"
#: The key naming the verbs of this environment's `moxi` that pass whatever paths they
#: name, and its shipped default (settings.toml holds the same list).
ESCAPES_KEY = "guard.transcript_read_escapes"
ESCAPES = frozenset({"sessions"})
#: How many scripts deep a script handed to a shell inside another is read.
DEPTH = 3

DENY = (
    "Refused before it ran (sessions transcript-read guard): {what} {path}, which is under "
    "the {harness} transcript root {root}. Agents don't read harness transcripts directly. "
    "Read a session with `moxi sessions read <session>{flag}`, which prints its turns the "
    "way the sessions page shows them; `moxi sessions find <session>{flag}` says where its "
    "records are."
)


UNPLACED = (
    "Refused before it ran (sessions transcript-read guard): {what} {value!r}, a path Pi's "
    "reader can't place ({reason}), so the guard can't tell whether it is under a "
    "transcript root. Name the file by a plain path; read a session with `moxi sessions "
    "read <session>`."
)


CUT_FAULT = (
    "Refused before it ran (sessions transcript-read guard): {what} {path}, and sessions' "
    "cut list {cut_list} (cut_list) can't be read ({reason}), so the guard can't tell "
    "which transcripts it holds and refuses every path until it can. `moxi doctor "
    "sessions` shows what is wrong with it; read a session with `moxi sessions read "
    "<session>`."
)


def _deny(what: str, path: str, harness: str, root: str) -> str:
    flag = "" if harness == "claude" else f" --harness {harness}"
    return DENY.format(what=what, path=path, harness=harness, root=root, flag=flag)

_GLOB = "*?["
#: Whether paths are read by Windows' rules, the separator a normalized path holds, and
#: the characters that divide a path.
_WINDOWS = os.name == "nt"
#: Whether `named_under` compares paths in any case, as macOS's default volume names
#: files; Windows' rules always do.
_MACOS = sys.platform == "darwin"
_SEP = "\\" if _WINDOWS else "/"
_SEPS = "/\\" if _WINDOWS else "/"
_HOME_PREFIXES = ("${HOME}", "$HOME", "~")
#: How the text after one of a word's substitutions starts when it is judged as a path.
_TAIL_STARTS = ("/", *_HOME_PREFIXES)
_said: set[str] = set()
_lock = _thread.allocate_lock()
_config_cache: list = [None, None]


def reset() -> None:
    """Forget the logged kinds and the cached config (tests)."""
    with _lock:
        _said.clear()
        _config_cache[:] = [None, None]


# --- the judge --------------------------------------------------------------------------

def judge(call):
    """turns' judge for `sessions.transcript-read`: None, or turns' `Deny(reason)`."""
    try:
        reason = decide(call)
    except Exception:  # noqa: BLE001 - fail open
        _fail("judge", "the transcript-read guard could not judge a call; it was allowed")
        return None
    if reason is None:
        return None
    try:
        return _turns().Deny(reason)
    except Exception:  # noqa: BLE001 - fail open
        _fail("turns", "the transcript-read guard could not reach turns; the call was "
                       "allowed")
        return None


def decide(call, *, roots: Iterable[tuple] | None = None,
           archives: Iterable[tuple[str, str]] | None = None,
           cowork_roots: Iterable[tuple[str, str] | str] | None = None) -> str | None:
    """The refusal for `call`, or None to let it run, as `judge` gives it but letting
    errors out. `roots` is `(harness, root)` or `(harness, root, held_in)` tuples,
    `transcript_roots(env)` when None; `archives` is `(harness, folder)` pairs compared as
    written, `archive_roots()` when None; `cowork_roots` is Cowork roots compared by path
    text alone without opening any Desktop folder, `guard_cowork_roots(env)` when None.
    When `roots` or `archives` is None and sessions' config names a cut list that can't
    be read, every call it judges that names a path is refused (`CUT_FAULT`)."""
    tool = getattr(call, "tool", None)
    harness = getattr(call, "harness", None)
    if not isinstance(tool, str) or tool not in CALLS.get(harness, ()):
        return None
    tool_input = getattr(call, "input", None)
    if not isinstance(tool_input, Mapping):
        return None
    env = _env(getattr(call, "env", None))
    cwd = _absolute(getattr(call, "cwd", None))
    home = _absolute(env.get("HOME") or (env.get("USERPROFILE") if _WINDOWS else None))
    fault = _cut_fault() if roots is None or archives is None else None
    if roots is None:
        roots = transcript_roots(env)
    if archives is None:
        archives = archive_roots()
    if cowork_roots is None:
        cowork_roots = guard_cowork_roots(env)
    plain_roots: list[tuple[str, str]] = []
    extra_archives: list[tuple[str, str]] = []
    extra_cowork: list[tuple[str, str]] = []
    for item in roots:
        if len(item) == 3:
            item_harness, item_root, held_in = item
            if held_in == "archive":
                extra_archives.append((item_harness, str(item_root)))
            elif held_in == "cowork":
                extra_cowork.append((item_harness, str(item_root)))
            else:
                plain_roots.append((item_harness, str(item_root)))
        else:
            item_harness, item_root = item
            plain_roots.append((item_harness, str(item_root)))
    for item in cowork_roots:
        if isinstance(item, str):
            extra_cowork.append(("claude", item))
        else:
            extra_cowork.append((item[0], str(item[1])))
    known = _known(plain_roots)
    kept = tuple((h, _normpath(archive_dir))
                 for h, archive_dir in (*archives, *extra_archives)
                 if isinstance(archive_dir, str) and _isabs(archive_dir))
    cowork_kept = tuple((h, _normpath(croot)) for h, croot in extra_cowork
                        if isinstance(croot, str) and _isabs(croot))
    if not known and not kept and not cowork_kept and fault is None:
        return None
    try:
        named = list(_named(harness, tool, tool_input, cwd, home, env=env))
    except _Unplaced as exc:
        return UNPLACED.format(what=exc.what, value=exc.value, reason=exc.reason)
    if fault is not None and named:
        what, path, _ = named[0]
        return CUT_FAULT.format(what=what, path=path, cut_list=fault[0], reason=fault[1])
    for what, path, reaches_below in named:
        hit = _under_written(path, kept)
        if hit is None and cowork_kept:
            hit = _under_cowork(path, cowork_kept, reaches_below=reaches_below)
        if hit is None and known:
            hit = _under_root(path, known)
        if hit is not None:
            return _deny(what, path, hit[0], hit[1])
    return None


def named_under(call, roots: Iterable[str | os.PathLike], *, reach: bool = False,
                escapes: Iterable[str] = (),
                exceptions: Mapping[str, Iterable[str | os.PathLike]] | None = None,
                strict: bool = False) -> tuple[str, ...]:
    """The roots of `roots` that `call` (turns' `ToolCall`) reaches, in the order given,
    each once, as the transcript-read guard reads a call's paths: each root a path the
    call names is at or under, and for any other call each root a file it touches is at
    or under, as turns' `touched_files` reads them. With `reach`, also each root at or
    under a path the call searches below, and, for a shell command, at or under its
    working folder. A shell command running one of this environment's own `moxi` verbs
    named in `escapes` (none by default) passes, as `escaped` reads it; the guard's own
    setting is not read. A path and a root are compared as written and by their real
    paths, and on Windows and macOS in any case; a root that isn't absolute is never
    reached.

    `exceptions` maps a root, keyed by its text as `roots` gives it, to folders under it
    that don't count: a path reaches that root only through a form of it, as written or
    real, that is at or under the root and at or under none of the root's exceptions,
    each compared as written and by its real path. A search below a path that holds the
    root (`reach`) reaches it whatever its exceptions, since the search reaches the rest
    of the root too. An exception that isn't absolute is never matched.

    With `strict` the call is read for a guard that fails closed
    (`moxi_sessions.strictread`): every tool by its input, every spelling of a path in a
    shell word or a pattern, a `..` after a link as the system follows it, and an escaped
    command's leading assignments and redirects judged like any command's. A call it
    can't read, or one past its bounds, raises ValueError.

    Without it a call of a tool or harness neither reader knows reaches nothing. Raises ValueError
    for a Pi path its reader can't place, since where it points can't be told, and
    LookupError when a call the guard doesn't read needs turns and turns can't be
    loaded."""
    env = _env(getattr(call, "env", None))
    home = _absolute(env.get("HOME") or (env.get("USERPROFILE") if _WINDOWS else None))
    if strict:
        from .strictread import named as strict_named

        return _reached(strict_named(call, home=home, reach=reach,
                                     escapes=frozenset(escapes)),
                        roots, exceptions, reach=reach)
    tool = getattr(call, "tool", None)
    harness = getattr(call, "harness", None)
    tool_input = getattr(call, "input", None)
    if not isinstance(tool, str) or not isinstance(tool_input, Mapping):
        return ()
    cwd = _absolute(getattr(call, "cwd", None))
    named: list[tuple[str, bool]] = []
    if tool in CALLS.get(harness, ()):
        try:
            named.extend((path, below)
                         for _what, path, below in _named(harness, tool, tool_input, cwd,
                                                         home, env=env,
                                                         verbs=frozenset(escapes)))
        except _Unplaced as exc:
            raise ValueError(f"{exc.what} {exc.value!r}, a path Pi's reader can't place "
                             f"({exc.reason})") from None
        if reach and cwd is not None and tool in SHELLS.get(harness, ()):
            named.append((cwd, True))
    else:
        for touched in _turns().touched_files(call):
            path = (_path(touched.path, cwd, home) if harness != "pi"
                    else _pi_write(touched.path, cwd, env))
            if path is not None:
                named.append((path, False))
    return _reached([({path, os.path.realpath(path)}, below)
                     for path, below in dict.fromkeys(named)], roots, exceptions, reach=reach)


def _reached(named: Iterable[tuple[Iterable[str], bool]],
             roots: Iterable[str | os.PathLike],
             exceptions: Mapping[str, Iterable[str | os.PathLike]] | None, *,
             reach: bool) -> tuple[str, ...]:
    """The roots of `roots` reached by the paths of `named`, each its forms (as written
    and real) and whether the call searches below it, as `named_under` compares them. The
    forms are kept sorted, so those under a root stand together and are found without
    working any path out again."""
    searched: set[str] = set()
    seen: set[str] = set()
    for forms, below in named:
        keys = {_compared(form) for form in forms}
        seen |= keys
        if below:
            searched |= keys
    if not seen:
        return ()
    ordered = sorted(seen)
    found: list[str] = []
    for root in roots:
        text = os.fspath(root)
        if not isinstance(text, str) or not _isabs(text) or text in found:
            continue
        keys = {_compared(form) for form in _forms(text)}
        if reach and any(not searched.isdisjoint(_above(key)) for key in keys):
            found.append(text)
            continue
        held = {path for key in keys for path in _held(ordered, key)}
        if not held:
            continue
        outs = {_compared(form) for each in (exceptions or {}).get(text, ())
                for form in _forms(os.fspath(each))}
        for out in outs:
            held.difference_update(_held(ordered, out))
        if held:
            found.append(text)
    return tuple(found)


def _held(ordered: list[str], key: str) -> list[str]:
    """The compared paths of the sorted `ordered` that are `key` or lie under it."""
    at = bisect.bisect_left(ordered, key)
    out = [key] if ordered[at:at + 1] == [key] else []
    under = key + _SEP
    first = bisect.bisect_left(ordered, under)
    stop = bisect.bisect_left(ordered, key + chr(ord(_SEP) + 1))
    return out + ordered[first:stop]


def _compared(path: str) -> str:
    """A normalized path as `named_under` compares it: in any case on Windows and macOS,
    with no separator at its end."""
    key = _key(path)
    return (key.casefold() if _MACOS else key).rstrip(_SEPS)


def _above(key: str) -> tuple[str, ...]:
    """A compared path and every folder above it."""
    out = [key]
    while (at := key.rfind(_SEP)) >= 0:
        key = key[:at]
        out.append(key)
    return tuple(out)


def _forms(text: object) -> set[str]:
    """An absolute path's two forms compared: as written, normalized, and real; none
    for anything else."""
    if not isinstance(text, str) or not _isabs(text):
        return set()
    written = _normpath(text)
    return {written, os.path.realpath(written)}


def _pi_write(value: object, cwd: str | None, env: Mapping[str, str]) -> str | None:
    """A Pi write call's path, read as Pi's `read` reads its path. Raises ValueError
    when Pi's reader can't place it."""
    try:
        named = list(_pi_named("read", {"path": value}, cwd, None, env))
    except _Unplaced as exc:
        raise ValueError(f"this write names {exc.value!r}, a path Pi's reader can't place "
                         f"({exc.reason})") from None
    return named[0][1] if named else None


def _named(harness: str, tool: str, tool_input: Mapping, cwd: str | None,
           home: str | None, *, env: Mapping[str, str] | None = None,
           verbs: frozenset[str] | None = None) -> Iterator[tuple[str, str, bool]]:
    """What the call names, as `(what it is, absolute path, reaches_below)` triples.
    `Read` and Pi's `read` reach only the file they name (`reaches_below=False`); `Grep`,
    `Glob`, Pi's `grep`, `find` and `ls`, and shell words reach what they name and
    everything below it (`reaches_below=True`). Pi's tools are told from Claude Code's by
    the call's harness, and a Pi path tool's path is read by the core's reader over `env`
    (`_pi_named`). A shell command escaped for `verbs` (`escapes()` when None) names
    nothing. Raises `_Unplaced` for a Pi path the core's reader can't place."""
    if harness == "pi":
        yield from _pi_named(tool, tool_input, cwd, home, os.environ if env is None else env,
                             verbs=verbs)
    elif harness == "muse":
        yield from _muse_named(tool, tool_input, cwd, home, verbs=verbs)
    elif tool == "Read":
        path = _path(tool_input.get("path" if harness == "copilot" else "file_path"), cwd,
                     home)
        if path is not None:
            yield "this Read names", path, False
    elif tool == "Grep":
        given = tool_input.get("path")
        path = _path(given, cwd, home) if given else cwd
        if path is not None:
            yield "this Grep searches", path, True
    elif tool == "Glob":
        given = tool_input.get("path")
        base = _path(given, cwd, home) if given else cwd
        pattern = tool_input.get("pattern")
        if isinstance(pattern, str) and pattern:
            path = _path(pattern, base, home)
        else:
            path = base
        if path is not None:
            yield "this Glob searches", path, True
    elif tool == "Bash":
        text = tool_input.get("command")
        yield from _shell_named(text, "sh", cwd, home, verbs=verbs)
        if harness == "copilot" and _WINDOWS:
            yield from _shell_named(text, "powershell", cwd, home, verbs=verbs)


def _muse_named(tool: str, tool_input: Mapping, cwd: str | None, home: str | None, *,
                verbs: frozenset[str] | None = None) -> Iterator[tuple[str, str, bool]]:
    """What a Muse call names: `read_file` its `path`; `search` each of its `paths` (a
    `path` too), or the working directory when it names none; a shell tool's `command`,
    read in the folder its `workdir` names, else the working directory, as PowerShell for
    `powershell` and `powershell_input` and as `sh` for the rest (`bash_input` and
    `powershell_input` text reaches the guard as `command`)."""
    if tool == "read_file":
        path = _path(tool_input.get("path"), cwd, home)
        if path is not None:
            yield "this read_file names", path, False
    elif tool == "search":
        given = tool_input.get("paths")
        values = [given] if isinstance(given, str) else (
            list(given) if isinstance(given, (list, tuple)) else [])
        values.append(tool_input.get("path"))
        paths = [p for p in (_path(v, cwd, home) for v in values) if p is not None]
        for path in paths or ([cwd] if cwd is not None else []):
            yield "this search searches", path, True
    else:
        base = _path(tool_input.get("workdir"), cwd, home) or cwd
        dialect = "powershell" if tool.startswith("powershell") else "sh"
        yield from _shell_named(tool_input.get("command"), dialect, base, home, verbs=verbs)


#: What a refusal calls each of Pi's path tools' call.
_PI_SAYS = {"read": "this read names", "grep": "this grep searches",
            "find": "this find searches", "ls": "this ls lists"}


class _Unplaced(Exception):
    """A Pi path tool's path the core's reader can't place: what the call is, the path as
    given, and why."""

    def __init__(self, what: str, value: str, reason: str):
        super().__init__(reason)
        self.what, self.value, self.reason = what, value, reason


def _pi_named(tool: str, tool_input: Mapping, cwd: str | None, home: str | None,
              env: Mapping[str, str], *, verbs: frozenset[str] | None = None
              ) -> Iterator[tuple[str, str, bool]]:
    """What a Pi call names: `read` its `path`; `grep`, `find` and `ls` their `path`, or
    the working directory when they name none (a `find`'s `pattern` is not joined), each
    path read by the core's reader in its tool form (`moxi.paths.pi_path`): odd spaces made
    plain, one leading `@` dropped, Pi's Windows drive and `file://` rules, and a `~` in
    Pi's own home (a leading `$HOME` or `${HOME}` is taken as that home too). Raises
    `_Unplaced` when the reader can't place it, or when it leads with `$HOME` or `${HOME}`
    and the reader can't place Pi's home, so the call is refused rather than let through.
    `bash` its `command` read as `sh`, `powershell` its `command` read as PowerShell, each
    `~` in them placed in `home`, the guard's shared home, since a shell expands its own."""
    if tool in _PI_SAYS:
        from moxi.paths import pi_path

        given = tool_input.get("path")
        if isinstance(given, str) and given:
            try:
                given = pi_path(given, env, tool=True, windows=_WINDOWS)
            except LookupError as exc:
                raise _Unplaced(_PI_SAYS[tool], tool_input["path"], str(exc)) from None
        pi_home = None
        if isinstance(given, str) and any(
                given == prefix or (given.startswith(prefix) and given[len(prefix)] in _SEPS)
                for prefix in ("${HOME}", "$HOME")):
            try:
                given_home = pi_path("~", env, windows=_WINDOWS)
            except LookupError as exc:
                raise _Unplaced(_PI_SAYS[tool], tool_input["path"], str(exc)) from None
            pi_home = _absolute(given_home)
            if pi_home is None:
                reason = f"Pi's home {given_home!r} is not an absolute path"
                raise _Unplaced(_PI_SAYS[tool], tool_input["path"], reason)
        if tool == "read":
            path = _path(given, cwd, pi_home)
        else:
            path = _path(given, cwd, pi_home) if given else cwd
        if path is not None:
            yield _PI_SAYS[tool], path, tool != "read"
    elif tool == "bash":
        yield from _shell_named(tool_input.get("command"), "sh", cwd, home, verbs=verbs)
    elif tool == "powershell":
        yield from _shell_named(tool_input.get("command"), "powershell", cwd, home,
                                verbs=verbs)


def _shell_named(text: object, dialect: str, cwd: str | None, home: str | None, *,
                 verbs: frozenset[str] | None = None) -> Iterator[tuple[str, str, bool]]:
    """The paths a shell call's words name, each simple command judged on its own and one
    escaped for `verbs` (`escapes()` when None) passed (`escaped`)."""
    for words in commands(text, dialect):
        if escaped(words, home, verbs):
            continue
        named = (_past_assignments(words) or words)[0]
        for word in words:
            for value in _values(word):
                if not _pathlike(value):
                    continue
                path = _path(value, cwd, home)
                if path is not None:
                    yield f"the shell command `{named}` names", path, True


# --- the roots --------------------------------------------------------------------------

def transcript_roots(env: Mapping[str, str] | None = None) -> tuple[tuple[str, str], ...]:
    """Each harness's whole-folder non-archive transcript roots as `(harness, root)`:
    configured roots, every `live`, `cloud` or `uploaded` root from `source.roots()` over
    `env` (this process's environment when None), and each folder of the configured cut
    list not listed from an archive folder (a list that can't be read adds none). Raises
    `moxi.config.ConfigError` when the config file cannot be read."""
    from .shape import HARNESSES
    from .source import ARCHIVE, COWORK, _roots_of

    roots_env = dict(os.environ if env is None else env)
    out: list[tuple[str, str]] = list(_configured_roots())
    for harness in HARNESSES:
        for hr in _roots_of(harness, roots_env, existing_cowork_only=False):
            if ARCHIVE not in (hr.held_in, hr.cut_from) and hr.held_in != COWORK:
                out.append((harness, str(hr.path)))
    return tuple(dict.fromkeys(out))


def guard_cowork_roots(env: Mapping[str, str] | None = None) -> tuple[tuple[str, str], ...]:
    """Every Cowork root (`(harness, root)`) for `env` when `cowork.enabled` is true,
    without opening or stating any Desktop folder. Empty when `cowork.enabled` is false.
    Raises `moxi.config.ConfigError` when the config file cannot be read."""
    from .shape import CLAUDE
    from .source import COWORK, _roots_of

    roots_env = dict(os.environ if env is None else env)
    out = [(CLAUDE, str(hr.path))
           for hr in _roots_of(CLAUDE, roots_env, existing_cowork_only=False)
           if hr.held_in == COWORK]
    return tuple(dict.fromkeys(out))


def _configured_roots() -> tuple[tuple[str, str], ...]:
    """The roots sessions' config names, read again only when its file changes."""
    return _configured()[0]


def archive_roots() -> tuple[tuple[str, str], ...]:
    """Each archive folder sessions' config names, as `(harness, folder)`, read again only
    when its file changes, then each folder of the configured cut list that was listed
    from an archive folder (a list that can't be read adds none). Raises
    `moxi.config.ConfigError` when the config file cannot be read."""
    from moxi.config import ConfigError

    from .shape import HARNESSES
    from .source import ARCHIVE, configured_cut

    kept = _configured()[2]
    try:
        cut = configured_cut()
    except ConfigError:
        return kept                      # `decide` refuses while the list can't be read
    if cut is None:
        return kept
    listed = tuple((harness, str(hr.path)) for harness in HARNESSES
                   for hr in cut.roots(harness) if hr.cut_from == ARCHIVE)
    return tuple(dict.fromkeys((*kept, *listed)))


def _cut_fault() -> tuple[str, str] | None:
    """`(the list's path, why)` while sessions' config names a cut list that can't be
    read, else None. Raises `moxi.config.ConfigError` when the config file cannot be
    read."""
    from moxi.config import ConfigError

    from .settings import cut_list
    from .source import configured_cut

    named = cut_list()
    if named is None:
        return None
    try:
        configured_cut()
    except ConfigError as exc:
        return str(named), exc.problem
    return None


def escapes() -> frozenset[str]:
    """The verbs on `guard.transcript_read_escapes`, read again only when sessions' config
    file changes. Raises `moxi.config.ConfigError` when the file cannot be read."""
    return _configured()[1]


def _configured() -> tuple:
    """The roots sessions' config names, its escape verbs and its archive folders, read
    again only when its file changes."""
    from moxi.paths import Layout

    from .archives import ARCHIVE_KEYS, archive_dirs
    from .settings import MODULE, current
    from .source import ROOT_KEYS

    path = Layout(MODULE).config_file()
    key = (str(path), _stat(path))
    with _lock:
        if _config_cache[0] == key:
            return _config_cache[1]
    settings = current()
    roots = tuple((harness, str(settings[k])) for harness, k in ROOT_KEYS.items()
                  if settings[k] is not None)
    kept = tuple((harness, archive_dir) for harness in ARCHIVE_KEYS
                 for archive_dir in archive_dirs(harness))
    found = (roots, frozenset(settings[ESCAPES_KEY]), kept)
    with _lock:
        _config_cache[:] = [key, found]
    return found


def _stat(path) -> tuple | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def _known(roots: Iterable[tuple[str, str]]) -> tuple[tuple[str, str, str], ...]:
    """Each root as `(harness, as named, the form compared)`, both its lexical form and
    its real path."""
    out = []
    for harness, r in roots:
        if not isinstance(r, str) or not _isabs(r):
            continue
        lexical = _normpath(r)
        out.append((harness, lexical, lexical))
        real = os.path.realpath(lexical)
        if real != lexical:
            out.append((harness, lexical, real))
    return tuple(out)


def _under_written(path: str, kept) -> tuple[str, str] | None:
    """`(harness, folder)` of the first archive folder `path` is or lies under, both as
    written; nothing is resolved."""
    for harness, archive_dir in kept:
        if _within(path, archive_dir):
            return harness, archive_dir
    return None


def _under_cowork(path: str, cowork_kept, *, reaches_below: bool) -> tuple[str, str] | None:
    """`(harness, root)` when `path` reaches a Cowork session file under one of
    `cowork_kept`, decided by path text alone without touching any Desktop folder.

    A session folder is a segment matching `LOCAL_SESSION_DIR` within `MAX_DEPTH` (5)
    segments of the root (`local_<id>.json` is no session folder). Covered paths are a
    session folder's `.claude/projects` (and anything below it) and its `audit.jsonl`.
    Folders that may hold one are the root itself, any path under it of fewer than 5
    segments with no session folder among them, a session folder, and a session folder's
    `.claude`. `reaches_below=False` (`Read`) refuses only covered paths; `reaches_below=True`
    (`Grep`, `Glob`, shell words) refuses covered paths and folders that may hold one.
    """
    from .cowork import AUDIT_NAME, LOCAL_SESSION_DIR, MAX_DEPTH

    for harness, root_dir in cowork_kept:
        if path == root_dir:
            if reaches_below:
                return harness, root_dir
            continue
        prefix = root_dir.rstrip(_SEPS) + _SEP
        if not path.startswith(prefix):
            continue
        parts = tuple(seg for seg in path[len(prefix):].split(_SEP) if seg)
        session_idx = next(
            (idx for idx in range(min(len(parts), MAX_DEPTH))
             if LOCAL_SESSION_DIR.match(parts[idx]) is not None),
            None,
        )
        if session_idx is None:
            if reaches_below and len(parts) < MAX_DEPTH:
                return harness, root_dir
            continue
        rest = parts[session_idx + 1:]
        if not rest or rest == (".claude",):
            if reaches_below:
                return harness, root_dir
            continue
        if rest[0] == AUDIT_NAME:
            return harness, root_dir
        if len(rest) >= 2 and rest[0] == ".claude" and rest[1] == "projects":
            return harness, root_dir
    return None


def _under_root(path: str, known) -> tuple[str, str] | None:
    """`(harness, root)` of the first root `path` is or lies under, by its lexical form or
    its real path; None when none."""
    forms = {path, os.path.realpath(path)}
    for harness, named, form in known:
        if any(_within(p, form) for p in forms):
            return harness, named
    return None


# --- paths ------------------------------------------------------------------------------

def _isabs(p: str) -> bool:
    """Whether `p` is absolute by this system's rules: on Windows, a drive and its root
    or a share."""
    if not _WINDOWS:
        return p.startswith("/")
    drive, rest = ntpath.splitdrive(p)
    return bool(drive) and (rest.startswith(("/", "\\")) or drive[:2] in ("//", "\\\\"))


def _normpath(p: str) -> str:
    if _WINDOWS:
        return ntpath.normpath(p)
    return "/" + posixpath.normpath(p).lstrip("/")


def _key(p: str) -> str:
    """A normalized path as it is compared: on Windows in lower case, with `\\`."""
    return ntpath.normcase(p) if _WINDOWS else p


def _within(path: str, top_dir: str, *, fold: bool = False) -> bool:
    """Whether `path` is `top_dir` or lies under it, both normalized; with `fold`, in any
    case."""
    path, top_dir = _key(path), _key(top_dir)
    if fold:
        path, top_dir = path.casefold(), top_dir.casefold()
    return path == top_dir or path.startswith(top_dir.rstrip(_SEPS) + _SEP)


def _absolute(p: object) -> str | None:
    if isinstance(p, str) and _isabs(p):
        return _normpath(p)
    return None


def _path(value: object, base: str | None, home: str | None) -> str | None:
    """`value` as an absolute path: `~`, `$HOME` and `${HOME}` taken from `home`, a
    relative one joined to `base`, cut at its first wildcard to the directory before it.
    A word's substitution, which turns' shell reader gives as a NUL, cuts it there: the
    text before it is the path's start. None when it can't be placed."""
    if not isinstance(value, str) or not value:
        return None
    value = value.partition("\0")[0]
    for prefix in _HOME_PREFIXES:
        if value == prefix or (value.startswith(prefix) and value[len(prefix)] in _SEPS):
            if home is None:
                return None
            value = home + value[len(prefix):]
            break
    cut = min((i for i in (value.find(c) for c in _GLOB) if i >= 0), default=-1)
    if cut >= 0:
        value = value[:cut]
        value = value[:max(value.rfind(sep) for sep in _SEPS) + 1]
    if not _isabs(value):
        if base is None:
            return None
        value = base + _SEP + value
    return _normpath(value)


def _pathlike(word: str) -> bool:
    return (word.startswith(("/", "~", "$HOME", "${HOME}")) or _divided(word)
            or word in (".", ".."))


def _divided(text: str) -> bool:
    return any(sep in text for sep in _SEPS)


def _values(word: str) -> Iterator[str]:
    """The word, and the value of a `--name=value` or `NAME=value` word; for each that
    holds a substitution (a NUL), also the text after each one, up to the next, when that
    starts like an absolute path (`$(x)/<path>`, `$(x)$HOME/<path>`,
    `$(x)/<path>$(y)`, and on Windows `$(x)C:/<path>`)."""
    found = [word]
    name, eq, value = word.partition("=")
    if eq and value and not _divided(name):
        found.append(value)
    for each in found:
        yield each
        for piece in each.split("\0")[1:]:
            if piece.startswith(_TAIL_STARTS) or _isabs(piece):
                yield piece


# --- the shell --------------------------------------------------------------------------

def commands(text: object, dialect: str = "sh", depth: int = DEPTH) -> list[list[str]]:
    """The simple commands of a shell call's `text`, read in `dialect` by turns' shell
    reader, each as its words with quotes taken off, then the word each of its
    redirects names (so `wc -l < f` names `f`), then the words bash splits those into
    where a `${...}` default is used (each word's `fields`).

    The commands of each substitution in a command, a word's, a redirect's or an unquoted
    heredoc's body's, follow it, read at the same `depth`: a substitution runs in the same
    shell. So do the commands of each script the command hands a shell (turns'
    `shell_scripts`), read in that shell's dialect at `depth - 1` while `depth` is above
    0; the words such a script was made from are then left out of the command's own. At
    `depth` 0 a script is not read, and its words stay. A substitution stands in its word
    as a NUL. A list of words is written back into `sh` text with `shlex.join` and read
    the same way. Text the reader can't read (nested too deep) gives no commands."""
    if isinstance(text, (list, tuple)) and all(isinstance(w, str) for w in text):
        if not text:
            return []
        text, dialect = shlex.join(text), "sh"
    elif not isinstance(text, str):
        return []
    turns = _turns()
    shell = turns.read_shell(text, dialect=dialect)
    scripts = turns.shell_scripts(shell, dialect=dialect) if depth > 0 else ()
    out: list[list[str]] = []
    for index, command in enumerate(shell.commands):
        own = [script for script in scripts if script.command_index == index]
        taken = {i for script in own for i in script.word_indexes}
        words = [w.text for i, w in enumerate(command.words) if i not in taken]
        targets = [r.target for r in command.redirects if r.target is not None]
        words += [target.text for target in targets]
        words += [f for i, w in enumerate(command.words) if i not in taken
                  for f in w.fields]
        words += [f for target in targets for f in target.fields]
        if words:
            out.append(words)
        subs = [sub for w in command.words for sub in w.subs]
        for r in command.redirects:
            subs += r.subs
            if r.target is not None:
                subs += r.target.subs
        for sub in subs:
            out.extend(commands(sub, dialect, depth))
        for script in own:
            out.extend(commands(script.text, script.dialect, depth - 1))
    return out


def _past_assignments(words: list[str]) -> list[str]:
    """The words from the command word on, past leading `NAME=value` assignments."""
    i = 0
    while i < len(words):
        name, eq, _ = words[i].partition("=")
        if not (eq and name and (name[0].isalpha() or name[0] == "_")
                and all(ch.isalnum() or ch == "_" for ch in name)):
            break
        i += 1
    return words[i:]


def escaped(words: list[str], home: str | None = None,
            verbs: Iterable[str] | None = None) -> bool:
    """Whether the simple command runs one of this environment's own `moxi` verbs named in
    `verbs` (`escapes()` when None): `moxi`, or the absolute path (or `~/` path, with
    `home`) of this environment's `moxi`, then one of those verbs."""
    words = _past_assignments(words)
    if len(words) < 2:
        return False
    if words[1] not in (escapes() if verbs is None else frozenset(verbs)):
        return False
    first = words[0]
    if first == "moxi":
        return True
    if first[:1] == "~" and first[1:2] and first[1:2] in _SEPS and home is not None:
        first = home + first[1:]
    if not _isabs(first) or "\0" in first:
        return False
    own = own_moxi()
    if own is None:
        return False
    return (_key(_normpath(first)) == _key(own)
            or os.path.realpath(first) == os.path.realpath(own)
            or (_WINDOWS and _key(_normpath(first)) == _key(own) + ".exe"))


def own_moxi() -> str | None:
    """This environment's `moxi` script, as an absolute path, or None when it has no
    scripts directory."""
    scripts = sysconfig.get_path("scripts")
    if not scripts:
        return None
    return _normpath(os.path.join(os.path.abspath(scripts), "moxi"))


# --- the rest ---------------------------------------------------------------------------

def _env(value) -> Mapping[str, str]:
    if isinstance(value, Mapping) and value:
        return value
    return os.environ


def _turns():
    from moxi import modules

    found = modules.load("turns")
    if not found.ok or found.api is None:
        raise LookupError(f"turns is {found.state}: {found.reason}")
    return found.api


def _fail(kind: str, message: str) -> None:
    import logging

    log = logging.getLogger(LOGGER)
    with _lock:
        first = kind not in _said
        _said.add(kind)
    if first:
        log.warning(message, exc_info=True)


__all__ = ["NAME", "GUARD_ID", "SWITCH", "CALLS", "ESCAPES_KEY", "ESCAPES", "DENY", "judge",
           "decide", "named_under", "transcript_roots", "guard_cowork_roots", "escapes",
           "commands", "escaped", "own_moxi", "reset"]
