"""The transcript-read guard: turns' guard that keeps agents out of harness transcripts.

turns calls `judge(call)` before a covered tool call, in the session's endpoint, when the
guard `sessions.transcript-read` is on: by sessions' switch `guard.transcript_read`, which
an install leaves off and lists, or by naming the guard on turns' `guards.run`. It answers None (let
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
  under Claude Code, is not judged, nor is one harness's tool name under another, Grok's
  and Antigravity's included.
  A call a script of Pi's codemode tool makes is judged as a call of its own; the
  codemode call itself is not judged.
- Copilot's, whose hooks give Claude Code's tool names with Copilot's own inputs: `Read`
  by its `path`, and `Grep` and `Glob` as Claude Code's.
- Muse's `read_file` by its `path`, and `search` by each of its `paths` (or a `path`), or
  the call's working directory when it names none.
- Grok's, in the tool sets its agent type picks: `read_file` by its `target_file` and by
  the codex set's `file_path`, `hashline_read` by its `target_file` and `Read` by its
  `path`; `grep`, `hashline_grep`, `Grep` and `grep_files` by their `path`, `list_dir` by
  its `target_directory` and by the codex set's `dir_path`, and `Glob` by its
  `target_directory`, or the call's working directory when they name none (a call that
  names both of its fields is read by both, a `glob` or `include` filters names and is not
  joined, and a `Glob`'s `glob_pattern` is joined to its folder up to its first wildcard).
  A set that brings other names is not judged by them.
- Antigravity's `read_file` by its `Path`. One with no `Path` that can be read (missing,
  empty or no string) can't be checked, so the judge raises (below).
- A shell command (Claude Code's `Bash`, Codex's shell tool, which Codex's hooks also
  name `Bash`, Copilot's `Bash`, Muse's `bash`, `monitor` and the text `bash_input` types,
  Grok's `run_terminal_command`, `monitor` and `Shell`, Antigravity's `run_command` (its
  `command`, which turns adds, else its `CommandLine`) and Pi's `bash`, read as `sh`, and Pi's and
  Muse's `powershell` and the text Muse's `powershell_input` types, read in turns'
  PowerShell dialect; Copilot's `Bash`, Grok's and Antigravity's shell tools are read in
  both on Windows, since their names don't say which shell runs them, Muse's in the
  folder their `workdir` names and Grok's `Shell` in the one its `working_directory`
  names), by the paths turns'
  shell-path reader (`shell_paths`) finds in its words, redirects, substitutions and the
  scripts it hands a shell. A command is refused
  for a path as its word writes it, and for one its text settles: a variable assigned in
  the same call put in where it is used, a relative path or a bare word joined to the
  folder a literal `cd` went to, and a glob that can match a root or something under one,
  whether or not a file is there. A glob is compared with each root by its text
  (`ShellPath.near`); then turns' `glob_links` looks, within its limits, for matches a
  symbolic link carries into a root, and opens no archive folder or Cowork root. A glob,
  variable or `cd` that stops above a root passes, as a path above one does. Codex's list
  of words is written back into shell text (`shlex.join`) and read as `sh`.

**On Windows** a path is absolute when it names a drive (`C:\\` or `C:/`) or a share, either
separator divides it, `~` and `$HOME` take `HOME` (else `USERPROFILE`, as Git Bash does),
paths are compared without regard to case, a word holding a `\\` is read as a path too, and
a program is named with or without its `.exe`.

The roots are each harness's roots in `source.roots()` over the launch's environment
(`transcript_roots`) but its archive folders and Cowork roots: the reading process's live
root, every configured account in the core `accounts` list, the store of pulled cloud
Claude Code sessions (`cloud.store_root()`, whether or not it exists yet), and any other
root that is not one of those, compared by path text and by real path. Each archive folder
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

Copilot's session root is narrowed the same way, by that same check. Under it (the
configured `copilot.sessions`, else `$COPILOT_HOME/session-state`, else the home's
`.copilot/session-state`), a session folder's `events.jsonl` and `workspace.yaml` are
refused for every tool. The root and a session folder are refused for a search, which
reaches below them (`Grep`, `Glob`, Pi's `grep`, `find` and `ls`, and shell words), and
pass for `Read` and Pi's `read`. Everything else under a session folder passes, `plan.md`,
`files/`, `research/` and `checkpoints/` among them. The root is compared by its path
text, as a Cowork root is, so judging opens no session folder.

The chat upload store is a transcript root.
A refusal names `--harness <h>` in its `moxi sessions` commands for every harness but
Claude Code.

**The escape.** A simple command that runs one of this environment's own `moxi` verbs
named on `guard.transcript_read_escapes` (`moxi sessions` by default; as `moxi`, or by the
absolute path of this environment's `moxi`) passes whatever paths its words name. The
command after it on the same line is judged on its own, so `moxi sessions root; cat
<transcript>` is refused. sessions' own reads happen in its own
process, which is no tool call, so the guard never sees them.

**A nudge, not a boundary.** A variable the call doesn't set, a path built at run
time, a brace expansion, a heredoc's body fed to anything but a shell, or a script file gets
past it. Of a word that holds a substitution, the text before its first one is judged, and
so is the text after each one, up to the next, when that starts with `/`, `~`, `$HOME` or
`${HOME}`. A text past the reader's limits is judged by its paths as written.

**The roots a call reaches (`named_under`).** The same reader, opened to other guards: it
gives the roots of a list that a call's paths, as they are written, are at or under, less
any folder the caller names as an exception of a root. A shell command's globs, variables
and `cd` are not followed for it; an Antigravity `read_file` with no `Path` reaches nothing
there. Beside the guard's own calls it reads every file a write call touches as turns' `touched_files` reads them
(Claude Code's `Write`, `Edit`, `MultiEdit` and `NotebookEdit`, OpenCode's and Pi's
`write` and `edit`, and each file of a Codex `apply_patch`, both ends of a move), which
the transcript-read guard does not judge. With `reach` it also gives each root at or under
a path the call searches below (a `Grep` or `Glob` path, Pi's `grep`, `find` and `ls`, Muse's
`search`, Grok's searches, and every shell word), and a shell command searches its working folder too. Paths and roots
are compared as written and by their real paths, and on Windows and macOS in any case. A
shell command passes as an escape only for the verbs its caller names, never by this
guard's setting. With `strict` it reads a call for a guard that must fail closed
(`moxi_sessions.strictread`). The transcript-read guard does not call it, so what it
refuses is unchanged.

**What raises.** A judge that can't check a call raises, and None means it looked. The
judge raises what `decide` raises: sessions' config that can't be read, a list of accounts
in the core's config that can't be read (it would leave those accounts' roots out), a turns
that can't be loaded or offers no shell interface, an Antigravity `read_file` with no `Path`
it can read (a ValueError naming the tool and the field), and any other error of its own;
and it raises when turns can't be reached for the refusal. A call of a tool it doesn't
cover, or with no other input it can read, is no fault: it isn't the guard's. Each fault is logged
once per kind and process. The guard's `on_error` is `allow`, so where someone is asked
turns lets the call run with one line that says it was not checked, and one fault never
refuses every read everywhere; sessions' doctor shows the fault too. A cut list that
can't be read refuses (above), as it lets nothing through it would refuse.

Importing this module imports only the standard library; the core and sessions' own
modules load at the first call that needs them.
"""

