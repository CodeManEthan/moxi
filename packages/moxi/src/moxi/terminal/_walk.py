"""The walk: whether Moxi or an agent started the terminal a `moxi` run is typed in.

`walk(view, run)` first reads the run's own start environment, as noted when `moxi` was
imported: the start mark there is E4 and a harness's tool mark there is E2, E4 first when
both are there, and either stops the walk before any process is read. Then it goes up the
run's process tree and returns the first thing it finds:

- `Evidence`: a process shows Moxi, so the run must not record. `kind` is one of
  - `"E1"`, a Moxi program: its command line runs the `moxi` script or a
    `moxi-<module>-<part>` script, or an interpreter run with `-m moxi`, `-m moxi.<name>`
    or `-m moxi_<module>[...]` (on Windows a script is its `.exe` launcher, and the
    Python launchers `py` and `pyw` count as interpreters);
  - `"E2"`, an agent: its program, the base name of its first argument (which a harness
    may set as its process title), is one of a harness's programs in the harness table
    (`moxi.harnesses`: `claude`, `codex`, `opencode`, `grok`, `muse`, `agy`, `pi` and any
    a person's row adds), alone or followed by `-` and more, since a harness names its own
    helpers after itself (Codex's Linux tool sandbox runs under `codex-linux-sandbox`); on
    Windows the name is matched after dropping a trailing `.exe` and without case. Two
    more signs name a harness whose sandbox's first process carries no such name: that
    first process (no visible parent) is a program run from a file descriptor, its first
    argument `/proc/self/fd/<n>` (as Claude Code's Linux sandbox runs it), or the run's
    own start environment holds one of the table's tool marks (`CLAUDECODE`). E2 can only
    stop a record, so it errs wide: a person's own `codex-x` stops it too, and so does
    that person's terminal that inherited `CLAUDECODE`;
  - `"E3"`, a Moxi unit: on Linux its cgroup is a `moxi-<module>-<name>.service`, on
    macOS it is the running process of a `moxi.<module>.<name>` launchd job;
  - `"E4"`, the start mark: `MOXI_STARTED_BY` is in the environment it started with
    (the run's own, as noted when `moxi` was imported). A variable counts whatever its
    value, an empty one included, and on Windows its name matches without case.
- `Undecided`: the walk can't decide, so the run must not record either. `kind` is
  `"N1"` (a process it has to judge can't be read: `reason` `"ended"` when a process
  ended during the walk, `"unread"` when a read failed, `"deep"` past `LIMIT`
  processes, `"loop"` round a loop, `"cut"` when the processes above the run no longer
  lead to what started it) or `"N2"` (`reason` `"tmux"`: a tmux server nothing
  places, while slots' server can run outside a unit here, so it can't be told from the
  person's own).
- None: nothing of Moxi's or an agent's up to and including the first process with no
  visible parent (a pid namespace's first process, say), so the run may record.

The run's own entry chain is judged by E3 and E4 only (the run's own E4 is the read
above), since it runs the `moxi` script by definition: on Linux and macOS that is the run's process alone (a `#!` script runs in
the interpreter's own process). On Windows it also takes, from the run up and each the
direct parent of the one below it, at most one venv redirector (a parent whose image is
the run's `sys.executable`, when the run's own image is another file) and then at most
one script launcher (a parent whose image is the run's `sys.argv[0]`, or that with `.exe`
put back when it doesn't end in `.exe`, since the uv and pip launchers strip it), and then
at most one Python launcher for `py -m moxi` (a parent whose image's base name is `py.exe`
and whose command line, after py's version options, is the run's own `sys.orig_argv`
from `-m` on). Every process above the chain is judged by E1 to E4. The walk never
starts above any other Moxi process, so a `moxi.exe` that isn't the run's own launcher
shows E1.

A shielded process (another account's, or one the system keeps from its own account) is
judged by its command line alone, where the system shows one, and passed when it shows
nothing. A parent that started after its child is no parent: on Linux and macOS, where a
living process always has a living parent, that is a parent that ended during the walk,
an N1 `Undecided`; on Windows, which never reparents, it ends the walk, as does a parent
pid with no process. A parent the system hides (Linux `hidepid`) ends the walk too. A process
whose parent ends the walk in any of these ways is judged first, a shielded one by its
command line, so a pid namespace's first process is judged before the walk ends there.

A run whose starter has ended is cut off: the system gives it a new parent (Linux and
macOS) or leaves it none (Windows), so a climb that finds nothing says nothing about who
started it. Three signs show it, each asked only once the climb has found nothing:

- on Linux and macOS a process starts in its parent's session, so the first process of
  the run's session is the run or above it, unless a process between them ended;
- a first process of a session whose parent is the system's own service manager (the
  first process, when it is `systemd`, `init` or `launchd`, or a `systemd --user`) lost
  its parent too. A terminal program, an SSH login and a tmux server each stand between
  the manager and the shells they open. Passed all the same: a shielded one (a console's
  `login`), and one that manager started itself, which systemd says in the process's
  environment (`SYSTEMD_EXEC_PID` holds its own pid). Where the first process of the
  session is the top of the climb and it is launchd, that process says nothing about the
  run: the one right below it decides. A pid `launchctl list` names was started by
  launchd and is passed; one it does not name was adopted, and the run is cut off. A
  list that can't be read ends the walk unread, the same as a failed `launchctl list`
  while a process is read. Any other top, a container's first process included, is
  passed;
- on Windows, no living process is above the run's entry chain. Only the first one above
  it is asked for: further up a parent that ended is common (Explorer's own has).

A session's first process outside the run's pid namespace, or hidden from this account,
shows nothing. A run cut off further up, below a tmux server an agent started, say, is
not told apart from the person's own.

`agent(view, run)` is the agent test: the name of the harness whose session the run was
started in (`claude`, `codex`, `antigravity` for an `agy` process, a person's own row's
name), or None. It looks for E2 alone, by the same signs, and climbs past what would stop
`walk` (a Moxi program, a unit, the start mark, a tmux server), since a session a Moxi
launcher started carries the start mark. A program or a tool mark names the first row of
the table that gives it, and a namespace top run from a file descriptor names `claude`,
whose Linux sandbox runs so. Where the walk can't go on (a process it can't read, past
`LIMIT`, a loop) it names no harness. It is a fence, not a lock: a process that clears its
environment and runs outside the harness's process tree is not caught.

`under_typed_install(view, run)` is asked by a step an install starts: whether the process
that started the run is a `moxi install` with nothing of Moxi's or an agent's above it. It
takes that process (on Windows past the run's own venv redirector), and holds it for an
install when all of these are so:

- the file it runs is a Python, by that file's own name as the system gives it, or is the
  file the run itself runs. An environment's Pythons may be one file or several, and an
  install may replace them while it runs. What the process calls itself doesn't count, so a
  shell that gives itself an install's command line is none;
- it runs Moxi's own command: `-m moxi`, or a script whose text imports that command, as
  every `moxi` script an installer writes does. The script's name doesn't count: it may be
  a link or a copy under another one (pipx's `--suffix` makes such), and a file that is
  only called `moxi` is none;
- the command's first word is `install`.

Then it walks from that process as `walk` does from a run: its unit, its entry chain, and
E1 to E4 and N2 for every process above. On Windows the venv redirector in that chain may
be another file than the run's (`python3.exe`), so it is known as the Python right above
the install that was given the same words. The install's start mark and tool marks are
read from the environment the system shows for it. On Linux and macOS that is the one it
started with. On Windows it is the one it has now, in which every program that imports the
core has set the start mark itself, so there its own start mark is left out: its launchers,
which set none, and each process above are still read for it. A process that ended or can't
be read makes the answer no.

`walk`, `agent` and `under_typed_install` read the harness table once per call
(`moxi.harnesses.known`): the shipped rows joined with the `harnesses` setting's, or the
shipped rows alone when the settings can't be read, never none.

The agent test answers as above for every process but one kind: a process inside a pytest
run that a test kit has named, by its pid, in `MOXI_TEST_RUN_PID` (`TEST_RUN_PID_ENV`), so
a test run inside an agent's session answers as one in CI. It stops there two ways, and
only these:

- the run's own process, when its command line is a pytest run and its environment, as it
  is when it asks, names its own pid: it names no harness, before its tool marks (the kit
  sets the value after the process started, so only its current environment holds it);
- the climb, when the run's start environment named a pid and the walk meets that process
  before any harness, and that process is a pytest run: it names no harness there. A
  harness met first is named.

A pytest run is a process whose program, read as the walk reads any program (the script
an interpreter runs, else the base name of its first argument), is `pytest` or
`py.test`, or an interpreter run with `-m pytest`. An interpreter is a program whose base
name is a Python's (`python3.12`, `pypy3`), the Python launcher on Windows, or a macOS
framework build's `Python.app/Contents/MacOS/Python`, which that build's `bin/python3.x`
starts with this path as its first argument. Of an ancestor the stop reads only its
pid and command line, which every system shows alike. A value that isn't a pid, a pid the
walk never meets, or a process at that pid that is no pytest run changes nothing, and a
process named `pytest` that no value names passes nothing.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass

from . import _view
from ._view import Gone, Proc, Unread

#: The most processes a walk reads, the run's own included; one more is N1.
LIMIT = 64

E1, E2, E3, E4 = "E1", "E2", "E3", "E4"
N1, N2 = "N1", "N2"
ENDED, UNREAD, DEEP, LOOP, CUT, TMUX = "ended", "unread", "deep", "loop", "cut", "tmux"

#: The first process's names where it is the system's service manager, which adopts a
#: process whose parent ended. A container's first process is any program, and one that
#: opens terminals itself is no such manager.
_MANAGERS = ("systemd", "init", "launchd")
#: The variable systemd gives each process it starts, holding that process's own pid.
_SYSTEMD_PID_ENV = "SYSTEMD_EXEC_PID"

_SCRIPT = re.compile(r"moxi|moxi-([a-z0-9]+)-[a-z0-9]+(-[a-z0-9]+)*")
_MODULE = re.compile(r"moxi(\.\w+)*|moxi_([a-z0-9]+)(\.\w+)*")
#: Moxi's own command: the modules `-m` runs it by, and the line by which a script
#: imports it.
_ENTRY_MODULES = ("moxi", "moxi.__main__")
_ENTRY_IMPORT = re.compile(r"^[ \t]*(from moxi\.cli import main|import moxi\.cli)\b", re.MULTILINE)
_INTERPRETER = re.compile(r"python[0-9.]*[tw]?|pypy[0-9.]*")
#: The name of a Python's program file, a debug build's (`python3.12d`, or an ending in `_d`
#: on Windows) and one for one processor (`python3.12-intel64`) among them.
_PYTHON_FILE = re.compile(r"(python|pypy)[0-9a-z._-]*")
#: The interpreter a macOS framework build's `bin/python3.x` starts, giving it this path
#: as its first argument in place of its own.
FRAMEWORK_PYTHON = re.compile(r"(.*/)?Python\.app/Contents/MacOS/Python")
#: The Python launcher's programs on Windows, and its version options: `-3`, `-3.12`,
#: `-V:<tag>`.
_PY_LAUNCHERS = ("py", "pyw")
_PY_VERSION = re.compile(r"-[0-9]+(\.[0-9]+)?|-V:\S+")
#: The programs a pytest run's command line runs: its scripts, or the module `-m` names.
PYTEST_PROGRAMS = ("pytest", "py.test")
PYTEST_MODULE = "pytest"
#: A program run from a file descriptor, as a harness's sandbox may run its own binary.
FD_PROGRAM = re.compile(r"/proc/self/fd/[0-9]+")
#: Interpreter options that take the next argument (or the rest of their own) as a value.
_VALUED = "WX"
_LONG_VALUED = ("--check-hash-based-pycs",)


@dataclass(frozen=True)
class Run:
    """The run the walk starts from: its pid, `sys.executable`, `sys.argv[0]`, the
    mark's value in the environment it started with (None: it had none),
    `sys.orig_argv`, the interpreter's own command line, the harness table's tool marks
    the environment it started with holds, and `MOXI_TEST_RUN_PID`'s value in the environment
    it started with (`test_run_pid`) and in its environment as it asks
    (`test_run_pid_now`), each None when unset."""

    pid: int
    executable: str
    argv0: str
    started_by: str | None
    orig_argv: tuple[str, ...] = ()
    tool_marks: tuple[str, ...] = ()
    test_run_pid: str | None = None
    test_run_pid_now: str | None = None

    @classmethod
    def here(cls, facts: Mapping | None = None) -> "Run":
        """This process, its tool marks those of `facts` (the harness table's rows by
        name; `moxi.harnesses.known()` without them) that its start environment holds,
        matched without case on Windows."""
        from moxi import _mark

        if facts is None:
            facts = _known()
        marks = dict.fromkeys(mark for row in facts.values() for mark in row.tool_marks)
        argv = getattr(sys, "argv", None) or [""]
        return cls(os.getpid(), sys.executable or "", argv[0] or "", _mark.started_by,
                   tuple(getattr(sys, "orig_argv", None) or ()),
                   _mark.present(_mark.start_names, marks),
                   _mark.test_run_pid, _mark.current_test_run_pid())


@dataclass(frozen=True)
class Evidence:
    """A process showed Moxi. `kind` is `E1` to `E4`; `pid` and `program` (the base name
    of its first argument, else the system's name for it) name the process; `detail` is
    what was found: for E1 the script or `-m` module it runs; for E2 the harness its name
    shows, else the `/proc/self/fd/<n>` its top runs, else the tool mark the run's own
    environment holds; for E3 the unit; for E4 the mark's value. `module` is the Moxi module named, where one is
    (E1 by a module's script or package, E3 by its unit), else None."""

    kind: str
    pid: int
    program: str
    detail: str
    module: str | None = None


@dataclass(frozen=True)
class Undecided:
    """The walk couldn't decide. `kind` is `N1` or `N2`; `reason` is `ended`, `unread`,
    `deep`, `loop` or `cut` for N1 and `tmux` for N2; `pid` and `program` name the process
    it stopped at, the run's own for `cut` (`program` may be empty when nothing of it
    could be read); `error` says what failed, for `unread`."""

    kind: str
    reason: str
    pid: int
    program: str = ""
    error: str = ""


Found = Evidence | Undecided | None


@dataclass(frozen=True)
class Blocked:
    """A harness's ancestry or start environment is hidden at this process."""

    pid: int
    program: str


def walk(view=None, run: Run | None = None) -> Found:
    """Walk up from `run` (default: this process) through `view` (default: this
    system's reader) and return what was found (module doc)."""
    view = _view.default_view() if view is None else view
    facts = _known()
    run = Run.here(facts) if run is None else run
    windows = bool(getattr(view, "windows", False))
    return _Walk(view, run, is_windows=windows, facts=facts).go()


def walk_moxi(view=None, run: Run | None = None) -> Found | Blocked:
    """Find a Moxi program, unit or start mark by climbing past harnesses.

    A harness or tool mark alone is not evidence of Moxi. A shielded harness or a
    harness at the edge of a pid namespace leaves a blocked view unless the climb
    finds evidence or cannot decide for another reason.
    """
    view = _view.default_view() if view is None else view
    facts = _known()
    run = Run.here(facts) if run is None else run
    windows = bool(getattr(view, "windows", False))
    return _Walk(view, run, is_windows=windows, facts=facts).go(past_harness=True)


#: The harness a namespace top run from a file descriptor is: Claude Code's Linux sandbox
#: runs its own binary so.
FD_HARNESS = "claude"


def agent(view=None, run: Run | None = None) -> str | None:
    """The harness whose session `run` (default: this process) was started in, or None
    (module doc). Inside the pytest run a test kit names in `MOXI_TEST_RUN_PID`, and only
    there, it names none; a pytest run's name alone stops nothing."""
    view = _view.default_view() if view is None else view
    facts = _known()
    run = Run.here(facts) if run is None else run
    windows = bool(getattr(view, "windows", False))
    return _Walk(view, run, is_windows=windows, facts=facts).harness_above()


def first_module(view=None, run: Run | None = None) -> str | None:
    """The Moxi module whose program (E1) or unit (E3) the walk meets first above `run`
    (default: this process), the run's own unit included, or None when it meets anything
    else first (an agent, a process it can't place) or nothing. It reads no start mark
    and no tool mark, the run's own or a process's: a program Moxi started carries the
    start mark whoever started it, so only the program or unit above it can say which
    module that was. `agent` is a separate question."""
    view = _view.default_view() if view is None else view
    facts = _known()
    run = Run.here(facts) if run is None else run
    windows = bool(getattr(view, "windows", False))
    found = _Walk(view, run, is_windows=windows, facts=facts, marks=False).go()
    if isinstance(found, Evidence) and found.kind in (E1, E3):
        return found.module
    return None


def under_typed_install(view=None, run: Run | None = None) -> bool:
    """Whether the process that started `run` (default: this process) is a `moxi install`
    and the walk from that process finds nothing (module doc)."""
    view = _view.default_view() if view is None else view
    facts = _known()
    run = Run.here(facts) if run is None else run
    windows = bool(getattr(view, "windows", False))
    install = _Walk(view, run, is_windows=windows, facts=facts).install_above()
    return install is not None and _Walk(view, install, is_windows=windows,
                                         facts=facts).go() is None


def _known() -> Mapping:
    from moxi import harnesses

    return harnesses.known()


def owners(facts: Mapping, key: str) -> dict[str, str]:
    """Each program (`key` "programs") or tool mark (`key` "tool_marks") of the harness
    table's rows `facts`, with the name of the first row in table order that gives it."""
    found: dict[str, str] = {}
    for row in facts.values():
        for value in getattr(row, key):
            found.setdefault(value, row.name)
    return found


def pytest_run_named(value: str | None, view=None) -> int | None:
    """The pid `value` names (a `MOXI_TEST_RUN_PID` value) when a process at that pid
    runs and its command line is a pytest run, read as the agent test reads it; else
    None: no value, no digits, no such process, or one that is no pytest run."""
    pid = _pid(value)
    if pid is None:
        return None
    view = _view.default_view() if view is None else view
    try:
        found = view.read(pid)
    except (Gone, Unread):
        return None
    windows = bool(getattr(view, "windows", False))
    return pid if _Walk(view, Run.here(), is_windows=windows).pytest_run(found.argv) \
        else None


class _Walk:
    def __init__(self, view, run: Run, *, is_windows: bool, facts: Mapping | None = None,
                 marks: bool = True):
        self.view, self.run, self.windows = view, run, is_windows
        #: Whether the start mark and the tool marks count (`first_module` reads neither).
        self.marks = marks
        self.seen: set[int] = set()
        #: The processes the climb read, the run's own first.
        self.climbed: list[Proc] = []
        #: Whether the climb ended at a parent the system hides from this account.
        self.hidden = False
        facts = {} if facts is None else facts
        self.programs = owners(facts, "programs")
        self.shipped_marks = owners(
            {name: row for name, row in facts.items() if row.built_in}, "tool_marks")
        self.personal_marks = owners(
            {name: row for name, row in facts.items() if not row.built_in}, "tool_marks")

    def harness_above(self) -> str | None:
        """The agent test: E2's signs alone, from the run's own start environment up,
        stopping only at the pytest run `MOXI_TEST_RUN_PID` names (module doc)."""
        own = self.run.orig_argv or (self.run.executable, self.run.argv0)
        if _pid(self.run.test_run_pid_now) == self.run.pid and self.pytest_run(own):
            return None
        if (harness := self.marked(self.shipped_marks)) is not None:
            return harness
        try:
            above = self.view.read(self.run.pid)
        except (Gone, Unread):
            return self.marked(self.personal_marks)
        named = _pid(self.run.test_run_pid)
        self.seen.add(above.pid)
        above = self.up(above)
        while isinstance(above, Proc):
            if above.argv and (harness := self.harness(above.argv)) is not None:
                return harness
            if named is not None and above.pid == named and self.pytest_run(above.argv):
                return None
            top, above = above, self.up(above)
            if above is None and self.fd_top(top) is not None:
                return FD_HARNESS
        return self.marked(self.personal_marks)

    def marked(self, marks: Mapping[str, str]) -> str | None:
        """The first tool mark this run holds that `marks` gives to a harness."""
        return next((marks[mark] for mark in self.run.tool_marks if mark in marks), None)

    def go(self, *, past_harness: bool = False) -> Found | Blocked:
        if (found := self.own_env(past_harness=past_harness)) is not None:
            return found
        try:
            own = self.view.read(self.run.pid)
        except (Gone, Unread) as exc:
            return Undecided(N1, UNREAD, self.run.pid, getattr(exc, "name", ""),
                             str(exc))
        self.seen.add(own.pid)
        self.climbed.append(own)
        if (found := self.unit(own)) is not None:
            return found
        above = self.up(own)
        if self.windows:
            for match in (self.redirector, self.launcher, self.python_launcher):
                if isinstance(above, Proc) and match(above, own):
                    if (found := self.chain_judge(above)) is not None:
                        return found
                    above = self.up(above)
            if above is None:
                return self.cut(own)
        blocked = None
        top = own
        while isinstance(above, Proc):
            if (found := self.judge(above, past_harness=past_harness)) is not None:
                return found
            if past_harness and above.shielded and self.harness(above.argv or (above.name,)):
                blocked = Blocked(above.pid, self.program(above))
            top, above = above, self.up(above)
            if above is None and (found := self.fd_top(top)) is not None:
                if not past_harness:
                    return found
                blocked = Blocked(top.pid, self.program(top))
        if above is None:
            try:
                cut = self.cut_off(own)
            except Unread as exc:
                found = next((proc for proc in self.climbed if proc.pid == exc.pid), None)
                program = exc.name or (self.program(found) if found is not None else "")
                return Undecided(N1, UNREAD, exc.pid, program, exc.error)
            if cut:
                return self.cut(own)
            if (past_harness and not self.windows and top.pid == 1 and top.parent <= 0
                    and (self.harness(top.argv or (top.name,))
                         or (self.run.tool_marks and not self.manager(top)))):
                return Blocked(top.pid, self.program(top))
            return blocked
        return above

    def install_above(self) -> Run | None:
        """The run of `moxi install` that started this one, as `under_typed_install` walks
        from it; None when the process above is anything else or can't be read."""
        from moxi import _mark

        try:
            own = self.view.read(self.run.pid)
        except (Gone, Unread):
            return None
        self.seen.add(own.pid)
        above = self.up(own)
        if self.windows and isinstance(above, Proc) and self.redirector(above, own):
            above = self.up(above)
        if not isinstance(above, Proc) or not above.argv or above.env is None:
            return None
        kind, target, rest = self.program_run(above.argv)
        if (rest[:1] != ("install",) or not self.python_file(above, own)
                or not self.entry(kind, target)):
            return None
        marks = [*self.shipped_marks, *self.personal_marks]
        return Run(above.pid, self.executable(above), target if kind == "script" else "",
                   None if self.windows else self.mark(above), above.argv,
                   _mark.present(above.env, marks, fold=self.windows))

    def python_file(self, proc: Proc, own: Proc) -> bool:
        """Whether the file `proc` runs is a Python, by its name, or the file `own` runs."""
        image = self.view.image(proc.pid)
        if image is None:
            return False
        if (_PYTHON_FILE.fullmatch(self.base(image))
                or FRAMEWORK_PYTHON.fullmatch(image)):
            return True
        mine = self.view.image(own.pid)
        return mine is not None and self.norm(mine) == self.norm(image)

    def entry(self, kind: str | None, target: str) -> bool:
        """Whether what an interpreter runs, as `runs` says it, is Moxi's own command."""
        if kind != "script":
            return kind == "module" and target in _ENTRY_MODULES
        return _ENTRY_IMPORT.search(self.view.script_text(target)) is not None

    def executable(self, proc: Proc) -> str:
        """`sys.executable` of the install `proc`, by which `go` knows its redirector."""
        if self.windows:
            above = self.up(proc)
            if (isinstance(above, Proc) and above.argv and above.image
                    and above.argv[1:] == proc.argv[1:]
                    and _PYTHON_FILE.fullmatch(self.base(above.image))):
                return above.image
        return self.run.executable

    def cut(self, own: Proc) -> Undecided:
        return Undecided(N1, CUT, own.pid, self.program(own))

    def cut_off(self, own: Proc) -> bool:
        """Whether a climb that found nothing began below a process that ended, by the
        first process of the run's session (module doc); never on Windows, which has no
        such sessions."""
        first = self.view.session(own.pid)
        if first is None:
            return False
        position = next((i for i, proc in enumerate(self.climbed) if proc.pid == first),
                        None)
        if position is None:
            return not (self.hidden and self.gone(first))
        if position + 1 >= len(self.climbed):
            return self.adopted_under_launchd(position)
        if self.climbed[position].shielded:
            return False
        top, parent = self.climbed[position], self.climbed[position + 1]
        return self.manager(parent) and (
            (top.env or {}).get(_SYSTEMD_PID_ENV) != str(top.pid))

    def adopted_under_launchd(self, position: int) -> bool:
        """The session's first process is the top of the climb. When that is launchd, the
        process under it was adopted unless launchd started it. Any other top is not a
        cut, and neither is a view that can't say whether launchd started it."""
        top = self.climbed[position]
        if position == 0 or not self.launchd(top):
            return False
        ask = getattr(self.view, "started_by_launchd", None)
        if ask is None:
            return False
        return not ask(self.climbed[position - 1].pid)

    def launchd(self, proc: Proc) -> bool:
        """Whether `proc` is launchd, the first process of its own session."""
        if proc.pid != 1:
            return False
        name = self.base(proc.argv[0]) if proc.argv else proc.name
        return name == "launchd"

    def gone(self, pid: int) -> bool:
        try:
            self.view.read(pid)
        except Gone:
            return True
        except Unread:
            pass
        return False

    def manager(self, proc: Proc) -> bool:
        """Whether a process is the system's service manager, or a user's own."""
        name = self.base(proc.argv[0]) if proc.argv else proc.name
        if proc.pid == 1:
            return name in _MANAGERS
        return name == "systemd" and "--user" in (proc.argv or ())

    def own_env(self, *, past_harness: bool = False) -> Evidence | None:
        """E4's mark, then E2's tool marks, in the run's own start environment as noted at
        import; read before any process is."""
        if not self.marks:
            return None
        program = self.own_program()
        if self.run.started_by is not None:
            return Evidence(E4, self.run.pid, program, self.run.started_by)
        if self.run.tool_marks and not past_harness:
            return Evidence(E2, self.run.pid, program, self.run.tool_marks[0])
        return None

    def own_program(self) -> str:
        argv = self.run.orig_argv or (self.run.executable, self.run.argv0)
        name = self.base(argv[0]) if argv else ""
        return self.program(Proc(self.run.pid, 0, 0.0, tuple(argv), None, name=name))

    def fd_top(self, top: Proc) -> Evidence | None:
        """E2 for a process with no visible parent that runs a program from a file
        descriptor: a harness's sandbox may run its own binary so, under no name."""
        if top.argv and FD_PROGRAM.fullmatch(top.argv[0]):
            return Evidence(E2, top.pid, self.program(top), top.argv[0])
        return None

    # -- the entry chain -----------------------------------------------------------------

    def redirector(self, parent: Proc, own: Proc) -> bool:
        exe = self.norm(self.run.executable)
        return (own.image is not None and self.norm(own.image) != exe
                and parent.image is not None and self.norm(parent.image) == exe)

    def launcher(self, parent: Proc, own: Proc) -> bool:
        # The uv and pip launchers strip a trailing `.exe` from `sys.argv[0]` (case
        # sensitively) before `cli.main` runs, so the launcher's image is `argv0` itself or
        # `argv0` with `.exe` put back. Both name the one file the launcher ran from.
        argv0 = self.run.argv0
        if not argv0 or parent.image is None:
            return False
        names = [argv0]
        if not argv0.lower().endswith(".exe"):
            names.append(argv0 + ".exe")
        image = self.norm(parent.image)
        return any(image == self.norm(name) for name in names)

    def python_launcher(self, parent: Proc, own: Proc) -> bool:
        # `py -m moxi ...` starts the interpreter as a child and waits. Its `py.exe` is the
        # run's own when, after py's version options, it runs exactly what the interpreter
        # was given from `-m` on: the run's own module and arguments.
        if parent.image is None or ntpath.basename(parent.image).lower() != "py.exe":
            return False
        orig = list(self.run.orig_argv[1:])
        if not parent.argv or "-m" not in orig:
            return False
        rest = list(parent.argv[1:])
        while rest and _PY_VERSION.fullmatch(rest[0]):
            rest.pop(0)
        return rest == orig[orig.index("-m"):]

    def norm(self, path: str) -> str:
        if self.windows:
            return ntpath.normcase(ntpath.abspath(path))
        return os.path.normcase(os.path.abspath(path))

    def chain_judge(self, proc: Proc) -> Evidence | None:
        """E3 and E4 for a process of the run's entry chain above the run's own process,
        whose own E4 is read before the walk climbs."""
        if (found := self.unit(proc)) is not None:
            return found
        if (mark := self.mark(proc)) is not None:
            return Evidence(E4, proc.pid, self.program(proc), mark)
        return None

    # -- above it ------------------------------------------------------------------------

    def up(self, child: Proc) -> Proc | Undecided | None:
        """`child`'s parent, or what ends the walk there: None (no visible parent) or an
        `Undecided`."""
        pid = child.parent
        if pid <= 0:
            return None
        if pid in self.seen:
            return Undecided(N1, LOOP, pid)
        if len(self.seen) >= LIMIT:
            return Undecided(N1, DEEP, pid)
        try:
            parent = self.view.read(pid)
        except Gone:
            if self.windows:
                return None
            now = self.view.parent(child.pid)
            if now == pid:
                self.hidden = True
                return None  # hidden from this account: the walk ends there
            return Undecided(N1, ENDED, pid)
        except Unread as exc:
            return Undecided(N1, UNREAD, pid, exc.name, exc.error)
        if parent.started > child.started:
            return None if self.windows else Undecided(N1, ENDED, pid, self.program(parent))
        self.seen.add(pid)
        self.climbed.append(parent)
        return parent

    def judge(self, proc: Proc, *, past_harness: bool = False) -> Found:
        """E1 to E4, then N2, above the entry chain. The Moxi-only walk skips E2."""
        program = self.program(proc)
        if proc.argv:
            detail, module = self.moxi_program(proc.argv)
            if detail is not None:
                return Evidence(E1, proc.pid, program, detail, module)
            if not past_harness and (harness := self.harness(proc.argv)) is not None:
                return Evidence(E2, proc.pid, program, harness)
        if proc.shielded:
            return None
        if (found := self.chain_judge(proc)) is not None:
            return found
        if proc.argv and self.tmux(proc.argv) and self.view.slots_loose():
            return Undecided(N2, TMUX, proc.pid, program)
        return None

    def unit(self, proc: Proc) -> Evidence | None:
        if proc.shielded or not proc.unit:
            return None
        found = (_view.SYSTEMD_UNIT.fullmatch(proc.unit)
                 or _view.LAUNCHD_UNIT.fullmatch(proc.unit))
        if found is None:
            return None
        return Evidence(E3, proc.pid, self.program(proc), proc.unit, found.group(1))

    def mark(self, proc: Proc) -> str | None:
        from moxi import _mark

        env: Mapping[str, str] | None = proc.env
        if not env or not self.marks:
            return None
        if self.windows:
            return next((v for k, v in env.items() if k.upper() == _mark.STARTED_BY_ENV), None)
        return env.get(_mark.STARTED_BY_ENV)

    # -- command lines -------------------------------------------------------------------

    def base(self, part: str) -> str:
        name = (ntpath if self.windows else posixpath).basename(part)
        if self.windows:
            name = name.casefold()
            for suffix in ("-script.pyw", "-script.py", ".exe"):
                if name.endswith(suffix):
                    name = name[:-len(suffix)]
                    break
        return name

    def names(self, argv) -> tuple[str, ...]:
        """The program's names: the base name of its first argument, and, when that
        argument holds spaces (a process title such as `tmux: server (...)`), the base
        name of its first word too."""
        first = argv[0] if argv else ""
        names = [self.base(first)]
        words = first.split()
        if len(words) > 1:
            names.append(self.base(words[0].rstrip(":")))
        return tuple(names)

    def program(self, proc: Proc) -> str:
        """The process's program, for the lines: the script an interpreter runs, else a
        title's first word, else the base name of its first argument, else the system's
        name for it."""
        first = proc.argv[0] if proc.argv else ""
        words = first.split()
        if len(words) > 1 and not any(sep in words[0] for sep in "/\\"):
            return self.base(words[0].rstrip(":"))
        name = self.base(first)
        if self.interpreter(first):
            kind, target = self.runs(proc.argv)
            if kind == "script":
                return self.base(target)
        return name or proc.name

    def moxi_program(self, argv) -> tuple[str | None, str | None]:
        """(what makes it a Moxi program, the module it names) or (None, None)."""
        name = self.base(argv[0])
        if (script := _SCRIPT.fullmatch(name)) is not None:
            return name, script.group(1)
        if not self.interpreter(argv[0]):
            return None, None
        kind, target = self.runs(argv)
        if kind == "module" and (module := _MODULE.fullmatch(target)) is not None:
            return f"-m {target}", module.group(2)
        if kind == "script":
            script_name = self.base(target)
            if (script := _SCRIPT.fullmatch(script_name)) is not None:
                return script_name, script.group(1)
        return None, None

    def interpreter(self, first: str) -> bool:
        """Whether a program, its first argument `first`, is a Python interpreter: its base
        name is one (`python3.12`, `pypy3`), it is a macOS framework build's
        `Python.app/Contents/MacOS/Python`, or on Windows it is the Python launcher (`py`,
        `pyw`), which hands its command line to one."""
        name = self.base(first)
        return (_INTERPRETER.fullmatch(name) is not None
                or FRAMEWORK_PYTHON.fullmatch(first) is not None
                or (self.windows and name in _PY_LAUNCHERS))

    def runs(self, argv) -> tuple[str | None, str]:
        """What an interpreter's command line runs: ("module", name) for `-m`,
        ("script", path) for a script, else (None, "") (`-c`, stdin, nothing). The Python
        launcher's own version options come first and are passed over."""
        kind, target, _ = self.program_run(argv)
        return kind, target

    def program_run(self, argv) -> tuple[str | None, str, tuple[str, ...]]:
        """What `runs` says, and the words after it, which that program is given."""
        args = tuple(argv[1:])
        at = 0
        if self.windows and self.base(argv[0]) in _PY_LAUNCHERS:
            while at < len(args) and _PY_VERSION.fullmatch(args[at]):
                at += 1
        while at < len(args):
            part = args[at]
            if part == "--":
                at += 1
                break
            if part.startswith("--"):
                at += 2 if part in _LONG_VALUED else 1
                continue
            if part.startswith("-") and part != "-":
                for index, flag in enumerate(part[1:], start=1):
                    rest = part[index + 1:]
                    if flag == "m":
                        if rest:
                            return "module", rest, args[at + 1:]
                        return ("module", args[at + 1] if at + 1 < len(args) else "",
                                args[at + 2:])
                    if flag == "c":
                        return None, "", ()
                    if flag in _VALUED:
                        if not rest:
                            at += 1
                        break
                at += 1
                continue
            break
        if at >= len(args) or args[at] == "-":
            return None, "", ()
        return "script", args[at], args[at + 1:]

    def harness(self, argv) -> str | None:
        """The harness a program is, or is a helper of: its name is one of the harness's
        programs alone or followed by `-` and more. On Windows `base` has already dropped
        `.exe` and folded case, and the program is folded too."""
        return self.owner(argv, self.programs)

    def owner(self, argv, owners: Mapping[str, str]) -> str | None:
        """The value `owners` gives the first program, in its order, that a command line
        runs: its name is that program alone or followed by `-` and more. On Windows the
        program is matched without case too."""
        names = self.names(argv)
        for program, owner in owners.items():
            if self.windows:
                program = program.casefold()
            if any(name == program or name.startswith(program + "-") for name in names):
                return owner
        return None

    def tmux(self, argv) -> bool:
        return "tmux" in self.names(argv)

    def pytest_run(self, argv) -> bool:
        """Whether a command line is a pytest run: its program, the script an interpreter
        runs or else the base name of its first argument, is `pytest` or `py.test`, or an
        interpreter runs `-m pytest`. On Windows `base` drops `.exe` and folds case."""
        if not argv:
            return False
        name = self.base(argv[0])
        if not self.interpreter(argv[0]):
            return name in PYTEST_PROGRAMS
        kind, target = self.runs(argv)
        if kind == "module":
            return target == PYTEST_MODULE
        return kind == "script" and self.base(target) in PYTEST_PROGRAMS


def held_programs(programs, view=None, pid: int | None = None) -> tuple[str, ...]:
    """The `programs` that the process `pid` (default: this one) or a process above it
    runs, matched as the agent test matches a harness's program, in the order given. The
    climb stops where the walk's would: no visible parent, a process it can't read, past
    `LIMIT`, a loop."""
    view = _view.default_view() if view is None else view
    climb = _Walk(view, Run(os.getpid() if pid is None else pid, "", "", None),
                  is_windows=bool(getattr(view, "windows", False)))
    wanted = {program: program for program in programs}
    found: set[str] = set()
    try:
        above = view.read(climb.run.pid)
    except (Gone, Unread):
        return ()
    climb.seen.add(above.pid)
    while isinstance(above, Proc):
        if above.argv:
            for program in wanted:
                if program not in found and climb.owner(above.argv, {program: program}):
                    found.add(program)
        above = climb.up(above)
    return tuple(program for program in wanted if program in found)


def _pid(value: str | None) -> int | None:
    """A variable's value read as a pid: digits alone, else None."""
    if value is None or not (value.isascii() and value.isdigit()):
        return None
    return int(value)
