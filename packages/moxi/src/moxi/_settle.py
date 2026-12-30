"""The settle step and the teardown, each in a child process of `moxi install` or
`moxi uninstall`, and how the parent starts and waits for that child.

    python -m moxi._settle MODULE [--replace [--accept-diff]] [--skills | --no-skills]
                                  [--set=KEY=VALUE]...
                                                   the settle step of one module
    python -m moxi._settle --setup-only MODULE     a module's SETUP alone, then its record
    python -m moxi._settle MODULE --units-only [--replace]
                                                   a module's units alone
    python -m moxi._settle --teardown MODULE       a module's TEARDOWN

The parent holds the core lock for the whole install (`moxi.files.lock(core_lock())`)
and hands its claim to the one child it starts: the lock's descriptor is inherited by
that child alone (`pass_fds`; on Windows the handle, named in the `Popen`'s handle list)
and its number is in `MOXI_CORE_LOCK_FD`, set only in the child's environment. The
child's first act, before it imports the module or runs any step, is
`moxi.files.adopt_core_claim`: the claim is then this process's for its whole life, so
every core call it makes under the lock yields, and nothing it spawns inherits the claim.
A child given the variable whose claim does not check prints one line and exits 1 before
any step. Run by hand, with no variable, it holds no claim and each core call takes the
lock itself.

With the claim the parent hands over whether a person typed the install. The child
believes that answer only together with the claim, and only where it finds for itself that
the process that started it is a typed install (`moxi._install_person`). Every question
a step asks goes by `moxi._install_person.person()`; a child run by hand has nobody there,
and neither has a teardown.

On POSIX a parent killed outright leaves the child running with the lock's descriptor,
so the lock stays held until the child exits; on Windows the lock is freed when the
parent dies.

The settle step, in order: the home move (`moxi.home.move`) into the step's own stop
record; the settings the install was given (`--set`, `_set_values`); the module's install
choices (`settle_choices`); the module's `SETUP`; then the units: `plan`, each timer switch
with its `units.json` entry, `apply`. Those run in a `try` whose `finally` starts again exactly the units the move stopped
(`moxi.units.resume`), on every path: a refusal, a failed stop or rename, a setting that
is refused, a failed `SETUP`, a plan that refuses or keeps the unit, an interrupt. What
became of each setting is left for the parent in `install-values.json` (`_tell`), so that
the command the install prints to go on gives again each one that wasn't written. A
start the supervisor refuses is printed with the command that starts it by hand, left as a
doctor record, and the install exits 1. That record clears when a later start of the unit
succeeds, or when a later settle step ends clean and the unit then runs or was removed or
disabled by that step; a clean step with the unit still down keeps it.

Skills and the `moxi.installs` listeners come after the `finally`
(`_later_steps`), in that order, so a listener sees the run's units and placements.
Skills are placed by `moxi.place` in this process, its `apply` in a held span; the
module's first placements are made only when the install was given `--skills`, and a
placement refused or failed makes the step exit 1, as does a skill whose folder name is
not a skill name (`moxi-<name>`), which is not placed while the module's others are. They
run unless the move refused (other than for an old directory that is a link to a
relative path), a `--set` value was refused, `SETUP` failed, or steps 1 to 3 raised; a
unit the plan refused, or a start the `finally` couldn't make, leaves them to run and the
step exits 1. An install choice (`QUESTIONS`) is never asked about: it is settled once per
module, at its default or, on a new install, true for a key in `QUESTIONS_YES`, and
recorded in `questions.json` (`moxi._questions`). A key the config file already sets, or
one the install was given with `--set`, is recorded as a person's answer. A key whose
setting `needs` a module that isn't present is left alone until that module is. Every
listener's `on_install(module, found)` is called, the module's own included; one that fails is printed, the rest still run, and the step exits 1.

From the end of `SETUP` until the step's own end the module's `setup.json` entry reads
`unfinished` (`setup_finished`). A step that was interrupted or killed leaves it so, and the
next install that needs the module runs its settle step again.

Signals. The child takes SIGINT, SIGTERM, SIGHUP and SIGQUIT (on Windows SIGINT for
Ctrl-C, and SIGBREAK, which Python raises for Ctrl-Break and for a console close) as one
request to stop. A signal that was ignored when the process started stays ignored, so a
`nohup` install survives its terminal. The handlers are Python handlers, never `SIG_IGN`,
so a program the child starts gets default dispositions. In the steps, a signal raises
`Interrupted` at once, except inside the core's own writes (the move, a timer switch with
its entry, `apply`, the placer's `apply`, a choice's setting with its record), which
are marked `held()`: there it only sets the request, and the
write finishes before the request is obeyed. In the `finally` it only sets the request,
so `resume` and its reports always run. Then the child prints how many units it started
again and exits 130, the pair's private "interrupted" code. Once the step or the teardown
has returned, the child ignores these signals until it exits: a terminal's signal reaches
the child twice, from the terminal and forwarded by the parent, and the forwarded copy can
come late, after Python has put the default dispositions back while it shuts down, where
it would kill the child and the parent would read the signal in place of the exit code.
Nothing is started after that point, so the ignored dispositions reach no program.

The parent never kills the child. It waits with `Popen.wait()` and no timeout, under
handlers that record each signal and, on POSIX, forward it to the child; on Windows the
console delivers Ctrl-C, Ctrl-Break and a close to the child itself. When the child
exits interrupted, the parent runs nothing more and exits 1.

`moxi install MODULE --setup-only` runs the third form: step 2 of the settle step alone
(`SETUP` called, then its `setup.json` record) on the module as it is installed here, with
no home move, units, skills, install choices or listeners (`setup_only`). It writes no
unit, but where the backend loads a current unit its supervisor has not loaded (launchd's
`loads_kept`), it loads each of the module's units whose file is current and is not loaded
(`_load_current`), as an install does. It takes the same signals, the same lock claim and
the same exit codes.

`moxi install MODULE --units-only` runs the fourth form: step 3 alone (`units_only`), with
no home move, `SETUP`, `setup.json` write, skills, install choices or listeners. It restarts no
daemon for a version change (a daemon restarts only when its own unit text changes), so a
second run with nothing changed writes and restarts nothing, and says its units are
current. Its timers are decided by `_decide`, not `_switches`: a timer is written only
when the step clears it by name (`apply`'s `cleared`), and it clears one only when writing
it arms nothing or the person (`moxi._install_person.person()`) says yes. A timer that will
run (its switch reads on, it has no switch, or it shares a switch that reads on) is
otherwise held: nothing written, recorded or switched, and one line naming the way to
it: a full install, which writes it off, then `moxi services enable`, which asks the
operator's approval; for a timer with no switch, `moxi services enable` of it, which asks
the operator's approval and writes the unit itself, or the operator running the
units-only write at their own terminal; with no services installed, that last alone. The
step never turns a switch on, nor off but on the person's answer. It takes the same
signals and lock claim; it exits 1 when a unit failed or a switch can't be read, else 3
(`moxi.exit.REFUSED`) when it held a timer, else 0.

What stays the residual: SIGKILL, power loss, and on Windows a console close, after which
Windows ends the process within about five seconds of the handler returning, whatever
Python does. A child ended so runs no `finally`: what the move stopped stays stopped until
it is started by hand.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Callable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import _install_person

_WINDOWS = sys.platform == "win32"

#: The child's exit code for "interrupted", private to the parent and child.
INTERRUPTED = 130
#: The teardown child's exit code when the module's `TEARDOWN` could not be loaded, so it
#: never ran and removed nothing; private to the parent and child.
NOT_RUN = 4
#: The file in the core's state directory that holds the version each module's `SETUP`
#: last ran at: `{"<module>": {"version": <str or null>, "at": <UTC>}}`. An entry with
#: `"unfinished": true` is of a settle step that hasn't come to its end since.
SETUP_FILE = "setup.json"
#: The file in the core's state directory where a settle child given settings (`--set`)
#: leaves what became of each, for the install that waits for it (`take_told`).
VALUES_FILE = "install-values.json"
#: What became of a setting an install was given: written; refused as it was typed; or
#: refused with the `moxi config set` that sets it named. One that came to none of these,
#: because the step ended first or the write failed, is LEFT.
SET, REFUSED, NAMED, LEFT = "set", "refused", "named", "left"
#: The `moxi install` flag that runs an installed module's `SETUP` alone and records it,
#: installing nothing. Every line that names the command takes it from `setup_command`.
SETUP_ONLY = "--setup-only"


def setup_command(module: str) -> str:
    """The command that runs `module`'s `SETUP` again and records it, installing nothing
    and reaching no index: the doctor's fix for a stale setup, and the line a failed
    `--setup-only` run names."""
    return f"moxi install {module} {SETUP_ONLY}"


class Interrupted(BaseException):
    """Raised in the child's steps when a stop request arrives outside a held span. It is
    a `BaseException`, so code that catches `Exception` doesn't swallow it."""

    def __init__(self, signum: int | None = None):
        super().__init__(signum)
        self.signum = signum