from __future__ import annotations

import _thread
import bisect
import ntpath
import os
import posixpath
import sys
import sysconfig
from collections.abc import Iterable, Iterator, Mapping

#: The guard's name in sessions' `GUARDS`, its id, and its switch in sessions' settings.
NAME = "transcript-read"
GUARD_ID = f"sessions.{NAME}"
SWITCH = "guard.transcript_read"
#: The tools it covers, per harness.
CALLS = {"antigravity": ("read_file", "run_command"),
         "claude": ("Read", "Grep", "Glob", "Bash"), "codex": ("Bash",),
         "copilot": ("Bash", "Glob", "Grep", "Read"),
         "grok": ("Glob", "Grep", "Read", "Shell", "grep", "grep_files", "hashline_grep",
                  "hashline_read", "list_dir", "monitor", "read_file",
                  "run_terminal_command"),
         "muse": ("bash", "bash_input", "monitor", "powershell", "powershell_input",
                  "read_file", "search"),
         "pi": ("read", "grep", "find", "ls", "bash", "powershell")}
#: The logger a problem goes to.
LOGGER = "moxi.sessions"
#: The key naming the verbs of this environment's `moxi` that pass whatever paths they
#: name, and its shipped default (settings.toml holds the same list).
ESCAPES_KEY = "guard.transcript_read_escapes"
ESCAPES = frozenset({"sessions"})
#: How many scripts deep a script handed to a shell inside another is read.
DEPTH = 3
#: The tools of `CALLS` that run a shell command, per harness, each with the dialect its
#: `command` is read in (`_shell_dialects` adds one on Windows).
SHELLS = {"antigravity": {"run_command": "sh"},
          "claude": {"Bash": "sh"}, "codex": {"Bash": "sh"}, "copilot": {"Bash": "sh"},
          "grok": {"Shell": "sh", "monitor": "sh", "run_terminal_command": "sh"},
          "muse": {"bash": "sh", "bash_input": "sh", "monitor": "sh",
                   "powershell": "powershell", "powershell_input": "powershell"},
          "pi": {"bash": "sh", "powershell": "powershell"}}
