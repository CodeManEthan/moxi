"""The snapshot-read guard: turns' guard that keeps an agent in a snapshot seat off live
places.

turns calls `judge(call)` before a covered tool call, in the session's endpoint, in a
session `in_seat` turns the guard on for: one whose launch set `SNAPSHOT_ENV` (the seat's
run folder), while memory's `guard.snapshot_read` reads true there. In a seat memory's
config is the snapshot's copy, which sets it true. It answers None (let the call run) or
turns' `Deny(reason)`.

**What it refuses.** The run's protected paths (`snapshot_seat.load_protected`), each a
live folder or file with its kind and, for a folder, the folders under it that don't
count (memory's live data folder holds the snapshots, and the seat's snapshot's frozen
`notes/` and this run's `work/` are its exceptions). A call is refused when:

- it names a loopback address (`localhost`, `127.x.x.x`, `::1` and the other forms
  sessions' local-path cut reads, `find_loopback`), where Moxi's pages and connector
  answer with live memory and sessions: a shell command, a web or MCP tool, any call but
  the file tools (`NO_ADDRESS`, Grok's `read_file`, `grep` and `list_dir` and
  Antigravity's `read_file`, `write_file` and `edit_file` among them), whose text names
  files, not addresses;
- a command in it may set or unset a variable the launch set for the seat
  (`snapshot_seat.seat_variables`), since a `moxi` command would then read live places: a
  word holds its name, whatever the command, other than to read it (`$NAME`), or `env -i`
  clears it (`changed_env`);
- a path it names, or a file it writes, is at or under a protected entry and under none
  of its exceptions, compared as written and by its real path;
- it searches below a path (a `Grep` or `Glob`, Pi's `grep`, `find` and `ls`, Muse's
  `search`, Grok's `grep` and `list_dir`, every shell word, a path in the input of a tool
  the reader doesn't know, and a shell command's or a pathless `Grep`'s, `Glob`'s,
  `search`'s, `grep`'s or `list_dir`'s working folder) and a protected entry lies at or
  under it, whatever its exceptions: `~`, `/`, a drive's root or any folder holding one;
- it writes (Claude Code's `Write`, `Edit`, `MultiEdit` and `NotebookEdit`, a Codex
  patch, OpenCode's and Pi's `write` and `edit`, Copilot's `Write` and `Edit`, Muse's
  and Antigravity's `write_file` and `edit_file`) under the snapshot and outside the run
  clone's folder (`Protected.work_dir`: this run's `work/`, or the caller's for a seat
  launched from a seat that works in the caller's clone). The frozen notes are open to
  reads, not writes; a write in the run's clone is the run's own. Grok's write tools have
  no names here, since none is known, so a Grok write under the snapshot itself is not
  refused as a write; one that names a live place is still refused as reaching it;
- in a sandboxed seat (the run folder holds its canary, `snapshot_sandbox`), it writes a
  Claude Code settings file (`settings.json` or `settings.local.json`) in a `.claude`
  folder under the run clone's folder, the seat's working folder included, or in the
  harness's own folder (`SETTINGS_WRITE`): Claude Code may read such a file again while
  the session runs, and it could widen the sandbox, while its Write and Edit tools run
  outside the sandbox. Only Claude Code's write tools are read for it, since in this
  version the sandbox runs Claude Code seats alone.

The paths a call names are read by sessions' reader, the one its transcript-read guard
uses, in its strict reading (`named_under` with `strict`, interface 14), which reads a
known file tool by its fields and any other tool by its input: a `command` as shell text,
and any string that is a path. A shell
command running `moxi sessions` passes whatever paths its own arguments name (`ESCAPES`):
in a seat sessions reads past sessions only through the snapshot's cut list. Its leading
assignments and its redirects are judged like any command's.

**What it covers** (`CALLS`). Every call of Claude Code, Pi, Grok and Antigravity,
Codex's shell and patches, OpenCode's shell and writes, Copilot's shell, reads, searches
and writes, and Muse's shells, `read_file`, `search` and writes. A Grok or Antigravity
tool this module doesn't name is read by its input, as any tool the strict reading doesn't
know, and not let run unread. Other tools of Codex, OpenCode, Copilot and Muse, and every
call of any other harness, are not read.

**Fail closed.** It acts only in a test seat, so a call it can't judge is refused: a run
folder whose protected paths don't read, a sessions without the reader, and what the
strict reading can't read (a command nested too deep, a relative path with no working
folder, an Antigravity `read_file` with no `Path` it can read, a `~` with no home, a `..`
after a wildcard, a write whose file doesn't read, a Pi path Pi's reader can't place, a
call past the reader's bounds, such as one naming more than about a thousand existing
files). Its guard's `on_error` is `deny` as well.

**A nudge, not a wall.** These get past it, as past any reader of calls: a path built
while a command runs (`python -c` joining strings, a variable, a substitution), one
inside a quoted program or message or a heredoc's text, one relative to a folder the
command changed to, a link a wildcard finds, and prose that mentions a path, such as a
subagent's prompt; and a change to a seat's variable made by a script written and then run,
through a name put together as the command runs, by a redirect that keeps its descriptor's
number in it (`exec {NAME}>file`), or by another program.

Importing this module imports only the standard library; memory, sessions and turns load
at the first call that needs them.
"""