# -- one writer for every line -----------------------------------------------------------------

class _Guarded:
    """A text stream that, once a write fails with `OSError` (the terminal gone after an
    SSH drop), drops that write and every later one instead of raising."""

    def __init__(self, inner):
        self._inner = inner

    def write(self, text: str) -> int:
        if not _lines.gone:
            try:
                return self._inner.write(text)
            except OSError:
                _lines.gone = True
        return len(text)

    def flush(self) -> None:
        if not _lines.gone:
            try:
                self._inner.flush()
            except OSError:
                _lines.gone = True

    def __getattr__(self, name: str):
        return getattr(self._inner, name)


class _Lines:
    gone = False


_lines = _Lines()


def say(line: str, *, err: bool = False) -> None:
    """Print one line to stdout (or stderr with `err=True`). After a write fails with
    `OSError`, this line and every later one are dropped, never raised."""
    if _lines.gone:
        return
    stream = sys.stderr if err else sys.stdout
    if stream is None:
        return
    try:
        stream.write(f"{line}\n")
        stream.flush()
    except OSError:
        _lines.gone = True


def guard_streams() -> None:
    """Make `sys.stdout` and `sys.stderr` drop writes once the terminal is gone, so a
    print anywhere in the process can't raise after a hang-up."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is not None and not isinstance(stream, _Guarded):
            setattr(sys, name, _Guarded(stream))


# -- the child's signals -----------------------------------------------------------------------

STEPS = "steps"
RESTART = "restart"


class _Signals:
    """The child's stop request and phase. `raising` is the steps flag: the handler
    raises only while it is set, and clears it when it does; the body clears it as its
    last act, so a signal at the end of the `try` can't skip the restart."""

    def __init__(self):
        self.request: int | None = None
        self.phase = STEPS
        self.raising = False
        self.depth = 0


_state = _Signals()


def signals() -> tuple[int, ...]:
    """The signals the child and the parent handle on this system."""
    if _WINDOWS:
        return (signal.SIGINT, signal.SIGBREAK)
    return (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT)


def _on_signal(signum, frame) -> None:
    if _state.request is None:
        _state.request = signum
    if _state.phase == STEPS and _state.raising and _state.depth == 0:
        _state.raising = False
        raise Interrupted(signum)


def install_handlers() -> None:
    """The child's handlers for `signals()`. One the process started with ignored is left
    ignored."""
    for signum in signals():
        if signal.getsignal(signum) == signal.SIG_IGN:
            continue
        signal.signal(signum, _on_signal)


@contextmanager
def held():
    """A span of the core's own writes: a signal inside only sets the stop request, and
    the request is obeyed when the outermost span ends."""
    _state.depth += 1
    try:
        yield
    finally:
        _state.depth -= 1
    if _state.depth == 0:
        check()


def check() -> None:
    """Raise `Interrupted` when a stop request is set (in the steps phase): after a held
    span, and when `SETUP` or a listener returns, so code that caught `Interrupted`
    still stops there."""
    if _state.request is not None and _state.phase == STEPS:
        _state.raising = False
        raise Interrupted(_state.request)


def interrupted() -> bool:
    """Whether a stop request is set."""
    return _state.request is not None


# -- the parent ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Outcome:
    """How a child ended: its exit code, and the signals the parent caught meanwhile."""

    code: int
    signals: tuple[int, ...] = field(default=())

    @property
    def interrupted(self) -> bool:
        return bool(self.signals) or self.code == INTERRUPTED


def child_argv(python: str, module: str, *, replace: bool = False,
               accept_diff: bool = False, teardown: bool = False, setup_only: bool = False,
               units_only: bool = False, install_skills: bool | None = None,
               values: Sequence[tuple[str, str]] = ()) -> list[str]:
    """The settle child's command line (or the teardown child's, the `--setup-only`
    child's or the `--units-only` child's). `install_skills` is the install's flag for
    the module's skills: True for `--skills`, False for `--no-skills`, None for neither,
    which places none that weren't placed before. `values` are the module's settings the
    install was given (`--set`), each a key and its value as typed."""
    from .units import UNITS_ONLY

    argv = [str(python), "-P", "-m", "moxi._settle"]
    if teardown:
        return [*argv, "--teardown", module]
    if setup_only:
        return [*argv, SETUP_ONLY, module]
    if units_only:
        return [*argv, module, UNITS_ONLY] + (["--replace"] if replace else [])
    argv += [module] + (["--replace"] if replace else [])
    if accept_diff:
        argv.append("--accept-diff")
    if install_skills is not None:
        argv.append("--skills" if install_skills else "--no-skills")
    argv += [f"--set={key}={value}" for key, value in values]
    return argv


def run_child(argv: list[str], *, person: bool = False,
              env: dict[str, str] | None = None) -> Outcome:
    """Start a settle or teardown child with this process's claim on the core lock, and
    wait for it to exit, however long it takes. `person` is whether a person typed the
    install; the child is told so (`moxi._install_person`).

    The caller holds the core lock (`moxi.files.lock(core_lock())`). While the child
    runs, this process's handlers for `signals()` record each signal and, on POSIX,
    forward it to the child; they never raise, so the wait is never cut short, and the
    child is never killed from here. A signal ignored here stays ignored. The handlers
    it replaced are put back when the child has exited.
    """
    from . import files, paths

    fd = files._descriptor(paths.core_lock())
    child_env = _child_env(argv, os.environ if env is None else env, person=person)
    seen: list[int] = []
    box: list[subprocess.Popen] = []

    def forward(signum, frame) -> None:
        seen.append(signum)
        if box and not _WINDOWS:
            try:
                box[0].send_signal(signum)
            except OSError:
                pass

    replaced = {}
    for signum in signals():
        current = signal.getsignal(signum)
        if current == signal.SIG_IGN:
            continue
        replaced[signum] = current
        signal.signal(signum, forward)
    try:
        try:
            proc = _start(argv, child_env, fd)
        except OSError as exc:
            say(f"moxi: cannot run {argv[0]}: {exc}", err=True)
            return Outcome(127, tuple(seen))
        box.append(proc)
        if seen and not _WINDOWS:
            # A signal that came before the child existed: it is told now.
            try:
                proc.send_signal(seen[0])
            except OSError:
                pass
        code = proc.wait()
    finally:
        for signum, handler in replaced.items():
            signal.signal(signum, handler if handler is not None else signal.SIG_DFL)
    return Outcome(code, tuple(seen))


def _child_env(argv: list[str], env, *, person: bool = False) -> dict[str, str]:
    """The settle child's environment, including the install command's store answer and
    whether a person typed the install."""
    child_env = dict(env)
    from . import CHECKOUT_STORE_UPGRADE_ENV, _checkout_store_upgrade
    from .units import UNITS_ONLY

    # A settle child that runs SETUP is part of the install command that received the
    # answer. Teardown and units-only children start no setup and inherit no answer.
    if (_checkout_store_upgrade and "--teardown" not in argv
            and UNITS_ONLY not in argv):
        child_env[CHECKOUT_STORE_UPGRADE_ENV] = "1"
    else:
        child_env.pop(CHECKOUT_STORE_UPGRADE_ENV, None)
    _install_person.hand_over(child_env, person=person)
    return child_env


def _start(argv: list[str], env: dict[str, str], fd: int) -> subprocess.Popen:
    from .files import LOCK_FD_ENV

    if not _WINDOWS:
        env[LOCK_FD_ENV] = str(fd)
        return subprocess.Popen(argv, env=env, pass_fds=(fd,))
    import msvcrt

    handle = msvcrt.get_osfhandle(fd)
    os.set_handle_inheritable(handle, True)
    try:
        info = subprocess.STARTUPINFO()
        info.lpAttributeList = {"handle_list": [handle]}
        env[LOCK_FD_ENV] = str(handle)
        return subprocess.Popen(argv, env=env, startupinfo=info, close_fds=True)
    finally:
        os.set_handle_inheritable(handle, False)


# -- setup.json ------------------------------------------------------------------------------------

def setup_path():
    """`setup.json`'s path; the settle step and the doctor both read it here."""
    from . import paths

    return paths.core().state_dir() / SETUP_FILE