#: The shell tools whose name doesn't say which shell runs them on Windows, so their
#: command is read in PowerShell's dialect there too, by this guard and the strict reading.
_EITHER_SHELL = frozenset({("antigravity", "run_command"), ("copilot", "Bash"),
                          ("grok", "Shell"), ("grok", "monitor"),
                          ("grok", "run_terminal_command")})
#: The turns interface whose `shell_paths` and `glob_links` read a shell command.
SHELL_INTERFACE = 9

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
    """turns' judge for `sessions.transcript-read`: None, or turns' `Deny(reason)`. Raises
    what `decide` raises, and LookupError when turns can't be reached for the refusal,
    each logged once per kind."""
    try:
        reason = decide(call)
    except Exception:
        _fail("judge", "the transcript-read guard could not check a call")
        raise
    if reason is None:
        return None
    try:
        return _turns().Deny(reason)
    except Exception:
        _fail("turns", "the transcript-read guard could not reach turns for its refusal")
        raise


def decide(call, *, roots: Iterable[tuple] | None = None,
           archives: Iterable[tuple[str, str]] | None = None,
           cowork_roots: Iterable[tuple[str, str] | str] | None = None) -> str | None:
    """The refusal for `call`, or None to let it run, as `judge` gives it. Raises when it
    can't check the call (the module's "What raises"). `roots` is `(harness, root)` or `(harness, root, held_in)` tuples,
    `transcript_roots(env)` when None; `archives` is `(harness, folder)` pairs compared as
    written, `archive_roots()` when None; `cowork_roots` is Cowork roots compared by path
    text alone without opening any Desktop folder, `guard_cowork_roots(env)` when None.
    A copilot root in `roots` is judged with those roots and narrowed to a session
    folder's `events.jsonl` and `workspace.yaml`.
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
        _accounts_read(env)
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
            elif item_harness == "copilot":
                extra_cowork.append((item_harness, str(item_root)))
            else:
                plain_roots.append((item_harness, str(item_root)))
        else:
            item_harness, item_root = item
            if item_harness == "copilot":
                extra_cowork.append((item_harness, str(item_root)))
            else:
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
    shells = _shells(harness, tool, tool_input, cwd, home)
    try:
        named = (list(_named(harness, tool, tool_input, cwd, home, env=env))
                 if shells is None else
                 [found for shell in shells for found in _shell_named(shell, home)])
    except _Unplaced as exc:
        return UNPLACED.format(what=exc.what, value=exc.value, reason=exc.reason)
    except _NoPath as exc:
        raise ValueError(str(exc)) from None
    if fault is not None and named:
        what, path, _ = named[0]
        return CUT_FAULT.format(what=what, path=path, cut_list=fault[0], reason=fault[1])
    def judged():
        yield from named
        for shell in shells or ():
            unopened = [top for _harness, top in (*kept, *cowork_kept)]
            yield from _shell_resolved(shell, home, unopened,
                                       [*unopened, *(form for _h, _r, form in known)])

    for what, path, reaches_below in judged():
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
    each once, as the transcript-read guard reads a call's paths as written: each root a
    path the call names is at or under, and for any other call each root a file it touches
    is at or under, as turns' `touched_files` reads them. With `reach`, also each root at or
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
        shells = _shells(harness, tool, tool_input, cwd, home)
        try:
            named.extend((path, below) for _what, path, below in (
                _named(harness, tool, tool_input, cwd, home, env=env) if shells is None
                else (found for shell in shells
                      for found in _shell_named(shell, home, frozenset(escapes)))))
        except _NoPath:
            pass                          # it names no path, as a read with none
        except _Unplaced as exc:
            raise ValueError(f"{exc.what} {exc.value!r}, a path Pi's reader can't place "
                             f"({exc.reason})") from None
        if reach and cwd is not None and shells is not None:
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
        named = list(_pi_named("read", {"path": value}, cwd, env))
    except _Unplaced as exc:
        raise ValueError(f"this write names {exc.value!r}, a path Pi's reader can't place "
                         f"({exc.reason})") from None
    return named[0][1] if named else None


def _named(harness: str, tool: str, tool_input: Mapping, cwd: str | None,
           home: str | None, *, env: Mapping[str, str] | None = None
           ) -> Iterator[tuple[str, str, bool]]:
    """What a call of a tool that is no shell names, as `(what it is, absolute path,
    reaches_below)` triples. `Read` and Pi's `read` reach only the file they name
    (`reaches_below=False`); `Grep`, `Glob` and Pi's `grep`, `find` and `ls` reach what they
    name and everything below it (`reaches_below=True`). Pi's tools are told from Claude
    Code's by the call's harness, and a Pi path tool's path is read by the core's reader over
    `env` (`_pi_named`). Raises `_Unplaced` for a Pi path the core's reader can't place."""
    if harness == "pi":
        yield from _pi_named(tool, tool_input, cwd, os.environ if env is None else env)
    elif harness == "muse":
        yield from _muse_named(tool, tool_input, cwd, home)
    elif harness == "grok":
        yield from _grok_named(tool, tool_input, cwd, home)
    elif harness == "antigravity":
        yield from _antigravity_named(tool, tool_input, cwd, home)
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


def _muse_named(tool: str, tool_input: Mapping, cwd: str | None, home: str | None
                ) -> Iterator[tuple[str, str, bool]]:
    """What a Muse call of a tool that is no shell names: `read_file` its `path`; `search`
    each of its `paths` (a `path` too), or the working directory when it names none."""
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


def _grok_named(tool: str, tool_input: Mapping, cwd: str | None, home: str | None
                ) -> Iterator[tuple[str, str, bool]]:
    """What a Grok call of a tool that is no shell names, in the tool sets Grok's agent
    type picks: `read_file` its `target_file` and its `file_path`, `hashline_read` its
    `target_file` and `Read` its `path`; `grep`, `hashline_grep`, `Grep` and `grep_files`
    their `path`, `list_dir` its `target_directory` and its `dir_path`, and `Glob` its
    `target_directory`, or the working directory when they name none. A call that names
    both of its fields is read by both. A `Glob`'s `glob_pattern` is also joined to its
    folder, up to its first wildcard, since Grok searches for it at any depth below. A
    `glob` or `include` filters names and is not joined."""
    if tool in _GROK_READS:
        key, what = _GROK_READS[tool]
        for field in (key, *_GROK_CODEX_FIELDS.get(tool, ())):
            path = _path(tool_input.get(field), cwd, home)
            if path is not None:
                yield what, path, False
    elif tool in _GROK_SEARCHES or tool in _GROK_SET_SEARCHES:
        key, what = _GROK_SEARCHES.get(tool) or _GROK_SET_SEARCHES[tool]
        fields = (key, *_GROK_CODEX_FIELDS.get(tool, ()))
        named = [tool_input[field] for field in fields if tool_input.get(field)]
        for path in [_path(given, cwd, home) for given in named] if named else [cwd]:
            if path is not None:
                yield what, path, True
            pattern = tool_input.get("glob_pattern") if tool == "Glob" else None
            joined = _path(pattern, path, home) if pattern else None
            if joined is not None and joined != path:
                yield what, joined, True


#: Grok's tools that read the one file they name: the key of its path and what a refusal
#: calls the call. `Read` is the cursor set's, `hashline_read` the hashline set's.
_GROK_READS = {"Read": ("path", "this Read names"),
               "hashline_read": ("target_file", "this hashline_read names"),
               "read_file": ("target_file", "this read_file names")}
#: Grok's tools that reach below the path they name: the key of that path and what a
#: refusal calls the call. The strict reading (`moxi_sessions.strictread`) reads these
#: two by their fields.
_GROK_SEARCHES = {"grep": ("path", "this grep searches"),
                  "list_dir": ("target_directory", "this list_dir lists")}
#: The same for the searches of Grok's other tool sets: the cursor set's `Grep` and
#: `Glob`, the hashline set's `hashline_grep` and the codex set's `grep_files`. The strict
#: reading reads them by their input, as any tool it doesn't name.
_GROK_SET_SEARCHES = {"Glob": ("target_directory", "this Glob searches"),
                      "Grep": ("path", "this Grep searches"),
                      "grep_files": ("path", "this grep_files searches"),
                      "hashline_grep": ("path", "this hashline_grep searches")}
#: The other field each of these takes in the codex set, read as well as its own: that
#: set's `read_file` names its file by `file_path` and its `list_dir` its folder by
#: `dir_path`. The strict reading reads only the fields above.
_GROK_CODEX_FIELDS = {"list_dir": ("dir_path",),
                      "read_file": ("file_path",)}


class _NoPath(ValueError):
    """A call of a file tool whose path field is missing, empty or no string, so where it
    reads can't be told."""