from __future__ import annotations

import _thread
import os
from collections.abc import Iterable, Mapping
from pathlib import Path

#: The variable that names a seat's run folder; set, the process runs in a snapshot seat.
SNAPSHOT_ENV = "MOXI_MEMORY_SNAPSHOT"
#: The guard's name in memory's `GUARDS`, its id, and the setting `in_seat` reads.
GUARD_NAME = "snapshot-read"
GUARD_ID = f"memory.{GUARD_NAME}"
SETTING = "guard.snapshot_read"
#: The tools it covers, per harness: every call of Claude Code, Pi, Grok and
#: Antigravity, Codex's and OpenCode's shell and write calls, Copilot's shell, reads,
#: searches and writes, and Muse's shells, reads, searches and writes.
CALLS = {"antigravity": ("*",), "claude": ("*",), "codex": ("Bash", "apply_patch"),
         "copilot": ("Bash", "Edit", "Glob", "Grep", "Read", "Write"),
         "grok": ("*",),
         "muse": ("bash", "bash_input", "edit_file", "monitor", "powershell",
                  "powershell_input", "read_file", "search", "write_file"),
         "opencode": ("bash", "edit", "shell", "write"), "pi": ("*",)}
#: The file tools, per harness, whose text names files and not addresses, so no loopback
#: address is looked for in it.
NO_ADDRESS = {"antigravity": frozenset({"edit_file", "read_file", "write_file"}),
              "claude": frozenset({"Edit", "Glob", "Grep", "MultiEdit", "NotebookEdit",
                                   "Read", "Write"}),
              "codex": frozenset({"apply_patch"}),
              "copilot": frozenset({"Edit", "Glob", "Grep", "Read", "Write"}),
              "grok": frozenset({"grep", "list_dir", "read_file"}),
              "muse": frozenset({"edit_file", "read_file", "search", "write_file"}),
              "opencode": frozenset({"edit", "write"}),
              "pi": frozenset({"edit", "find", "grep", "ls", "read", "write"})}
#: The tools that write a file, per harness. Grok has none, since its write tools' names
#: aren't known.
WRITES = {"antigravity": frozenset({"edit_file", "write_file"}),
          "claude": frozenset({"Edit", "MultiEdit", "NotebookEdit", "Write"}),
          "codex": frozenset({"apply_patch"}),
          "copilot": frozenset({"Edit", "Write"}),
          "muse": frozenset({"edit_file", "write_file"}),
          "opencode": frozenset({"edit", "write"}),
          "pi": frozenset({"edit", "write"})}
#: The `moxi` verbs whose shell commands pass whatever paths their arguments name.
ESCAPES = ("sessions",)
#: sessions' interface that offers the strict `named_under`, `changed_env` and
#: `find_loopback`.
SESSIONS_INTERFACE = 14
#: How each kind of protected entry is named in a refusal.
KIND_SAYS = {"git": "git folder", "history": "harness history file",
             "module": "Moxi module folder", "notes": "notes folder",
             "repo": "git repository", "transcripts": "transcript folder",
             "worktree": "linked worktree"}

