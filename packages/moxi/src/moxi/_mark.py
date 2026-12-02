"""The start mark: a variable every process a Moxi program starts carries.

Importing the `moxi` package calls `note()` once: it keeps whether `MOXI_STARTED_BY` was
in the environment this process started with (`started_by`), then sets it in
`os.environ` when it wasn't, naming this program. So every child that inherits or copies
a Moxi program's environment carries it, and `marked` adds it to an environment built
from scratch. The mark can stop this account's terminal record from being written, never
cause one: a process that started with it is one Moxi started.

`note()` also keeps the names of the environment the process started with
(`start_names`, names only, never values): the walk matches the harness table's tool marks
against them, a tool mark being a variable a harness sets for every command its tools run.
Like the mark, one can only stop a record. And it keeps the value of `MOXI_TEST_RUN_PID`
the process started with (`test_run_pid`): a test kit names its pytest run there, by pid,
and the agent test stops at that run and nowhere else (`moxi.terminal._walk`).

It also keeps the environment as a whole, as the process started with it (`start_env`),
and whether a frame of pytest's own was on a thread's stack at that moment
(`pytest_frame_at_start`): the core's write guard judges from them whether a test could
have chosen this process's environment (`moxi.paths`, The write guard). It keeps the
folder the process started in (`start_dir`), where the guard looks for the run's checkout.
`pytest_frame()` answers the second question at any moment.

Standard library only, and nothing imported beyond `os` and `sys`, since every import of
the core runs this.
"""

from __future__ import annotations

import os
import sys

#: Type checkers read the block below; at run time it imports nothing.
TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Mapping

#: The variable. Its value names the program that set it; only its presence is read.
STARTED_BY_ENV = "MOXI_STARTED_BY"

#: The mark's value in the environment this process started with; None when it had none.
#: Read once, by `note()`, before this process sets the mark itself.
started_by: str | None = None
#: The names of the environment this process started with (names only, never values).
start_names: frozenset[str] = frozenset()
#: The variable a test kit names its pytest run in, by the run's pid. The kit owns the
#: name; the core keeps this copy since it cannot import the kit.
TEST_RUN_PID_ENV = "MOXI_TEST_RUN_PID"  # noqa: MX2 -- the core cannot import moxi-dev
#: Its value in the environment this process started with; None when it had none.
test_run_pid: str | None = None
#: A copy of the environment this process started with; None until `note()` runs.
start_env: dict[str, str] | None = None
#: Whether a pytest entry or session frame (`pytest_frame`) was on a thread's stack when
#: `note()` ran.
pytest_frame_at_start: bool = False
#: The working directory when `note()` ran; None until it runs, or when it can't be read.
start_dir: str | None = None
#: The value this process gives the mark: its program's name.
program: str = "python"
_noted = False


def note() -> None:
    """Keep whether this process started with the mark, the names of the environment it
    started with, that environment, whether a pytest frame was on a stack, its working
    directory and the test kit's run pid, then set the mark if it wasn't there. Only the
    first call does anything, so reloading the package notes nothing new."""
    global started_by, start_names, test_run_pid, program, _noted, start_env
    global pytest_frame_at_start, start_dir
    if _noted:
        return
    _noted = True
    start_env = dict(os.environ)
    pytest_frame_at_start = pytest_frame()
    try:
        start_dir = os.getcwd()
    except OSError:
        start_dir = None
    started_by = os.environ.get(STARTED_BY_ENV)
    start_names = frozenset(os.environ)
    test_run_pid = os.environ.get(TEST_RUN_PID_ENV)
    program = _program()
    if started_by is None:
        os.environ[STARTED_BY_ENV] = program


#: pytest's own functions whose frame shows a run in progress: its entry function (`main`,
#: which since pytest 9.1 hands the run to `_main`, the one its command line calls too) and
#: the session wrapper, which an xdist worker runs too. Each is `(module, name)`; a name
#: the installed pytest lacks is passed over.
PYTEST_FRAMES = (("_pytest.config", "main"), ("_pytest.config", "_main"),
                 ("_pytest.main", "wrap_session"))


def pytest_frame() -> bool:
    """Whether a frame of pytest's entry function or session wrapper (`PYTEST_FRAMES`) is
    on any thread's stack now. Without pytest's package imported there can be none."""
    if "_pytest" not in sys.modules:
        return False
    codes = set()
    for module_name, name in PYTEST_FRAMES:
        function = getattr(sys.modules.get(module_name), name, None)
        code = getattr(function, "__code__", None)
        if code is not None:
            codes.add(code)
    if not codes:
        return False
    for frame in sys._current_frames().values():
        while frame is not None:
            if frame.f_code in codes:
                return True
            frame = frame.f_back
    return False


def current_test_run_pid() -> str | None:
    """`TEST_RUN_PID_ENV`'s value in this process's environment as it is now; None when
    unset. A test kit sets it after its process started, so `test_run_pid` may lack it."""
    return os.environ.get(TEST_RUN_PID_ENV)


def marked(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """A copy of `env` (None: this process's environment) carrying the mark: a value it
    already has is kept, else this program's name is set. On Windows, where names are the
    same whatever their case, any spelling of the name counts as the mark."""
    child = dict(os.environ if env is None else env)
    if sys.platform == "win32":
        if not any(name.upper() == STARTED_BY_ENV for name in child):
            child[STARTED_BY_ENV] = program
    else:
        child.setdefault(STARTED_BY_ENV, program)
    return child


def present(env: Mapping[str, str], names, *, fold: bool | None = None) -> tuple[str, ...]:
    """The `names` that `env` holds, whatever their value (an empty one counts), in the
    order given. On Windows (`fold` None: this platform) a name matches without case."""
    fold = sys.platform == "win32" if fold is None else fold
    held = {name.upper() for name in env} if fold else env
    return tuple(name for name in names if (name.upper() if fold else name) in held)


def _program() -> str:
    """This program's name, for the mark's value: `python -m <module>` for a module run
    with `-m`, else the script's base name, else the interpreter's. An `-X` or `-W`
    option before `-m`, its value given apart or joined to it, is read past."""
    orig = getattr(sys, "orig_argv", None) or []
    skip = False
    for at, part in enumerate(orig[1:], start=1):
        if skip or part in ("-X", "-W"):
            skip = not skip and part in ("-X", "-W")
            continue
        if part.startswith(("-X", "-W")):
            continue
        if not part.startswith("-") or part.startswith("--") or "c" in part:
            break
        if part.endswith("m"):
            return f"python -m {orig[at + 1]}" if at + 1 < len(orig) else "python"
        if part.startswith("-m"):
            return f"python -m {part[2:]}"
    argv = getattr(sys, "argv", None) or [""]
    first = argv[0] or ""
    if first not in ("", "-c", "-m"):
        return os.path.basename(first) or first
    return os.path.basename(sys.executable or "") or "python"