def _antigravity_named(tool: str, tool_input: Mapping, cwd: str | None, home: str | None
                       ) -> Iterator[tuple[str, str, bool]]:
    """What an Antigravity call of a tool that is no shell names: `read_file` its `Path`.
    Raises `_NoPath` when that is missing, empty or no string, naming the tool and the
    field only."""
    if tool == "read_file":
        given = tool_input.get("Path")
        if not isinstance(given, str) or not given:
            raise _NoPath("Antigravity's read_file call has no Path the guard can read")
        path = _path(given, cwd, home)
        if path is not None:
            yield "this read_file names", path, False


#: What a refusal calls each of Pi's path tools' call.
_PI_SAYS = {"read": "this read names", "grep": "this grep searches",
            "find": "this find searches", "ls": "this ls lists"}


class _Unplaced(Exception):
    """A Pi path tool's path the core's reader can't place: what the call is, the path as
    given, and why."""

    def __init__(self, what: str, value: str, reason: str):
        super().__init__(reason)
        self.what, self.value, self.reason = what, value, reason


def _pi_named(tool: str, tool_input: Mapping, cwd: str | None,
              env: Mapping[str, str]) -> Iterator[tuple[str, str, bool]]:
    """What a Pi call names: `read` its `path`; `grep`, `find` and `ls` their `path`, or
    the working directory when they name none (a `find`'s `pattern` is not joined), each
    path read by the core's reader in its tool form (`moxi.paths.pi_path`): odd spaces made
    plain, one leading `@` dropped, Pi's Windows drive and `file://` rules, and a `~` in
    Pi's own home (a leading `$HOME` or `${HOME}` is taken as that home too). Raises
    `_Unplaced` when the reader can't place it, or when it leads with `$HOME` or `${HOME}`
    and the reader can't place Pi's home, so the call is refused rather than let through."""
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


