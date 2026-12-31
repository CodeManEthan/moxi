"""Processes: a process's ancestry, for `find(pid=…)`, and a child's stdin.

A command run inside a session finds its own endpoint by walking up from its own pid to
the harness process the endpoint names. `ProcView` reads each parent through
`moxi.proc.parent`, on every platform the core reads one; a test hands in its own.
"""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence

#: How long a child a host stops gets between SIGTERM and SIGKILL.
TERM_GRACE = 5.0

# Opens the file named first as fd 0, then becomes the program named next, with the
# arguments after it (its own name first). The exec keeps the pid and the start time,
# so whatever watches the pid watches the program.
_STDIN_EXEC = (
    "import os, sys\n"
    "fd = os.open(sys.argv[1], os.O_RDWR | getattr(os, 'O_NOCTTY', 0))\n"
    "if fd != 0:\n"
    "    os.dup2(fd, 0)\n"
    "    os.close(fd)\n"
    "os.execv(sys.argv[2], sys.argv[3:])\n"
)


def with_stdin(path, argv: Sequence[str], env: Mapping[str, str] | None = None) -> list[str]:
    """`argv` run with `path` as its stdin, for a spawn that cannot set a child's stdin
    (`moxi.proc.spawn` leaves it the parent's own). A short interpreter opens `path`
    as fd 0 and then execs the program, which keeps its pid. The program is looked up
    on `env`'s PATH (this process's when None) first, so a missing one raises
    `FileNotFoundError` here, as `Popen` would."""
    argv = [os.fspath(part) for part in argv]
    search = (os.environ if env is None else env).get("PATH", os.defpath)
    program = shutil.which(argv[0], path=search)
    if program is None:
        raise FileNotFoundError(f"{argv[0]} is not on PATH")
    return [sys.executable, "-I", "-S", "-c", _STDIN_EXEC, os.fspath(path),
            os.path.abspath(program), *argv]


class ProcView:
    """Reads a process's parent through `moxi.proc.parent`."""

    def parent(self, pid: int) -> int | None:
        """The parent pid of `pid`: 0 when no parent is visible, None when there is no
        such process to read."""
        from moxi import proc

        return proc.parent(pid)

    def ancestry(self, pid: int, limit: int = 4096) -> Iterator[int]:
        """`pid` itself, then each ancestor up to (not including) pid 0."""
        seen: set[int] = set()
        while pid and pid > 0 and pid not in seen and len(seen) < limit:
            seen.add(pid)
            yield pid
            parent = self.parent(pid)
            if parent is None:
                return
            pid = parent


DEFAULT = ProcView()

__all__ = ["DEFAULT", "ProcView", "TERM_GRACE", "with_stdin"]