_SAYS = "Refused before it ran (memory snapshot-read guard): "
_SEAT = (" This session runs on a snapshot: memory, past sessions and notes as they stood "
         "at a past moment, and no live place may reach it. Read the notes as they stood "
         "then under {notes}, read a past session with `moxi sessions read <session>`, "
         "and search with `moxi memory search`.")
REACHED = _SAYS + "this call reaches {path}, a live {kind}." + _SEAT
WRITTEN = (_SAYS + "this call writes under {snapshot}, the snapshot this session runs on, "
           "which no agent changes." + _SEAT)
CHANGED = (_SAYS + "this command changes {name}, or names it other than to read it "
           "(${name}), and this session was launched with it to stay on its snapshot."
           + _SEAT)
LOOPBACK = (_SAYS + "this call names {address}, a loopback address, where Moxi's pages "
            "and connector answer with live memory and sessions." + _SEAT)
SETTINGS_WRITE = (_SAYS + "this call writes {path}, a Claude Code settings file, and this "
                  "seat runs its shell commands in a sandbox that such a file could widen."
                  + _SEAT)
BROKEN = (_SAYS + "the guard can't judge this call ({reason}), and in a snapshot seat it "
          "refuses what it can't judge.")

_lock = _thread.allocate_lock()
_cache: list = [None, None]


def reset() -> None:
    """Forget the cached protected paths (tests)."""
    with _lock:
        _cache[:] = [None, None]


def in_seat(env: Mapping[str, str]) -> bool:
    """turns' `sessions` function: True in a session whose launch set `SNAPSHOT_ENV`,
    unless memory's `guard.snapshot_read` reads false there. A config that doesn't read
    turns the guard on, since a seat fails closed."""
    if not (env or {}).get(SNAPSHOT_ENV, "").strip():
        return False
    try:
        from . import settings

        return bool(settings.read(env)[SETTING])
    except Exception:  # noqa: BLE001 - a seat whose config won't read keeps its guard
        return True


def judge(call):
    """turns' judge for `memory.snapshot-read`: None, or turns' `Deny(reason)`."""
    from moxi_turns import Deny

    try:
        reason = decide(call)
    except Exception as exc:  # noqa: BLE001 - fail closed: only a test seat runs it
        reason = BROKEN.format(reason=f"{type(exc).__name__}: {exc}")
    return None if reason is None else Deny(reason)


def decide(call) -> str | None:
    """The refusal for `call`, or None to let it run, as `judge` gives it but letting
    errors out. A call made outside a seat (no `SNAPSHOT_ENV` in its environment, or this
    process's when the call carries none) is let run."""
    env = getattr(call, "env", None)
    if not isinstance(env, Mapping) or not env:
        env = os.environ
    run_dir = env.get(SNAPSHOT_ENV, "").strip()
    if not run_dir:
        return None
    protected = _protected(run_dir)
    sessions = sessions_api()
    notes = str(Path(protected.snapshot_dir) / _notes_dir_name())
    harness, tool = getattr(call, "harness", None), getattr(call, "tool", None)
    if tool not in NO_ADDRESS.get(harness, ()):
        for text in _texts(getattr(call, "input", None)):
            address = sessions.find_loopback(text)
            if address is not None:
                return LOOPBACK.format(address=address, notes=notes)
    roots, exceptions, kinds = _roots(protected.entries)
    try:
        changed = sessions.changed_env(call, _seat_variables())
        if changed is not None:
            return CHANGED.format(name=changed, notes=notes)
        reached = sessions.named_under(call, roots, reach=True, escapes=ESCAPES,
                                       exceptions=exceptions, strict=True)
        writable = _work_dir(protected)
        written = (sessions.named_under(
            call, [protected.snapshot_dir], strict=True,
            exceptions={protected.snapshot_dir: (writable,)} if writable else None)
            if tool in WRITES.get(harness, ()) else ())
    except ValueError as exc:
        return BROKEN.format(reason=str(exc))
    if reached:
        return REACHED.format(path=reached[0], kind=KIND_SAYS.get(kinds[reached[0]],
                                                                  "place"), notes=notes)
    if written:
        return WRITTEN.format(snapshot=protected.snapshot_dir, notes=notes)
    if harness == _SETTINGS_HARNESS and tool in WRITES[harness]:
        path = _settings_write(call, protected, run_dir, env)
        if path is not None:
            return SETTINGS_WRITE.format(path=path, notes=notes)
    return None