def _shell_dialects(harness: str, tool: str) -> tuple[str, ...]:
    """The dialects a shell tool's command is read in, none for any other tool: the one
    `SHELLS` gives, and on Windows PowerShell's too for Copilot's `Bash`, Grok's
    `run_terminal_command`, `monitor` and `Shell` and Antigravity's `run_command`
    (`_EITHER_SHELL`), since their names don't say which shell runs them there."""
    dialect = SHELLS.get(harness, {}).get(tool)
    if dialect is None:
        return ()
    if (harness, tool) in _EITHER_SHELL and _WINDOWS:
        return (dialect, "powershell")
    return (dialect,)


def _shells(harness: str, tool: str, tool_input: Mapping, cwd: str | None,
            home: str | None) -> tuple | None:
    """The paths a shell tool's command names (turns' `ShellPaths`), one for each dialect it
    is read in, each `~` in it placed in `home`, the guard's shared home, since a shell
    expands its own; None for any other tool. A Muse command is read in the folder its
    `workdir` names, else the working directory (`bash_input` and `powershell_input` text
    reaches the guard as `command`), and a Grok `Shell` command in the folder its
    `working_directory` names, else the working directory. An Antigravity `run_command`
    that comes without the `command` turns adds is read by its own `CommandLine`."""
    dialects = _shell_dialects(harness, tool)
    if not dialects:
        return None
    if harness == "muse":
        cwd = _path(tool_input.get("workdir"), cwd, home) or cwd
    elif harness == "grok" and tool == "Shell":
        cwd = _path(tool_input.get("working_directory"), cwd, home) or cwd
    shell_paths = _turns(SHELL_INTERFACE).shell_paths
    return tuple(shell_paths(_shell_command(harness, tool_input), dialect=dialect, cwd=cwd,
                             home=home, windows=_WINDOWS) for dialect in dialects)


