"""Which of Moxi's own programs are still open, asked on Windows before a package changes.

Windows neither removes nor writes over a program that runs, and a `moxi` command that is
still open (one that started a session, say) can keep even its `moxi.exe` from being
renamed (`moxi.install._moxi_moved_aside`). uv then can't write `moxi.exe` again, removes
the tool's whole environment, and no `moxi` command starts any more. So `moxi install` and
`moxi uninstall` look here (`programs`) before they change a package, a unit or a setup,
and change nothing while something is open.

What counts is each process whose program lies in the environment or is one of the `moxi`
executables uv put on PATH. Left out are the running command with the launchers that
started it, and what the core's gate runs (`python -m moxi run --record MODULE/NAME`, each
module's daemons and timers): an uninstall stops its module's own, and the others keep no
`moxi.exe` open, so that at worst uv stops at one of their programs with the environment
still there. A `moxi` command under a gate counts all the same.
"""

from __future__ import annotations

import ntpath
import os
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

_WINDOWS = sys.platform == "win32"
#: How much of a command line is shown.
_SHOWN_CHARS = 70


@dataclass(frozen=True)
class Process:
    """One process: its parent's pid, its start in seconds since the epoch, the path of
    its program, and its command line, empty where it wasn't read."""

    parent: int
    started: float
    program: str
    words: tuple[str, ...] = ()


def programs(prefix: str | os.PathLike, executables: Sequence[str | os.PathLike]) -> list[str]:
    """What is open of the environment `prefix` and its `executables`, each as a refusal
    names it; one started by another that is named is left out. Empty off Windows, and
    where the processes can't be read."""
    if not _WINDOWS:
        return []
    try:
        ours = _Ours(prefix, executables)
        return _named(_processes(ours), ours, os.getpid())
    except Exception:  # noqa: BLE001 - a look that fails stops no install
        return []


class _Ours:
    """Whether a program is one of Moxi's (`holds`), or a `moxi` executable (`is_moxi`)."""

    def __init__(self, prefix, executables):
        self.prefixes = tuple({_key(path).rstrip("\\") + "\\"
                               for path in (prefix, os.path.realpath(prefix))})
        self.executables = {_key(path) for path in executables}

    def is_moxi(self, program: str) -> bool:
        return _key(program) in self.executables

    def holds(self, program: str) -> bool:
        return self.is_moxi(program) or _key(program).startswith(self.prefixes)


def _key(path) -> str:
    return ntpath.normcase(ntpath.normpath(os.fspath(path)))


def _processes(ours: _Ours) -> dict[int, Process]:
    """Each process this account may read, by pid, with the command line of Moxi's own.
    Raises `OSError` where the system gives no parents, without which this command's own
    launchers can't be told from another's."""
    import psutil

    from . import proc

    parents = proc._windows_parents()
    if parents is None:
        raise OSError("no process list")
    found = {}
    for process in psutil.process_iter():
        if process.pid not in parents:
            continue  # it started since
        try:
            program, started = process.exe(), process.create_time()
        except (psutil.Error, OSError):
            continue
        words = proc.cmdline(process.pid) if ours.holds(program) else None
        found[process.pid] = Process(parents[process.pid], started, program,
                                     tuple(words or ()))
    return found


def _named(found: Mapping[int, Process], ours: _Ours, me: int) -> list[str]:
    own = {me}
    for pid in _parents(found, me):
        if not ours.holds(found[pid].program):
            break
        own.add(pid)
    left = {pid for pid, process in found.items()
            if pid not in own and ours.holds(process.program)
            and (ours.is_moxi(process.program)
                 or not any(_is_gate(found[p].words) for p in (pid, *_parents(found, pid))))}
    return [_text(found, pid) for pid in sorted(left)
            if left.isdisjoint(_parents(found, pid))]


def _parents(found: Mapping[int, Process], pid: int) -> Iterator[int]:
    """The pids of the process `pid`'s parents, nearest first. One that started later than
    its child holds the pid of a parent that has ended, and ends the line."""
    while pid in found:
        parent = found[pid].parent
        if parent not in found or parent == pid or found[parent].started > found[pid].started:
            return
        yield parent
        pid = parent


def _is_gate(words: Sequence[str]) -> bool:
    text = " ".join(words)
    return " -m moxi run " in text and " --record " in text


def _text(found: Mapping[int, Process], pid: int) -> str:
    """The command as it was typed, for one of Moxi's programs, with its pid; for another
    than `moxi`, what started it too."""
    process = found[pid]
    words = list(process.words)
    # A script's launcher starts the environment's Python with its own path.
    if len(words) > 1 and words[1].lower().endswith(".exe"):
        del words[0]
    name = ntpath.splitext(ntpath.basename(words[0] if words else process.program))[0]
    scripted = not name.lower().startswith("python")
    shown = " ".join([name, *words[1:]]) if scripted else name
    if len(shown) > _SHOWN_CHARS:
        shown = shown[:_SHOWN_CHARS].rstrip() + "..."
    text = f"`{shown}` (process {pid}"
    parent = next(_parents(found, pid), None)
    if name.lower() != "moxi" and parent is not None:
        text += f", started by {ntpath.basename(found[parent].program)}, process {parent}"
    return text + ")"