#: The harness whose settings files a sandboxed seat keeps from its write tools, and the
#: input field each of its write tools names its file by.
_SETTINGS_HARNESS = "claude"
_FILE_FIELDS = ("file_path", "notebook_path")


def _settings_write(call, protected, run_dir: str, env: Mapping[str, str]) -> str | None:
    """The settings file a write call of a sandboxed seat writes, or None."""
    from . import snapshot_sandbox

    if not snapshot_sandbox.sandboxed(run_dir):
        return None
    tool_input = getattr(call, "input", None)
    if not isinstance(tool_input, Mapping):
        return None
    for name in _FILE_FIELDS:
        value = tool_input.get(name)
        if not isinstance(value, str) or not value:
            continue
        path = os.path.expanduser(value)
        if not os.path.isabs(path):
            cwd = getattr(call, "cwd", None)
            if not isinstance(cwd, str) or not cwd:
                raise ValueError(f"the write names {value}, a relative path, with no "
                                 "working folder")
            path = os.path.join(cwd, path)
        if snapshot_sandbox.is_settings_file(os.path.normpath(path),
                                             work_dir=protected.work_dir, env=env):
            return value
    return None


def _roots(entries) -> tuple[list[str], dict[str, tuple[str, ...]], dict[str, str]]:
    """Each entry's path and real path as roots, each mapped to its entry's exceptions in
    both forms, and to its kind. A root two entries share keeps only the exceptions both
    give."""
    roots: list[str] = []
    exceptions: dict[str, set[str]] = {}
    kinds: dict[str, str] = {}
    for entry in entries:
        outs = {form for pair in entry.exceptions for form in pair}
        for text in dict.fromkeys((entry.path, entry.real)):
            if text in exceptions:
                exceptions[text] &= outs
                continue
            roots.append(text)
            exceptions[text] = set(outs)
            kinds[text] = entry.kind
    return roots, {k: tuple(sorted(v)) for k, v in exceptions.items() if v}, kinds


def _protected(run_dir: str):
    """The run's protected paths, read again only when its file changes. Raises
    `OSError` or `ValueError` when they don't read."""
    from .snapshot_seat import PROTECTED, load_protected

    st = os.stat(Path(run_dir) / PROTECTED)
    key = (run_dir, st.st_mtime_ns, st.st_size, st.st_ino)
    with _lock:
        if _cache[0] == key:
            return _cache[1]
    found = load_protected(run_dir)
    with _lock:
        _cache[:] = [key, found]
    return found


def sessions_api():
    """sessions' API at `SESSIONS_INTERFACE`. Raises LookupError when the sessions installed
    doesn't offer it."""
    from moxi import modules

    found = modules.load("sessions", interface=SESSIONS_INTERFACE)
    if found.api is None:
        raise LookupError(f"the guard needs sessions with interface {SESSIONS_INTERFACE}: "
                          f"{found.reason or found.state}")
    return found.api


def _work_dir(protected) -> str | None:
    """The run clone's folder the seat may write in, the one write under the snapshot
    that is allowed (`Protected.work_dir`), or None when it isn't an absolute path."""
    work = os.path.normpath(protected.work_dir) if protected.work_dir else ""
    return work if os.path.isabs(work) else None


def _notes_dir_name() -> str:
    from .snapshot import NOTES_DIR

    return NOTES_DIR


def _seat_variables() -> tuple[str, ...]:
    from .snapshot_seat import seat_variables

    return seat_variables()


def _texts(value: object) -> Iterable[str]:
    """Every string in a tool's input, at any depth, keys left out."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


__all__ = [
    # keep-sorted start
    "CALLS",
    "ESCAPES",
    "GUARD_ID",
    "GUARD_NAME",
    "KIND_SAYS",
    "NO_ADDRESS",
    "SESSIONS_INTERFACE",
    "SETTING",
    "SETTINGS_WRITE",
    "SNAPSHOT_ENV",
    "WRITES",
    "decide",
    "in_seat",
    "judge",
    "reset",
    "sessions_api",
    # keep-sorted end
]