def _shell_command(harness: object, tool_input: Mapping) -> object:
    """A shell call's command: its `command`, or for Antigravity, when it has none, its
    `CommandLine`."""
    if harness == "antigravity" and "command" not in tool_input:
        return tool_input.get("CommandLine")
    return tool_input.get("command")


def _shell_passed(paths, home: str | None, verbs: frozenset[str] | None) -> Iterator[tuple]:
    """`(the command's name, path)` for each of turns' `paths`, each simple command judged
    on its own and one escaped for `verbs` (`escapes()` when None) left out (`escaped`)."""
    words, passed, name = None, False, ""
    for path in paths:
        if path.words is not words:
            words = path.words
            passed = escaped(list(words), home, verbs)
            name = (_past_assignments(list(words)) or words)[0]
        if not passed:
            yield name, path


def _shell_named(shell, home: str | None, verbs: frozenset[str] | None = None
                 ) -> Iterator[tuple[str, str, bool]]:
    """The paths a shell call's words name as they are written, as `_named` gives them."""
    for name, path in _shell_passed(shell.written, home, verbs):
        yield f"the shell command `{name}` names", path.path, True


def _shell_resolved(shell, home: str | None, unopened: list[str], tops: list[str]
                    ) -> Iterator[tuple[str, str, bool]]:
    """The paths a shell call's text settles through a variable, a `cd` or a glob, as
    `_named` gives them: for a glob, each path at or under a folder of `tops` it can match,
    by its text and then through the links there now, opening nothing under `unopened`. A
    bare word counts only after a `cd`."""
    globs, seen = [], set()
    for name, path in _shell_passed(shell.resolved, home, None):
        key = (path.path, path.pattern, path.dialect)
        if not path.via or (path.bare and "cd" not in path.via) or key in seen:
            continue
        seen.add(key)
        if path.pattern is None:
            yield f"the shell command `{name}` reaches", path.path, True
        else:
            globs.append(path)
            yield from _matched(name, path, tops)
    if globs:
        links = _turns(SHELL_INTERFACE).glob_links(globs, untouched=unopened)
        for name, path in _shell_passed(links.resolved, home, None):
            if path.pattern is None:
                yield f"the shell command `{name}` reaches", path.path, True
            else:
                yield from _matched(name, path, tops)


def _matched(name: str, path, tops: list[str]) -> Iterator[tuple[str, str, bool]]:
    """What a glob can match at or under each folder of `tops`."""
    for top in tops:
        met = path.near(top)
        if met is not None and _within(met, _normpath(top)):
            yield f"the shell command `{name}` can match", met, True


# --- the roots --------------------------------------------------------------------------

