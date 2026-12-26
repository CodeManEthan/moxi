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

**Programs named without a folder.** On Windows, in a process of Moxi's own (`own()`),
`note()` has every program named without a folder looked up on `PATH` alone, as on Linux
and macOS: it puts `PATH_ALONE_ENV` into the process with `os.putenv` (so `os.environ`
doesn't hold it, and a child given a copy of `os.environ` doesn't get it), takes such a
value that came from a Moxi process above out of `os.environ` first, and drops the empty
entries of `PATH`. A value the user or a harness set stays, and is passed on. A user's
program that imports the core is not one of Moxi's own and is left as it is.

**No WMI query.** On Windows, in a process of Moxi's own, `note()` also has `platform`
answer every question without a WMI query (`no_wmi`), whoever asks, a library included:
a query WMI is slow to answer can end the process some seconds later, in an access
violation on the thread Python left running it. `platform` then reads its answers from
`sys.getwindowsversion()`, the `ver` command and the `PROCESSOR_*` variables, as it does
where WMI isn't there. A user's program that imports the core is left as it is here too.

So a start whose program can run the user's code (an agent, a terminal, a service, ssh,
uv when it builds, git with a verb that can run a hook, a filter, a merge driver, a
credential helper or an ssh command) gives the child an environment built from
`os.environ` or the caller's, never `env=None`, which would hand it the variable:
`moxi.proc.run`, `moxi.proc.spawn` and `moxi.git.run` always do. Plain git reads and
Moxi's own programs may inherit it.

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
#: Whether this process is one of Moxi's own (`own()`), as `note()` found it.
own_program: bool = False
#: The Windows variable under which a program named without a folder is looked up on
#: `PATH` alone, and the value a process of Moxi's own gives it.
PATH_ALONE_ENV = "NoDefaultCurrentDirectoryInExePath"
PATH_ALONE_VALUE = "moxi"
_noted = False

#: The endings a script of Moxi's own may have: none, a launcher's, or a setuptools
#: script's (case aside).
_SCRIPT_ENDINGS = (".exe", "-script.pyw", "-script.py")


def note() -> None:
    """Keep whether this process started with the mark, the names of the environment it
    started with, that environment, whether a pytest frame was on a stack, its working
    directory and the test kit's run pid, then set the mark if it wasn't there. On
    Windows, in a process of Moxi's own, a `PATH_ALONE_ENV` of `PATH_ALONE_VALUE` leaves
    `os.environ` before the environment is kept, and `path_alone()` and `no_wmi()` run
    after. Only the first call does anything, so reloading the package notes nothing
    new."""
    global started_by, start_names, test_run_pid, program, _noted, start_env
    global pytest_frame_at_start, start_dir, own_program
    if _noted:
        return
    _noted = True
    program = _program()
    own_program = own()
    windows_own = own_program and sys.platform == "win32"
    if windows_own and os.environ.get(PATH_ALONE_ENV) == PATH_ALONE_VALUE:
        del os.environ[PATH_ALONE_ENV]
    start_env = dict(os.environ)
    pytest_frame_at_start = pytest_frame()
    try:
        start_dir = os.getcwd()
    except OSError:
        start_dir = None
    started_by = os.environ.get(STARTED_BY_ENV)
    start_names = frozenset(os.environ)
    test_run_pid = os.environ.get(TEST_RUN_PID_ENV)
    if started_by is None:
        os.environ[STARTED_BY_ENV] = program
    if windows_own:
        path_alone()
        no_wmi()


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


def path_alone() -> None:
    """Has this process look up a program named without a folder on `PATH` alone: with no
    `PATH_ALONE_ENV` in `os.environ`, it goes into the process alone (`os.putenv`), so a
    child given a copy of `os.environ` never holds it, while one the person set stays and
    is passed on; and `PATH` loses its empty entries. A `.` written into `PATH` stays, and
    so does a process with no `PATH`. `note()` calls it on Windows, in a process of Moxi's
    own."""
    if PATH_ALONE_ENV not in os.environ:
        os.putenv(PATH_ALONE_ENV, PATH_ALONE_VALUE)
    path = os.environ.get("PATH")
    if path is not None and "" in path.split(os.pathsep):
        os.environ["PATH"] = os.pathsep.join(entry for entry in path.split(os.pathsep)
                                             if entry)


def no_wmi() -> None:
    """Has `platform` answer without a WMI query in this process, from now on: `_wmi`
    becomes None in `sys.modules`, so a `platform` loaded later finds none and takes the
    fallback Python has for that case (a `_wmi` loaded already is replaced there too), and
    a `platform` loaded already has its `_wmi_query` replaced by one that raises `OSError`,
    which `platform` reads as no answer. Nothing is imported. `note()` calls it on
    Windows, in a process of Moxi's own."""
    sys.modules["_wmi"] = None
    loaded = sys.modules.get("platform")
    if loaded is not None:
        loaded._wmi_query = _refused_wmi_query


def _refused_wmi_query(*_keys: str):
    """`platform._wmi_query` in a process `no_wmi()` ran in: no answer, ever."""
    raise OSError("WMI queries are refused in a process of Moxi's own")


def own() -> bool:
    """Whether this process is one of Moxi's own: a script named `moxi` or `moxi-...`
    (`own_script`), a module of Moxi's own run with `-m` (`own_module`), or a `-c` under
    `-P` or `-I` whose text imports one. A user's script or `-c`, pytest, and a pool's
    worker are none of these, even when they import the core."""
    name = _program()
    if name.startswith("python -m "):
        return own_module(name[len("python -m "):])
    argv = getattr(sys, "argv", None) or [""]
    first = argv[0] or ""
    if first == "-c":
        code = _code_text()
        return bool(sys.flags.safe_path) and code is not None and _imports_own(code)
    if first in ("", "-m"):
        return False
    return own_script(os.path.basename(first))


def own_script(name: str) -> bool:
    """Whether a script's base name is one of Moxi's own: `moxi` or `moxi-...`, with no
    ending, `.exe`, or `-script.py`/`-script.pyw`, case aside. `moxi-backup.py` is not."""
    base = name.lower()
    for ending in _SCRIPT_ENDINGS:
        if base.endswith(ending):
            base = base[:-len(ending)]
            break
    return base == "moxi" or (base.startswith("moxi-") and "." not in base)


def own_module(name: str) -> bool:
    """Whether a module run with `-m` is one of Moxi's own: `moxi`, a module under it, or
    one whose name starts with `moxi_`, the prefix of every package Moxi ships."""
    return name == "moxi" or name.startswith(("moxi.", "moxi_"))


def _imports_own(code: str) -> bool:
    """Whether a statement of `code`, one to a line or apart by `;`, imports a module of
    Moxi's own (`own_module`)."""
    for statement in code.replace(";", "\n").splitlines():
        words = statement.split()
        if len(words) >= 2 and words[0] in ("from", "import") and own_module(
                words[1].rstrip(",")):
            return True
    return False


def _code_text() -> str | None:
    """The text given to `-c` on this process's command line, or None. Options before it
    are read past, an `-X` or `-W` value given apart from its option too."""
    orig = getattr(sys, "orig_argv", None) or []
    skip = False
    for at, part in enumerate(orig[1:], start=1):
        if skip:
            skip = False
            continue
        if part in ("-X", "-W"):
            skip = True
            continue
        if not part.startswith("-") or part.startswith("--"):
            return None
        if part.startswith(("-X", "-W")):
            continue
        if part.endswith("c"):
            return orig[at + 1] if at + 1 < len(orig) else None
        if "c" in part:
            return part[part.index("c") + 1:]
    return None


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
