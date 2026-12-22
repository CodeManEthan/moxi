"""What the walk's process view reads, for a row's failure message.

`chain` gives one line for the asking process's interpreter (sys.executable, its real
path, sys.orig_argv, and the __PYVENV_LAUNCHER__ variable that a macOS framework build's
bin/python3.x stub sets), then one line for each process from `pid` (default: this one)
up, as the view reads it: its program and whether it is a pytest run, as the walk reads
them, the system's name for it, the path of the file it runs, and its argv's first 400
characters. A row's child that runs in a process of its own puts `SOURCE`, the
function's own source, before its code.
"""

from __future__ import annotations

import inspect


def chain(pid: int | None = None, limit: int = 8) -> str:
    import os
    import sys

    import psutil

    from moxi.terminal import _view, _walk

    view = _view.default_view()
    walker = _walk._Walk(view, _walk.Run(0, "", "", None),
                         is_windows=bool(getattr(view, "windows", False)))
    lines = [f"here: executable {sys.executable!r} real "
             f"{os.path.realpath(sys.executable)!r} orig_argv "
             f"{list(getattr(sys, 'orig_argv', []))!r} launcher "
             f"{os.environ.get('__PYVENV_LAUNCHER__')!r}"]
    pid = os.getpid() if pid is None else pid
    while pid > 0 and len(lines) <= limit:
        try:
            found = view.read(pid)
        except Exception as exc:  # noqa: BLE001 -- a failed read is what the line shows
            lines.append(f"{pid}: {type(exc).__name__} {exc}")
            break
        try:
            exe = psutil.Process(pid).exe()
        except Exception as exc:  # noqa: BLE001 -- as above
            exe = f"<{type(exc).__name__}>"
        argv = list(found.argv or ())
        lines.append(f"{pid}: program {walker.program(found)!r} pytest run "
                     f"{walker.pytest_run(argv)} name {found.name!r} exe {exe!r} "
                     f"argv {repr(argv)[:400]}")
        pid = found.parent
    return "\n".join(lines)


SOURCE = "from __future__ import annotations\n" + inspect.getsource(chain)