def transcript_roots(env: Mapping[str, str] | None = None) -> tuple[tuple[str, str], ...]:
    """Each harness's whole-folder non-archive transcript roots as `(harness, root)`:
    configured roots, every `live`, `cloud` or `uploaded` root from `source.roots()` over
    `env` (this process's environment when None), the cloud store whether or not it
    exists, and each folder of the configured cut list not listed from an archive folder
    (a list that can't be read adds none). Raises `moxi.config.ConfigError` when the
    config file cannot be read."""
    from .shape import HARNESSES
    from .source import ARCHIVE, COWORK, _roots_of

    roots_env = dict(os.environ if env is None else env)
    out: list[tuple[str, str]] = list(_configured_roots())
    for harness in HARNESSES:
        for hr in _roots_of(harness, roots_env, existing_only=False,
                            include_archives=False):
            if ARCHIVE not in (hr.held_in, hr.cut_from) and hr.held_in != COWORK:
                out.append((harness, str(hr.path)))
    return tuple(dict.fromkeys(out))


def _accounts_read(env: Mapping[str, str]) -> None:
    """Raise `moxi.config.ConfigError` when the core's list of accounts can't be read:
    `transcript_roots` then leaves out the roots of every account but the reading
    process's own, which would let through a read the guard refuses."""
    from moxi import accounts

    accounts.configured(dict(env))


def guard_cowork_roots(env: Mapping[str, str] | None = None) -> tuple[tuple[str, str], ...]:
    """Every Cowork root (`(harness, root)`) for `env` when `cowork.enabled` is true,
    without opening or stating any Desktop folder. Empty when `cowork.enabled` is false.
    Raises `moxi.config.ConfigError` when the config file cannot be read."""
    from .shape import CLAUDE
    from .source import COWORK, _roots_of

    roots_env = dict(os.environ if env is None else env)
    out = [(CLAUDE, str(hr.path))
           for hr in _roots_of(CLAUDE, roots_env, existing_only=False,
                               include_archives=False)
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
                  if k is not None and settings[k] is not None)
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
    """`(harness, root)` when `path` reaches a covered file under one of `cowork_kept`,
    decided by path text alone without touching the folder.

    A Cowork session folder is a segment matching `LOCAL_SESSION_DIR` within `MAX_DEPTH`
    (5) segments of the root (`local_<id>.json` is no session folder). Covered paths are
    a session folder's `.claude/projects` (and anything below it) and its `audit.jsonl`.
    Folders that may hold one are the root itself, any path under it of fewer than 5
    segments with no session folder among them, a session folder, and a session folder's
    `.claude`. `reaches_below=False` (`Read`) refuses only covered paths; `reaches_below=True`
    (`Grep`, `Glob`, shell words) refuses covered paths and folders that may hold one.

    A Copilot root (harness `copilot`) uses the same rule with its own files. A session
    folder is the first segment under the root. Covered paths are that folder's
    `events.jsonl` and `workspace.yaml`. The root and a session folder may hold one, so
    a search refuses them and a `Read` of either passes. Anything else under the root
    passes.
    """
    from .copilot import EVENTS_FILE
    from .cowork import AUDIT_NAME, LOCAL_SESSION_DIR, MAX_DEPTH

    copilot_files = frozenset({EVENTS_FILE, "workspace.yaml"})
    for harness, root_dir in cowork_kept:
        if harness == "copilot":
            if _copilot_session_hit(path, root_dir, copilot_files, reaches_below=reaches_below):
                return harness, root_dir
            continue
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


def _copilot_session_hit(path: str, root_dir: str, covered: frozenset[str], *,
                         reaches_below: bool) -> bool:
    """Whether `path` is a Copilot session's `events.jsonl` or `workspace.yaml` under
    `root_dir`, or a search of the root or of that session folder. Path text only."""
    if not _within(path, root_dir):
        return False
    path_key, root_key = _key(path), _key(root_dir)
    if path_key == root_key:
        return reaches_below
    prefix = root_key.rstrip(_SEPS) + _SEP
    parts = tuple(seg for seg in path_key[len(prefix):].split(_SEP) if seg)
    if len(parts) <= 1:
        return reaches_below
    return parts[1] in covered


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
    A NUL, which no file's name holds, cuts it too. None when it can't be placed."""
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


# --- the escape -------------------------------------------------------------------------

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


def _turns(interface: int | None = None):
    """turns' API. Raises LookupError when turns can't be loaded, or doesn't offer
    `interface`."""
    from moxi import modules

    found = modules.load("turns", interface=interface)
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
           "escaped", "own_moxi", "reset"]