def setup_versions() -> dict[str, dict]:
    """Every module's entry in `setup.json`; empty when the file is missing or unreadable."""
    import json

    try:
        data = json.loads(setup_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def setup_version(module: str) -> str | None:
    """The version `module`'s `SETUP` last ran at, or None when none is recorded."""
    entry = setup_versions().get(module)
    version = entry.get("version") if isinstance(entry, dict) else None
    return version if isinstance(version, str) else None


def record_setup(module: str, version: str | None, *, unfinished: bool = False) -> None:
    """Record that `module`'s `SETUP` ran (or that it declares none) at `version`. With
    `unfinished` the entry says that its settle step has more to do, until
    `finish_setup`."""
    import time

    at = time.strftime(  # noqa: MX7 -- a stored UTC stamp
        "%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    entry = {"version": version, "at": at}
    if unfinished:
        entry["unfinished"] = True
    _change_setup(lambda data: data.__setitem__(module, entry))


def finish_setup(module: str) -> None:
    """Record that `module`'s settle step came to its end."""
    def finish(data: dict) -> None:
        entry = data.get(module)
        if isinstance(entry, dict):
            entry.pop("unfinished", None)
    _change_setup(finish)


def setup_finished(module: str) -> bool:
    """Whether a settle step of `module` that ran its `SETUP` also came to its end here,
    its units and skills behind it. False where one was cut off, whether by a signal or
    killed outright, as it is where none ran (`moxi.modules.setup_ran`)."""
    entry = setup_versions().get(module)
    return isinstance(entry, dict) and not entry.get("unfinished")


def forget_setup(module: str) -> None:
    """Drop `module`'s entry (uninstall)."""
    if setup_path().exists():
        _change_setup(lambda data: data.pop(module, None))


def _change_setup(fn) -> None:
    import json

    from . import files

    def edit(old: bytes | None) -> bytes:
        try:
            data = json.loads(old) if old else {}
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        fn(data)
        return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")

    files.update(setup_path(), edit)


# -- the settings an install was given ---------------------------------------------------------

def values_path():
    """`install-values.json`'s path."""
    from . import paths

    return paths.core().state_dir() / VALUES_FILE


def forget_told() -> None:
    """Remove what an earlier child left in `install-values.json`."""
    values_path().unlink(missing_ok=True)


def take_told() -> list[str]:
    """What became of each setting the last child was given, in their order, and remove
    the file. Shorter than what it was given where the child ended first; empty when it
    left nothing."""
    import json

    try:
        told = json.loads(values_path().read_text(encoding="utf-8"))
        forget_told()
    except (OSError, ValueError):
        return []
    return told if isinstance(told, list) else []


def set_words(label: str, value: str, state: str) -> list[str]:
    """The words that give a setting again in a printed `moxi install`: none for one that
    was written or whose own command was named, and no value for one that was refused, so
    that the command isn't taken until the person puts it right."""
    if state == LEFT:
        return ["--set", f"{label}={value}"]
    return ["--set", label] if state == REFUSED else []


# -- the settle step ---------------------------------------------------------------------------

@dataclass
class Settle:
    """One module's settle step: what the steps share."""

    module: str
    found: object
    replace: bool = False
    #: The version `SETUP` last ran at, read before anything writes it.
    before: str | None = None
    #: The stop record the move fills and the `finally` starts again.
    stopped: list = field(default_factory=list)
    failed: bool = False
    #: The backend ids of the units the unit step removed or disabled: their `resume:`
    #: records clear at a clean end, since the declaration now sets their state.
    gone: set = field(default_factory=set)
    #: The move refused in a way that leaves the rest of the step to run (an old
    #: directory that is a link to a relative path): the step goes on, and exits 1.
    moved: bool = True
    #: Whether the install was given `--skills` (True) or `--no-skills` (False); None for
    #: neither, which places nothing new.
    skills: bool | None = None
    #: The module's settings the install was given (`--set`), each a key and its value as
    #: typed, in the order given.
    values: Sequence[tuple[str, str]] = ()
    #: What became of each of `values` so far, in their order (`_tell`).
    told: list[str] = field(default_factory=list)
    #: The line of a move that left the old directory in place and the step running, held
    #: until the settings are written, since it names the command to run again.
    move_line: str | None = None
    #: Whether each install choice could be settled (`settle_choices`): the step goes on
    #: when one couldn't, and exits 1.
    chosen: bool = True
    #: Whether steps 4 and 5 run after the `finally`: not after a move that refused
    #: (other than the relative link above), a `--set` value that was refused, a failed
    #: `SETUP`, or an exception in steps 1 to 3.
    later: bool = True
    #: The command a failed `SETUP`'s line says to run again; None for
    #: `moxi install <module>`.
    again: str | None = None
    #: Whether a replace moves a placed skill's occupant aside though it differs from
    #: the module's (`--accept-diff`); without it a person at a terminal is asked, and
    #: with nobody there it is refused.
    accept_diff: bool = False
    #: The units alone (`--units-only`): the timers are decided by `_decide`, and no
    #: daemon restarts for a version change.
    units_only: bool = False
    #: The timers `_decide` cleared, as `<module>/<name>`: `apply`'s `cleared`.
    cleared: set = field(default_factory=set)
    #: The timers `_decide` held for the person, as `<module>/<name>`.
    waiting: list = field(default_factory=list)
    #: Whether `_decide` wrote a switch or a `units.json` entry.
    noted: bool = False
    #: Whether this step recorded the end of `SETUP`, as unfinished until its own end.
    recorded: bool = False

    @property
    def restart(self) -> bool:
        """Whether the installed version differs from the one `SETUP` last ran at; never
        for the units alone."""
        return not self.units_only and self.found.version != self.before


def _record_keys(module: str, found) -> None:
    """Record `module`'s declared keys for other copies (`moxi._keys`); a
    schema that cannot be read, or a failed record, never fails the step."""
    from . import _keys, config

    try:
        schema = config.schema_for(found)
    except Exception:  # noqa: BLE001 - recording never fails the settle step
        return
    if schema is not None:
        _keys.record_keys(module, schema)


def settle(module: str, *, replace: bool = False, accept_diff: bool = False,
           install_skills: bool | None = None,
           values: Sequence[tuple[str, str]] = ()) -> int:
    """Run `module`'s settle step in this process, setting `values` before its `SETUP`;
    returns the exit code: 0, 1 on a failure, `INTERRUPTED` on a stop request."""
    from . import modules

    found = modules.load(module)
    if found.state != modules.PRESENT:
        say(f"{module}: not set up, the module is {found.state}"
            + (f": {found.reason}" if found.reason else ""), err=True)
        return 1
    _record_keys(module, found)
    step = Settle(module, found, replace, setup_version(module), skills=install_skills,
                  accept_diff=accept_diff, values=values)
    try:
        try:
            try:
                step.failed = not _steps(step)
            except Interrupted:
                step.failed = True
            except Exception as exc:
                _state.raising = False
                step.failed = True
                step.later = False
                say(f"{module}: the settle step failed: {_one_line(exc)}", err=True)
        except Interrupted:  # a signal in an except clause above
            step.failed = True
            step.later = False
    finally:
        # A plain store first: the handler is called only between bytecodes that check
        # for it, and none does before this one, so nothing can raise from here on.
        _state.raising = False
        _state.phase = RESTART
        started, problems = _restart(step)
        _state.phase = STEPS
    if _state.request is not None:
        say(f"{module}: interrupted; started again {started} of the {len(step.stopped)} "  # noqa: MX7 -- started is a count
            f"units the move stopped", err=True)
        return INTERRUPTED
    _noted(step, "a service did not start again", ok=not problems)
    _noted(step, "its old folder was left in place", ok=step.moved or step.failed)
    _noted(step, "an install choice was not settled", ok=step.chosen)
    code = 1 if step.failed or problems or not (step.moved and step.chosen) else 0
    if step.later:
        later = _later_steps(step)
        if later == INTERRUPTED:
            return INTERRUPTED
        code = code or later
    if step.recorded:
        finish_setup(module)
    if code == 0:
        _clear_resume_records(step)
    return code


def _steps(step: Settle) -> bool:
    """Steps 1 to 3; True when each went through. Sets the steps flag first and clears
    it as its last act."""
    _state.raising = True
    ok = (_noted(step, "its files were not moved", ok=_move(step))
          and _noted(step, "a setting was not set", ok=_set_values(step)))
    if ok:
        settle_choices(step)
        ok = _noted(step, "its setup failed", ok=_setup(step))
    if not ok:
        step.later = False
    ok = ok and _noted(step, "a service or timer was not set up", ok=_units(step))
    _state.raising = False
    _after_steps()
    return ok


def _noted(step: Settle, what: str, *, ok: bool) -> bool:
    """`ok`, with `what` failed noted for the list the install ends with where it isn't."""
    from ._choice_list import note

    if not ok:
        note("failed", step.module, what)
    return ok


def _after_steps() -> None:
    """Nothing; a test delivers a signal here, between the steps and the `finally`."""


def _move(step: Settle) -> bool:
    """Step 1: the home move."""
    from . import home

    try:
        with held():
            home.move(step.module, step.stopped, replace=step.replace, say=say)
    except home.MoveError as exc:
        if exc.only_move and step.values:
            step.move_line = exc.line
        else:
            say(_as_typed(step, exc.line), err=True)
        if exc.only_move:
            # Nothing was stopped or moved, and the old directory is still read in
            # place, so setup and the units go on; the install still exits 1.
            step.moved = False
            return True
        return False
    return True


def _set_values(step: Settle) -> bool:
    """Between steps 1 and 2: the settings the install was given (`--set`), in the order
    given, so that `SETUP` reads them. The first one refused stops the step: a later value
    is not written, and `SETUP` doesn't run."""
    try:
        for key, value in step.values:
            if not _set_value(step, key, value):
                say(f"setup {step.module}: not run, because {key} was not set", err=True)
                return False
        return True
    finally:
        if step.move_line is not None:
            say(_as_typed(step, step.move_line), err=True)


def _tell(step: Settle, state: str) -> None:
    """Note what became of the next of the step's settings, for this step and for the
    install that waits for it. A note that can't be written is left out: the install then
    names the setting as not written, and setting it twice does no harm."""
    import json

    from . import files

    step.told.append(state)
    try:
        files.atomic_write(values_path(), json.dumps(step.told))
    except OSError:
        pass


def _is_timer_switch(module: str, key: str) -> bool:
    from .units import _turn_on

    return any(kind == "timer" for kind, *_ in _turn_on._switches(module, key))


def flags_typed(*, replace: bool, accept_diff: bool, skills: bool | None) -> list[str]:
    """The flags of an install that each module's settle step is given, as typed."""
    flags = [flag for flag, given in (("--replace", replace), ("--accept-diff", accept_diff))
             if given]
    return flags + ([] if skills is None else ["--skills" if skills else "--no-skills"])


def _as_typed(step: Settle, line: str) -> str:
    """`line` with the `moxi install` it names giving again the flags the step was given
    and each of its settings that isn't written. A timer's switch is left out, since no
    install takes it."""
    from .terminal import pasted_line

    typed = flags_typed(replace=step.replace, accept_diff=step.accept_diff,
                        skills=step.skills)
    words = []
    for index, (key, value) in enumerate(step.values):
        state = step.told[index] if index < len(step.told) else LEFT
        if state != LEFT or not _is_timer_switch(step.module, key):
            words += set_words(key, value, state)
    for flags in ([], ["--replace"]):
        command = ["moxi", "install", step.module, *flags]
        again = [*command, *(flag for flag in typed if flag not in flags), *words]
        line = line.replace(f"`{' '.join(command)}`", f"`{pasted_line(again)}`")
    return line


def _set_value(step: Settle, key: str, value: str) -> bool:
    """Set `key` to `value`, as typed, the way `moxi config set` does: a run that isn't
    the person's own turns no daemon on, a change the module keeps for the operator is
    asked of them, and a row of a table goes through its hook. The switch of a timer is
    refused to anyone (`timer_switch_text`). A daemon the key switches waits for the unit
    step, which comes after `SETUP`. A key that is one of the module's install choices is
    recorded as answered, so `settle_choices` leaves it."""
    from . import _operator_change, _questions, config
    from .exit import TEMPFAIL
    from .terminal import pasted_line
    from .units import _turn_on

    module = step.module
    command = ["moxi", "config", "set", module, key, value]
    state = REFUSED
    if _is_timer_switch(module, key):
        refused, state = timer_switch_text(pasted_line(command)), NAMED
    else:
        refused = _turn_on.refusal(module, key, "set", value)
        if refused is None:
            passed = _operator_change.gate(module, key, "set", value, argv=command,
                                           request=None)
            if not passed.go:
                refused = passed.text
                state = LEFT if passed.code == TEMPFAIL else REFUSED
    if refused is not None:
        _tell(step, state)
        say(f"{module}: {key} not set: {refused}", err=True)
        return False
    warnings: list[str] = []
    try:
        with held():
            if config.table_of(module, key) is not None:
                _, warnings = config.change_table(module, key, "set", value,
                                                  by="moxi install")
            else:
                config._change(module, key, "set", value, by="moxi install", text=True)
            if key in step.found.questions:
                _questions.record(module, key)
            _tell(step, SET)
    except config.ConfigError as exc:
        # A held lock, or a file that isn't TOML, is no fault of the value's.
        _tell(step, LEFT if exc.exit_code == TEMPFAIL or exc.key is None else REFUSED)
        say(f"{module}: {key} not set: {exc}", err=True)
        return False
    say(f"{module}: {key} set (by moxi install)")
    for line in warnings:
        say(f"warning: {line}")
    return True


def timer_switch_text(command: str) -> str:
    """Why an install given a timer's switch (`--set`) doesn't set it. `command` is the
    `moxi config set` that does."""
    return (f"it is a timer's switch, and an install turns no timer on for you. Once the "
            f"module is installed, run: {command}")


def settle_choices(step: Settle) -> None:
    """Between steps 1 and 2, after the settings the install was given: settle the
    module's install choices (`QUESTIONS`), in the order declared, asking nothing.

    A key recorded for the module is left. So is one whose setting needs a module that
    isn't present (`needs_absent`). A key the config file already sets is somebody's
    choice: it is recorded as answered and not written. On a new install (`SETUP` has
    never finished here) a key in `QUESTIONS_YES` is set true and any other is not
    written; on an update nothing is written, so nothing is switched on or off. Either
    way the key is recorded with `settled`, the value it has now, in one held span with
    its write.

    This runs before `SETUP`, whose end is what makes the next run an update: an install
    cut off later has settled its choices, and one cut off here settles the rest as the
    new install it still is. A key that isn't switch-shaped (a bool read at use, no `env`,
    default false; or a switch table's entry), a config that can't be read and a write
    that is refused each print why, and the step exits 1 (`step.chosen`); setup goes on."""
    from . import _questions, config
    from .units import switch_problem

    module, found = step.module, step.found
    if not found.questions:
        return
    try:
        schema = config.schema_for(found)
    except config.ConfigError as exc:
        say(f"{module}: install choices not settled: {_one_line(exc)}", err=True)
        step.chosen = False
        return
    done = _questions.recorded(module)
    for key in found.questions:
        problem = switch_problem(schema, key)
        if problem is not None:
            say(f"{module}: install choice {key} not settled: {problem}", err=True)
            step.chosen = False
            continue
        if key in done or needs_absent(schema, key):
            continue
        try:
            settings = config.load(module, schema)
            if settings.source(key) == "file":
                with held():
                    _questions.record(module, key)
                continue
            on = bool(settings[key])
            with held():
                if step.before is None and key in found.questions_yes:
                    config.set_value(module, key, value=True, by="moxi install")
                    on = True
                _questions.record(module, key, settled=on)
        except config.ConfigError as exc:
            say(f"{module}: install choice {key} not settled: {exc}", err=True)
            step.chosen = False


def _setup(step: Settle) -> bool:
    """Step 2: `SETUP`, imported and called, then `setup.json`."""
    module, target = step.module, step.found.setup
    again = _as_typed(step, f"`{step.again or f'moxi install {module}'}`")
    if target:
        say(f"setup {module}: running {target}")
        try:
            result = _call(target)
        except Interrupted:
            say(f"setup {module}: interrupted", err=True)
            raise
        except SystemExit as exc:
            result = exc.code
        except Exception as exc:
            check()
            say(f"setup {module}: failed ({_one_line(exc)}). The install stays; run "
                f"{again} again once the cause is fixed.", err=True)
            return False
        check()
        code = _exit_code(result)
        if code != 0:
            if isinstance(result, str):
                say(result, err=True)
            say(f"setup {module}: failed (exit {code}). The install stays; run "
                f"{again} again once the cause is fixed.", err=True)
            return False
        say(f"setup {module}: done")
    with held():
        # The units and the rest are still to come, but not after `--setup-only`, which
        # leaves what the entry says of them.
        whole = step.again is None
        record_setup(module, step.found.version,
                     unfinished=whole or (module in setup_versions()
                                          and not setup_finished(module)))
        step.recorded = whole
    return True


def _units(step: Settle) -> bool:
    """Step 3: plan, the timer switches with their `units.json` entries (`_switches`, or
    `_decide` for the units alone), apply, and the record's entries for units the unit
    step removed or disabled taken out."""
    from . import units
    from .units import _backend

    module, found = step.module, step.found
    try:
        _backend.implementation()
    except NotImplementedError as exc:
        if not (found.daemons or found.timers or found.units_from):
            if step.units_only:
                say(_current_line(module))
            return True  # no writer here, so no unit of moxi's can be here either
        say(f"{module}: units not written: {exc}", err=True)
        return False
    try:
        changes = units.plan(module)
    except ValueError as exc:
        say(f"{module}: units not planned: {exc}", err=True)
        return False
    if step.units_only:
        ok = _decide(step, changes)
        cleared = step.cleared
    else:
        ok = _switches(step, changes)
        cleared = None
    # A service whose switch is off is in the list a full install ends with.
    listed = {change.reason for change in changes if not step.units_only
              and change.action == "skip" and change.cause == "switch"}
    with held():
        applied = units.apply(changes, replace=step.replace, restart=step.restart,
                              say=lambda line: None if line in listed else say(line),
                              cleared=cleared)
        _take_out(step.stopped, applied)
    step.gone = _gone_ids(module, applied)
    if (step.units_only and not step.noted
            and all(c.action in ("keep", "skip") for c in changes)):
        say(_current_line(module, _loaded_again(applied)))
    return ok and all(a.ok for a in applied)


def _current_line(module: str, loaded: int = 0) -> str:
    """The line for a unit step that wrote nothing; `loaded` counts the current units it
    loaded again (`_loaded_again`)."""
    line = f"{module}: its units are current; nothing was written"
    if loaded:
        line += (f", and the {loaded} that the supervisor had not loaded "
                 f"{'was' if loaded == 1 else 'were'} loaded")
    return line


def _loaded_again(applied) -> int:
    """How many of `applied` are a `keep` the backend loaded again: ok, with its line."""
    return sum(1 for a in applied if a.change.action == "keep" and a.ok and a.lines)


def _load_current(module: str) -> bool:
    """After `--setup-only`: each of `module`'s units whose file is current and which its
    supervisor has not loaded is loaded again, where the backend does that (`loads_kept`);
    nothing is written. False when one failed to load; True when there is nothing to do,
    and when the plan can't be made, which is said."""
    from . import units
    from .units import _backend

    try:
        impl = _backend.implementation()
    except NotImplementedError:
        return True
    if impl is None or not getattr(impl, "loads_kept", False):
        return True
    try:
        changes = [c for c in units.plan(module) if c.action == "keep"]
    except ValueError as exc:
        say(f"{module}: its units were not looked at: {exc}", err=True)
        return True
    if not changes:
        return True
    with held():
        applied = units.apply(changes, say=say)
    return all(a.ok for a in applied)


def _switches(step: Settle, changes) -> bool:
    """Each switched timer `plan` will write or keep: a new or changed one is set off,
    whoever runs the install and with nothing asked, and an unchanged one is left. The
    switch is written first and its `units.json` entry second.

    A switch key another daemon or timer of the module also uses is never written here:
    writing it would turn that unit on or off too. The key is left as the file has it.
    While it reads off, the timer's entry is written and the timer installed, off; while
    it reads on, no entry is written, so `apply` holds the timer and says how it gets
    installed. One line names the key either way.

    An off written here is never a person's answer: where the switch is one of the
    module's install choices it is recorded as settled off. A person's answer stands only
    where it was off already.

    A new timer set off is left for the list the install ends with. A changed one is said
    here too, and noted for the list where it was on."""
    from . import _questions, config
    from ._choice_list import note
    from .units import _apply
    from .units import _state as recorded

    module, ok = step.module, True
    for change in changes:
        if (change.kind != "timer" or change.switch is None or change.digest is None
                or change.action not in ("add", "change", "keep")):
            continue
        before = recorded.recorded(module, change.name)
        if before == change.digest:
            continue
        switch = change.switch
        others = _apply.sharers(change, changes)
        if others:
            ok = _shared(step, change, others) and ok
            continue
        try:
            on = bool(config.load(module, config.schema_for(step.found))[switch])
            with held():
                config.set_value(module, switch, value=False, by="moxi install")
                if switch in step.found.questions and (
                        on or switch not in _questions.recorded(module)):
                    _questions.record(module, switch, settled=False)
                recorded.record(module, change.name, change.digest)
        except config.ConfigError as exc:
            say(f"{change.unit}: its switch {switch} was not written: {exc}", err=True)
            ok = False
            continue
        if before is not None:
            say(f"{change.unit} changed (its schedule or command), so it is off again: "
                f"moxi config set {module} {switch} true")
        if on and before is not None:
            note("set_off", module, switch)
    return ok


def _shared(step: Settle, change, others: list[str]) -> bool:
    """A new or changed timer whose switch other units also use: the key is read, never
    written. Off: the entry is written, so the timer is installed off. On: nothing is
    written, and `apply` holds the timer (it prints the line for an `add` or `change`)."""
    from . import config
    from .units import _apply
    from .units import _state as recorded

    module, switch = step.module, change.switch
    try:
        on = bool(config.load(module, config.schema_for(step.found))[switch])
    except (config.ConfigError, KeyError, TypeError) as exc:
        say(f"{change.unit}: its switch {switch} cannot be read: {_one_line(exc)}", err=True)
        return False
    if not on:
        with held():
            recorded.record(module, change.name, change.digest)
        say(_apply.shared_line(change, others, held=False))
    elif change.action == "keep":
        say(_apply.shared_line(change, others, held=True))
    return True


def _decide(step: Settle, changes) -> bool:
    """The units alone: decide each timer exactly as `apply` will act on it, and put in
    `step.cleared` each one `apply` may write. A `refuse` for a foreign file counts as a
    `change` under `--replace`, as `apply` turns it into one. Returns False when a switch
    can't be read or written.

    A timer `add` or `change`:

    - with no switch (it decides at run time whether it runs): asked about at the
      keyboard, `[Y/n]`; a yes clears it, a no leaves it unwritten;
    - whose `units.json` entry already holds the planned digest: cleared, nothing asked,
      since that declaration was decided before and only the person can have turned its
      switch on since;
    - whose switch reads off: its entry written, cleared (it is written, off);
    - whose switch another unit also uses and reads on: held;
    - whose switch reads on: asked about at the keyboard, `[Y/n]`; a yes writes its entry
      and clears it, a no sets the switch false, writes the entry and clears it.

    Only a run that passes the person test (`moxi._install_person.person()`) is asked. In
    any other, each timer that would be asked about is held: nothing written for it, and one
    line (`_held_line`) naming the way to it (`step.waiting`). A config
    that won't load clears no switched timer, with one line. A `keep` whose entry is
    missing or differs has its entry written: the unit is already on disk, so that arms
    nothing new."""
    from . import config, units
    from .units import _apply
    from .units import _state as recorded

    module, ok = step.module, True
    settings, unreadable = None, False
    person: list[bool] = []

    def at_keyboard() -> bool:
        if not person:
            person.append(_install_person.person())
        return person[0]

    def hold(change, line: str) -> None:
        say(line)
        step.waiting.append(change.unit)

    for change in changes:
        if change.kind != "timer":
            continue
        action, displaced = change.action, False
        if (action == "refuse" and change.cause == "foreign" and step.replace
                and change.texts):
            action, displaced = "change", True
        switch, digest = change.switch, change.digest
        if action == "keep":
            if (switch is not None and digest is not None
                    and recorded.recorded(module, change.name) != digest):
                with held():
                    recorded.record(module, change.name, digest)
                step.noted = True
            continue
        if action not in ("add", "change"):
            continue
        waits = _held_line(change, replace=displaced)
        if switch is None:
            if not at_keyboard():
                hold(change, waits)
            elif _ask(f"{change.unit}: {_describe(change)}. It runs when {module} reads "
                      f"it on; write it? [Y/n] ", suggest_yes=True):
                _mark_person(change, units.digest(change.entry))
                step.cleared.add(change.unit)
            continue
        if digest is None:
            continue
        if settings is None and not unreadable:
            try:
                settings = config.load(module, config.schema_for(step.found))
            except config.ConfigError as exc:
                unreadable, ok = True, False
                say(f"{module}: its config cannot be read, so no switched timer was "
                    f"written: {_one_line(exc)}", err=True)
        if unreadable:
            continue
        if recorded.recorded(module, change.name) == digest:
            step.cleared.add(change.unit)
            continue
        try:
            on = bool(settings[switch])
        except (KeyError, TypeError) as exc:
            say(f"{change.unit}: its switch {switch} cannot be read: {_one_line(exc)}",
                err=True)
            ok = False
            continue
        others = _apply.sharers(change, changes)
        if on and others:
            hold(change, _apply.shared_line(change, others, held=True))
            continue
        yes = True
        if on:
            if not at_keyboard():
                hold(change, waits)
                continue
            if action == "change" and not displaced:
                question = (f"{change.unit} changed (its schedule or command); write the "
                            f"new one and keep it on? [Y/n] ")
            else:
                question = (f"{change.unit}: {_describe(change)}. Its switch "
                            f"{module}.{switch} is on; write it and let it run? [Y/n] ")
            yes = _ask(question, suggest_yes=True)
            if yes:
                _mark_person(change, digest)
        try:
            with held():
                if not yes:
                    config.set_value(module, switch, value=False, by="moxi install")
                recorded.record(module, change.name, digest)
        except config.ConfigError as exc:
            say(f"{change.unit}: its switch {switch} was not written: {exc}", err=True)
            ok = False
            continue
        step.noted = True
        step.cleared.add(change.unit)
        if not yes:
            say(f"{change.unit} is off; turn it on with: moxi config set {module} "
                f"{switch} true")
    return ok


def _held_line(change, *, replace: bool = False) -> str:
    """The line for a timer `_decide` holds. One with a switch takes the approval path
    when services is installed: a full install writes it off, and `moxi services enable`
    asks the operator's approval before it turns it on. One with no switch has its own
    there: `moxi services enable` asks the operator's approval and then writes the unit
    itself, and the line names the operator's own run beside it, which an older services
    leaves as the only way. Without services, and for a write that would replace another
    program's file, the operator runs the units-only write at their own terminal."""
    from . import modules, units
    from .units import _turn_on

    module = change.module
    fix = units.write_fix(module, replace=replace)
    if change.switch is not None and modules.present(_turn_on.SERVICES):
        enable = (f"then `moxi services enable {change.unit}`, which asks the operator's "
                  "approval.")
        if replace:
            # A full install leaves another program's file in place; only the
            # units-only write replaces it, and only off.
            return (f"{change.unit} would run as changed. Run `moxi config set {module} "
                    f"{change.switch} false` and `{fix}`, which write it off, {enable}")
        return (f"{change.unit} would run as changed. Run `moxi install {module}`, which "
                f"writes it off, {enable}")
    if change.switch is None and not replace and modules.present(_turn_on.SERVICES):
        return (f"{change.unit} would run as changed. Run `moxi services enable "
                f"{change.unit}`, which asks the operator's approval and then writes it, "
                f"or ask the operator to run `{fix}` in their own terminal.")
    return (f"{change.unit} would run as changed; ask the operator to run `{fix}` in "
            "their own terminal.")


def _mark_person(change, digest: str) -> None:
    """Mark a yes to one of the unit questions when the install's person test holds."""
    from .units import _written

    if _install_person.person():
        try:
            _written.mark_person(change.module, change.name, digest)
        except _written.WriteRecordError as exc:
            say(f"{change.unit}: your yes is not recorded: {exc}", err=True)


def _ask(question: str, *, suggest_yes: bool = False) -> bool:
    """Ask `question` at a terminal. `y` or `yes` is yes; an empty answer is
    `suggest_yes`; anything else is no. With no terminal on standard input, or at its end,
    the answer is no. A terminal is one the person test counts (`moxi.terminal.keyboard`),
    so a person in a Git Bash window on Windows is asked, not taken to have said no."""
    from . import terminal

    stdin = sys.stdin
    if stdin is None or not (stdin.isatty() or terminal.keyboard(stdin)):
        return False
    try:
        answer = input(question)
    except EOFError:
        say("")
        return False
    answer = answer.strip().lower()
    return answer in ("y", "yes") or (suggest_yes and not answer)


def unanswered(module: str, found) -> list[str]:
    """`module`'s install choices (`found.questions`) that nobody has answered, in the
    order declared. A key is answered when `questions.json` records it without a settled
    value, when its value differs from the one the install settled (somebody edited the
    file), or when it has no record and the config file sets it. A config that won't load
    counts every key without a person's record."""
    from . import _questions, config

    if not found.questions:
        return []
    entries = _questions.entries(module)
    try:
        settings = config.load(module, config.schema_for(found))
    except config.ConfigError:
        settings = None
    left = []
    for key in found.questions:
        stood = _questions.settled_value(entries.get(key))
        if key in entries and stood is None:
            continue
        try:
            if settings is not None:
                if stood is None and settings.source(key) == "file":
                    continue
                if stood is not None and settings[key] is not stood:
                    continue
        except (KeyError, config.ConfigError):
            pass
        left.append(key)
    return left


def needs_absent(schema, key: str) -> bool:
    """Whether install choice `key`'s setting in `schema` (a `moxi.config.Schema`, or
    None) works only with a module (its `needs`) that isn't present here. Install leaves
    such a choice alone until that module is: it settles it then."""
    from . import modules

    spec = schema.keys.get(key) if schema is not None else None
    needs = getattr(spec, "needs", None)
    return bool(needs) and modules.load(needs).state != modules.PRESENT


def _describe(change) -> str:
    """`<doc>, every 5 minutes` or `<doc>, at 9:00 AM, 5:30 PM`, from a timer's entry: a
    time of day in the clock setting, in the machine's zone, which the text names when
    times are shown in another."""
    entry = change.entry
    doc = entry.get("doc") or change.name
    if "every" in entry:
        every = str(entry["every"])
        count, unit = int(every[:-1]), "hour" if every.endswith("h") else "minute"
        when = f"every {unit}" if count == 1 else f"every {count} {unit}s"
    else:
        from . import times

        when = "at " + ", ".join(times.time_of_day(at)
                                 for at in sorted(entry.get("at", ())))
        if not times.in_machine_zone():
            when += " machine time"
        days = entry.get("days")
        if days:
            when += " on " + ", ".join(days)
    return f"{doc}, {when}"  # noqa: MX7 -- when is shared-formatter output


def _take_out(stopped: list, applied) -> None:
    """Drop the entries of units an `ok` `Applied` removed, or disabled because their
    declaration turned `enabled = false`: the unit step has set their state. The record
    holds daemons only, so a timer's change never drops an entry, even a daemon's of the
    same name; a socket unit drops the entry of its own id, and so does a socket unit a
    daemon's set dropped, which has no file left to start."""
    gone_names: set[str] = set()
    gone_ids: set[str] = set()
    for result in applied:
        change = result.change
        if not result.ok:
            continue
        gone_ids |= {path.name for path in change.dropped}
        disabled = (change.action == "change" and not change.enabled
                    and change.enabled_before)
        if change.action != "remove" and not disabled:
            continue
        if change.kind == "socket":
            gone_ids |= {path.name for path in change.paths}
        elif change.kind == "daemon":
            gone_names.add(change.name)
    stopped[:] = [entry for entry in stopped
                 if entry.name not in gone_names
                 and not (entry.unit in gone_ids)]


def _gone_ids(module: str, applied) -> set[str]:
    """The backend ids of the daemons and sockets an `ok` `Applied` removed, or disabled
    because their declaration turned `enabled = false`, and the socket units a daemon's
    set dropped."""
    from .units import _backend

    try:
        impl = _backend.implementation()
    except NotImplementedError:
        return set()
    if impl is None:
        return set()
    gone: set[str] = set()
    for result in applied:
        change = result.change
        disabled = (change.action == "change" and not change.enabled
                    and change.enabled_before)
        if result.ok:
            gone |= {path.name for path in change.dropped}
        if not result.ok or (change.action != "remove" and not disabled):
            continue
        if change.kind == "socket":
            gone |= {path.name for path in change.paths}
        elif change.kind == "daemon":
            gone |= set(impl.ids(module, change.name, "daemon"))
    return gone


def _restart(step: Settle) -> tuple[int, list[str]]:
    """The `finally`: start the record again; print and record each start that failed.
    Returns how many started, and the lines of those that didn't."""
    if not step.stopped:
        return 0, []
    from . import doctor, units
    from .units._act import RESUME_KEY

    module = step.module
    try:
        acted = units.resume(step.stopped)
    except Exception as exc:  # resume catches each entry's error; this is a last guard
        acted = [units.Acted(module, entry.name, "start", ok=False,
                             lines=(f"{entry.unit}: {_one_line(exc)}",))
                 for entry in step.stopped]
    started, problems = 0, []
    for entry, result in zip(step.stopped, acted):
        if result.ok:
            started += 1
            continue
        lines = list(result.lines) or [f"{entry.unit}: not started"]
        by_hand = None
        if lines[-1].startswith("start it by hand: "):
            by_hand = lines.pop()[len("start it by hand: "):]
        detail = f"{module}: {'; '.join(lines)}"
        # The record's own `fix` holds the by-hand command, so its text doesn't repeat it.
        line = f"{detail}; start it by hand: {by_hand}" if by_hand else detail
        say(line, err=True)
        try:
            kind = "socket" if entry.backend == "systemd" and entry.unit.endswith(".socket") else "service"
            doctor.record(module, detail, key=RESUME_KEY.format(unit=entry.unit), fix=by_hand,
                          problem=f"Moxi could not restart the {module} {entry.name} {kind}")
        except (OSError, ValueError):
            pass
        problems.append(line)
    return started, problems


def _clear_resume_records(step: Settle) -> None:
    """The settle step ended clean: clear each `resume:<unit>` record of the module whose
    unit now runs (one `status` read shows it `active`), or that the unit step removed or
    disabled. A record whose unit is still down keeps its by-hand command, and when the
    `status` read fails only the removed and disabled units' records clear."""
    import json

    from . import doctor
    from .units._act import RESUME_KEY

    module = step.module
    prefix = RESUME_KEY.format(unit="")
    try:
        held = json.loads(doctor._path(module).read_bytes())
    except (OSError, ValueError):
        return
    if not isinstance(held, dict):
        return
    waiting = {key[len(prefix):] for key in held if str(key).startswith(prefix)}
    if not waiting:
        return
    clear = waiting & step.gone
    if waiting - clear:
        clear |= waiting & _running_ids(module)
    if not clear:
        return

    def drop(records: dict) -> dict:
        return {k: v for k, v in records.items()
                if not (str(k).startswith(prefix) and str(k)[len(prefix):] in clear)}

    try:
        doctor._change(module, drop)
    except (OSError, ValueError):
        pass


def _running_ids(module: str) -> set[str]:
    """The backend ids of the module's daemons and sockets that one `status` read shows
    `active`; empty when the read fails."""
    from . import units
    from .units import _backend

    try:
        impl = _backend.implementation()
        states = units.status([module])
        sockets = {} if impl is None else {ref.name: ref.ids for ref in impl.marked(module)
                                           if ref.kind == "socket"}
    except Exception:  # noqa: BLE001 - a failed read clears nothing
        return set()
    if impl is None:
        return set()
    out: set[str] = set()
    for state in states:
        if state.module != module or state.state != "active":
            continue
        if state.kind == "daemon":
            # A daemon's own id is its last.
            out.add(impl.ids(module, state.name, "daemon")[-1])
        elif state.kind == "socket":
            # An active socket state means every unit of its set is active.
            out |= set(sockets.get(state.name, ()))
    return out


def _later_steps(step: Settle) -> int:
    """Steps 4 and 5, after the `finally`: skills, then every `moxi.installs` listener. Each runs even when an earlier one failed. Returns 0, 1
    when one failed, or `INTERRUPTED`: a signal here raises at once outside a held span,
    as in steps 1 to 3, and there is no stopped unit left to start again."""
    module = step.module
    try:
        try:
            _state.raising = True
            ok = _noted(step, "a skill was not placed", ok=_skills(step))
            ok = _noted(step, "a module that listens for installs failed",
                        ok=_listeners(step)) and ok
        finally:
            _state.raising = False
    except Interrupted:
        say(f"{module}: interrupted; no later step ran", err=True)
        return INTERRUPTED
    except Exception as exc:
        say(f"{module}: the settle step failed: {_one_line(exc)}", err=True)
        return 1
    if _state.request is not None:
        say(f"{module}: interrupted; no later step ran", err=True)
        return INTERRUPTED
    return 0 if ok else 1


def _skills(step: Settle) -> bool:
    """Step 4: the module's skills (`SKILLS`, one subfolder per skill), placed by the
    placer (`moxi.place`) for each harness in `skills.harnesses`, with the module as
    owner. The placer is called in this process, where its lock yields on the install's
    claim; a `moxi` command started from here would wait for that lock instead.

    The step manages only the placements it makes: those whose source lies in the
    module's own package (`moxi.place.from_package`). The owner's other placements (one
    another module handed it, a project's skill it placed for a user) are left exactly as
    they are: the plan treats `items` as the owner's whole set, so their `remove` steps
    are dropped before `apply`. A placement made with `dest` is never this step's, even
    when its source lies in the package: a module's `SETUP` that places a copy of a
    folder of its own (`moxi.place.Item(..., dest=...)`) keeps it through this step and
    every later one, and only its `TEARDOWN` and the uninstall's placement step remove
    it. When the module has none of its own placements (none
    placed, and none handed over unless seeded), only `--skills` places them
    (`skills_wanted`); nothing is asked. When it has some, the plan updates, adds and
    removes them as the package's `SKILLS` say now, so a module that drops a skill, or
    `SKILLS` altogether, has it removed. One handed to another owner is skipped while any other owner places it; once none does, the
    skill is placed again. A seeded hand-over (`moxi.place.adopt(...,
    seeded=True)`) is the user's choice for that one skill and never stands in for
    `--skills` here: it is skipped while it stands, and counts as none of the module's
    own, so with only seeded hand-overs the rest wait for the flag; once it has lapsed,
    its skill waits like any other. A name in
    `skills.harnesses` whose harness row is skipped or missing still makes its items:
    the placer refuses each (cause `harness`) with a line and keeps what was placed
    there, so a broken row never removes skills and never fails the step (the doctor
    warns about it); a name taken out of the setting removes them. `apply` runs in a
    held span. Returns False when the skills can't be read or a placement was refused
    for another cause or failed, or when a skill's folder name is not a skill name
    (`moxi.names.is_skill_name`): that skill alone is not placed, and its line says so."""
    from . import place

    module, found = step.module, step.found
    try:
        record = place._read_ledger().get(module, {})
        handed = record.get("handed", {})
        # Placed with `dest`: by the module's `SETUP` or another caller, never by this
        # step, which makes no such item. Left to whoever made it (see above).
        by_dest = {key for key, entry in record.get("placed", {}).items()
                   if isinstance(entry, dict) and entry.get("dest")}
        placed = [p for p in place.status(module) if str(p.path) not in by_dest]
        if found.skills is None and not placed:
            return True
        skills, source = _skill_dirs(found)
        if skills is None:
            say(f"{module}: skills not placed: {source}", err=True)
            return False
        misnamed = _misnamed(module, skills)
        skills = [name for name in skills if name not in misnamed]
        # Every name, with a row or not: see above.
        harnesses = list(dict.fromkeys(place._core_settings()["skills.harnesses"]))
        items = [place.Item(source / name, harness, name)
                 for name in skills for harness in harnesses]
        planned = place.plan(module, items)
    except Exception as exc:  # noqa: BLE001 - a broken core config or ledger
        say(f"{module}: skills not placed: {_one_line(exc)}", err=True)
        return False
    # After the items' own steps: their steps in other listed accounts' folders, then
    # the removals.
    more = [s for s in planned[len(items):] if s.action != "remove"]
    removals = [s for s in planned[len(items):]
                if s.action == "remove" and place.from_package(found, s.item.source)
                and str(s.target) not in by_dest]
    steps = planned[:len(items)] + more + removals
    held_now = {str(p.path) for p in placed}
    labels = {(p.harness, p.kind, p.name) for p in placed}
    # A hand-over counts as the module's own only when it was not seeded, whether it
    # stands or has lapsed: the flag is read, never membership of `handed` alone.
    given = {key for key, entry in handed.items()
             if not (isinstance(entry, dict) and entry.get("seeded"))}
    own = bool(removals) or any(
        str(s.target) in held_now or str(s.target) in given
        or (s.cause == "harness" and (s.item.harness, s.item.kind, s.item.name) in labels)
        for s in steps)
    # Nothing would be placed where every target is skipped as handed over (a standing
    # seeded hand-over, when nothing is the module's).
    wanted = any(s.action != "skip" for s in steps[:len(items)])
    if not own and (not wanted or not skills_wanted(step)):
        return not misnamed
    # Asked only about moving a file of the person's aside, which `--replace` alone does.
    asks = step.replace and any(s.action == "refuse" and s.cause in place._OCCUPANTS
                                for s in steps)
    person = asks and _install_person.person()
    with held():
        done = place.apply(steps, replace=step.replace, accept_diff=step.accept_diff,
                           ask=_ask if person else None,
                           say=lambda line: say(f"{module}: {line}"))
    return _skills_report(module, steps, done, replace=step.replace) and not misnamed


def _misnamed(module: str, skills: list[str]) -> set[str]:
    """The skills in `skills` whose folder name is not a skill name, each said in one
    line. They are not placed and make no item, so a placement of one an earlier install
    made is removed as that of a dropped skill is, and the step fails. Only the folder
    name is read: the contract check holds a skill's `SKILL.md` before release."""
    from . import names

    misnamed = set()
    for name in skills:
        try:
            names.check_skill_name(name)
        except ValueError as exc:
            say(f"{module}: skill {name} not placed: {exc}", err=True)
            misnamed.add(name)
    return misnamed


def _skill_dirs(found) -> tuple[list[str] | None, object]:
    """The skill names in `found`'s `SKILLS` folder (its subfolders `moxi.names.
    is_skill_dir` counts, sorted) and the folder, read through
    `importlib.resources`; or None and the line that says why they can't be read. A
    package not on disk (in a zip, say) is refused, since a harness reads a skill from a
    folder."""
    import importlib.resources
    from pathlib import Path

    from . import names

    if found.skills is None:
        return [], None
    try:
        skill_dir = importlib.resources.files(found.package).joinpath(found.skills)
    except (ImportError, TypeError, ValueError) as exc:
        return None, f"package {found.package} can't be read ({_one_line(exc)})"
    if not isinstance(skill_dir, Path):
        return None, (f"package {found.package} is not a folder on disk, so its skills "
                      f"can't be placed")
    try:
        skills = sorted(entry.name for entry in skill_dir.iterdir()
                        if names.is_skill_dir(entry.name) and entry.is_dir())
    except OSError as exc:
        return None, f"SKILLS folder {skill_dir} can't be read ({exc.strerror or exc})"
    return skills, skill_dir


def _skills_report(module: str, steps, done, *, replace: bool) -> bool:
    """One line per placement the plan added, updated or removed; True when every step
    went through (a skip counts, and so does a refusal for a broken harness row, which
    `apply` said), False on another refusal `replace` didn't place over or a step
    `apply` couldn't carry out (it said why)."""
    from . import place

    left = {str(p.path) for p in done}
    still = {str(p.path) for p in place.status(module)}
    ok = True
    for s in steps:
        item, target = s.item, str(s.target)
        if s.action == "remove":
            if target in still:
                ok = False
            else:
                say(f"{module}: removed skill {item.name} for {item.harness} ({target})")
        elif s.action in ("add", "update") or (
                s.action == "refuse" and replace and s.cause in place._OCCUPANTS):
            if target in left:
                verb = "updated" if s.action == "update" else "placed"
                say(f"{module}: {verb} skill {item.name} for {item.harness} ({target})")
            else:
                ok = False
        elif s.action == "refuse" and s.cause != "harness":
            ok = False
        elif s.action == "keep" and target not in left:
            ok = False
    return ok


def skills_wanted(step: Settle) -> bool:
    """Whether to place the module's skills when the ledger holds none of its placements:
    only when the install was given `--skills`. The list the install ends with says how to
    place them later."""
    return bool(step.skills)


#: The entry-point group of the install listeners.
INSTALLS = "moxi.installs"


def _listeners(step: Settle) -> bool:
    """Step 5: every `moxi.installs` listener's `on_install(module, found)`, the
    module's own included, in the group's order. One that fails (it can't be loaded,
    lacks `on_install`, or raises) is printed and the rest still run; the step then
    exits 1. The stop request is checked as each returns."""
    from . import modules

    module, ok = step.module, True
    for ext in modules.extensions(INSTALLS):
        try:
            fn = getattr(ext.load(), "on_install")
            fn(module, step.found)
        except Interrupted:
            raise
        except (Exception, SystemExit) as exc:
            check()
            reason = (exc.reason if isinstance(exc, modules.ExtensionError)
                      else _one_line(exc))
            say(f"{module}: the moxi.installs listener {ext.name} failed: {reason}",
                err=True)
            ok = False
            continue
        check()
    return ok


# -- the setup alone --------------------------------------------------------------------------

def setup_only(module: str) -> int:
    """Run `module`'s `SETUP` in this process and record it, as step 2 of the settle step
    does, on the module as it is installed here; then its current units the supervisor
    has not loaded are loaded again (`_load_current`); nothing else of the settle step
    runs. Returns 0 when it ran, and when the module declares no `SETUP`, which is said
    and records nothing; 1 when the module isn't present or `SETUP` failed, its record
    untouched, or a unit failed to load; `INTERRUPTED` on a stop request."""
    from . import modules

    found = modules.load(module)
    if found.state != modules.PRESENT:
        say(f"setup {module}: not run, the module is {found.state}"
            + (f": {found.reason}" if found.reason else ""), err=True)
        return 1
    _record_keys(module, found)
    if not found.setup:
        say(f"setup {module}: the module declares no SETUP; nothing ran and nothing was "
            f"recorded")
    step = Settle(module, found, again=setup_command(module))
    ok = False
    try:
        try:
            _state.raising = True
            ok = (_setup(step) if found.setup else True) and _load_current(module)
        except Interrupted:
            pass
        except Exception as exc:
            _state.raising = False
            say(f"setup {module}: failed ({_one_line(exc)})", err=True)
        finally:
            _state.raising = False
    except Interrupted:  # a signal in an except clause above
        pass
    if _state.request is not None:
        say(f"setup {module}: interrupted", err=True)
        return INTERRUPTED
    return 0 if ok else 1


# -- the units alone --------------------------------------------------------------------------

def units_only(module: str, *, replace: bool = False) -> int:
    """Run `module`'s unit step alone in this process (step 3 of the settle step, its
    timers decided by `_decide`), on the module as it is installed here; nothing else of
    the settle step runs. Returns 0; 1 when the module isn't present, a unit failed or a
    switch can't be read; `moxi.exit.REFUSED` when it held a timer for the person at the
    keyboard; `INTERRUPTED` on a stop request."""
    from . import modules
    from .exit import REFUSED

    found = modules.load(module)
    if found.state != modules.PRESENT:
        say(f"{module}: units not written, the module is {found.state}"
            + (f": {found.reason}" if found.reason else ""), err=True)
        return 1
    step = Settle(module, found, replace=replace, units_only=True)
    ok = False
    try:
        try:
            _state.raising = True
            ok = _units(step)
        except Interrupted:
            pass
        except Exception as exc:
            _state.raising = False
            say(f"{module}: the unit step failed: {_one_line(exc)}", err=True)
        finally:
            _state.raising = False
    except Interrupted:  # a signal in an except clause above
        pass
    if _state.request is not None:
        say(f"{module}: interrupted in its unit step", err=True)
        return INTERRUPTED
    if not ok:
        return 1
    _clear_resume_records(step)
    return REFUSED if step.waiting else 0


# -- the teardown ----------------------------------------------------------------------------

def teardown(module: str) -> int:
    """Run `module`'s `TEARDOWN` in this process. 0 when it accepts (or there is none), 3
    when it raises `moxi.modules.Refused`, `NOT_RUN` when its target can't be loaded, 1 on
    any other failure, `INTERRUPTED` on a stop request: an interrupt abandons it at once,
    as a failed one, and its own `finally` blocks run as `Interrupted` passes through them.
    A failure's text is the module's own: a returned text is said as it is."""
    from . import modules

    found = modules.load(module)
    if found.state != modules.PRESENT:
        say(f"{module} is {found.state}, so it has no teardown to run")
        return 0
    if not found.teardown:
        return 0
    code = 1
    try:
        try:
            _state.raising = True
            try:
                fn = _target(found.teardown)
            except modules.Refused:
                raise
            except Exception as exc:
                fn = None
                _state.raising = False
                say(f"teardown {module}: {found.teardown} can't be loaded "
                    f"({_one_line(exc)})", err=True)
                code = NOT_RUN
            if fn is not None:
                try:
                    result = fn()
                except SystemExit as exc:
                    result = exc.code
                check()
                code = 1 if _exit_code(result) else 0
                if code and isinstance(result, str):
                    say(result, err=True)
                elif code:
                    say(f"teardown {module}: failed (exit {result})", err=True)
        except modules.Refused as exc:
            say(f"{module}: {exc.reason}", err=True)
            code = 3
        except Exception as exc:
            _state.raising = False
            say(f"teardown {module}: failed ({_one_line(exc)})", err=True)
            code = 1
    except Interrupted:
        code = INTERRUPTED
    finally:
        _state.raising = False
    if _state.request is not None:
        say(f"teardown {module}: interrupted", err=True)
        return INTERRUPTED
    return code


# -- the child's entry --------------------------------------------------------------------------

def _call(target: str):
    return _target(target)()


def _target(target: str):
    """The callable a `"pkg.mod:fn"` target names, imported."""
    import importlib

    module_name, _, attr = target.partition(":")
    fn = importlib.import_module(module_name)
    for part in attr.split("."):
        fn = getattr(fn, part)
    return fn


def _exit_code(result) -> int:
    """A target's result as an exit code: an int is one (a bool is not), a text is 1,
    anything else 0."""
    if isinstance(result, int) and not isinstance(result, bool):
        return result
    return 1 if isinstance(result, str) else 0


def _one_line(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return f"{type(exc).__name__}: {text[0]}" if text else type(exc).__name__


def _parse(argv: list[str]):
    import argparse

    from .units import UNITS_ONLY

    parser = argparse.ArgumentParser(prog="python -m moxi._settle")
    parser.add_argument("module")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--accept-diff", action="store_true")
    parser.add_argument("--teardown", action="store_true")
    parser.add_argument(SETUP_ONLY, dest="setup_only", action="store_true")
    parser.add_argument(UNITS_ONLY, dest="units_only", action="store_true")
    answer = parser.add_mutually_exclusive_group()
    answer.add_argument("--skills", dest="skills", action="store_true", default=None)
    answer.add_argument("--no-skills", dest="skills", action="store_false")
    parser.add_argument("--set", dest="values", action="append", default=[],
                        type=lambda text: tuple(text.split("=", 1)))
    return parser.parse_args(argv)


def main(argv: list[str] | None = None,
         before: Callable[[], object] | None = None) -> int:
    """The child: adopt the parent's claim, with its answer on whether a person typed the
    install (`moxi._install_person`), take the signals, then run the step. `before`
    runs after the handlers are in place and before the step (tests)."""
    from . import files, paths

    handed = files._claim_handed()
    claimed = files.adopt_core_claim(paths.core_lock())
    _install_person.take(claimed=claimed)
    if handed and not claimed:
        say("the install's lock claim did not check; nothing done", err=True)
        return 1
    guard_streams()
    install_handlers()
    args = _parse(sys.argv[1:] if argv is None else argv)
    if before is not None:
        before()
    try:
        if args.teardown:
            return teardown(args.module)
        if args.setup_only:
            return setup_only(args.module)
        if args.units_only:
            return units_only(args.module, replace=args.replace)
        return settle(args.module, replace=args.replace, accept_diff=args.accept_diff,
                      install_skills=args.skills, values=args.values)
    finally:
        _ignore_signals()


def _ignore_signals() -> None:
    """Ignore `signals()` from here to the process's end: the child's last act, once its
    exit code is decided, so a late copy of a signal it already counted can't kill it as
    the interpreter shuts down."""
    for signum in signals():
        signal.signal(signum, signal.SIG_IGN)


if __name__ == "__main__":
    sys.exit(main())
