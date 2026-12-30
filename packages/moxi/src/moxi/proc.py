"""Starting and watching other processes the same way on Linux, macOS and Windows.

- `run` runs a command to its end with a deadline. Its stdin is closed or fed (secrets
  travel on stdin, never in argv or the environment), its output is captured, left alone
  or written to a file, and on timeout the whole tree it started is killed, not only the
  first process (with `end_tree=True`, what it left running is ended once it exits too;
  with `leader_grace_s`, the first process is asked alone before the rest, on POSIX).
  With `no_window=True` it opens no console window on Windows.
  With `leave_tree=True`, stdin is closed, output goes to temporary files, and a timeout
  or interrupt ends only the first process while everything it started is left alone.
  A caller may tag the run, hear its first process once it starts, and have everything
  the run started ended on every end, not only a timeout, and stop it from outside
  (`Stop`): the run alone then decides whether it had finished or was stopped, and says
  what of it still lives. With `terminal=True` the
  command runs on a pseudo-terminal of its own instead (a pseudo-console on Windows),
  only what a `keys` callback gives is written to its input, and `run` returns a
  `TerminalRun`: the exit code,
  the output as plain text, and whether it ended by itself, by a `watch` callback or at
  the deadline (`ENDED_EXIT`, `ENDED_WATCH`, `ENDED_DEADLINE`). `terminal_here` says
  whether this system can open one (`NoTerminal` where it can't), and `plain_text`
  makes plain text of what a terminal was sent.
- `Handle` names one process by a system handle taken on it, so a reused pid can
  never stand in for it: it waits on the process, says whether it has ended, and ends it.
- `tie` starts a child with whatever `Popen` options the caller needs and ties it to
  the caller's life, with the same watchdog (POSIX) or kill-on-close job (Windows)
  `spawn(lifeline="watch")` uses; on Windows the child is in the job before it runs.
- `spawn` starts a long-lived child that cannot outlive its parent: it holds a lifeline,
  a pipe the parent keeps open, and the child ends when the parent goes. With
  `detached=True` it starts a child that is meant to outlive it, logging to a file.
- `exec_env` gives a process about to exec into a program the same `"fd"` lifeline,
  for a parent that becomes its child rather than spawning one.
- `lifeline` is what a Moxi child started with `lifeline="fd"` (or a plain stdin
  lifeline) calls to stop when its parent goes, and `lifeline_kind` tells such a child
  which lifeline it holds, without reading stdin.
- `identity` and `alive` name a process by its pid and start time, so a pid the system
  has given to another process since never matches. `children` lists the live direct
  children of the process such an identity names, and `end_tree` ends that process and
  every descendant, TERM first, then KILL.
- `process_env` reads another process's environment, where the system lets one: on
  Linux and macOS as it was started, on Windows as it is now. `cmdline` reads its
  command line.
- `lower_priority` lowers the calling process's priority, and with it that of every
  process it starts afterwards, for work that should give way to what the person does.
- `status` says how a detached child this process started ended.
- `parent` reads another process's parent pid, with the standard library only.
- `run` and `spawn` take `cap=`, a memory cap (`Cap`) or its plan (`CapPlan`): the
  command starts under it, in a systemd scope, a Windows job or a watch (`cap_plan`
  picks which), bound to this process so it ends when this process ends. `capped_argv`
  is that command line for a caller that execs into it, `capped_here` says what cap can
  end this process, `cap_policy` reads the core's `memory_cap.*` settings, and `reap`
  ends every Moxi scope whose waiter is gone. `suggested_cap` gives the memory limit to
  suggest for one agent session on this machine (`SuggestedCap`), or says that none can
  be made here. These come from `moxi._cap` and `moxi._reap`, loaded at first use.
- `memory_kills` lists the processes the kernel ended for memory in one scope since a
  time, each (`MemoryKill`) with its pid, name, time and whether the scope's own limit,
  another group's or the whole machine did it; its answer (`MemoryKills`) also says
  whether systemd-oomd ended the unit, and whether the system's log could be read: on
  macOS and Windows it says there is no such log. `KillLog` holds the calls it makes.
  These come from `moxi._kills`, loaded at first use.

psutil is imported only inside the functions that use it, so importing this module is
cheap.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from . import _mark

_WINDOWS = sys.platform == "win32"

#: Windows' `CREATE_SUSPENDED`: the child's first thread waits until it is resumed.
_CREATE_SUSPENDED = 0x00000004
#: The variable that names a child's lifeline: `0` for stdin (`lifeline="stdin"`), else
#: the read end of the pipe `lifeline="fd"` passes, a file descriptor on POSIX and a
#: handle on Windows. Only this module reads it; a child asks `lifeline_kind()`.
LIFELINE_ENV = "MOXI_LIFELINE_FD"
#: The variable `run(..., tag=...)` puts in the command's environment, holding the tag, so
#: every process that inherits the environment carries it.
RUN_TAG_ENV = "MOXI_RUN_TAG"
#: How long a timed-out `run` waits between its first signal and SIGKILL (POSIX) unless
#: told otherwise, and the watchdog between the two when a lifeline closes; on Windows,
#: how long a run with `end_leftovers` waits for its terminated job to empty.
KILL_GRACE = 2.0
# How often, in seconds, a run with `end_leftovers` reads whether its terminated Windows
# job is empty yet.
_JOB_POLL_S = 0.01
# How often, in seconds, a run with a `stop` reads whether it was asked to stop.
_STOP_POLL_S = 0.05
#: How long `lifeline`'s default stop waits after interrupting the main thread before it
#: ends the process.
EXIT_GRACE = 5.0
# How far apart, in seconds, two reads of one process's start time may be for `alive`
# to take them as one process. A pid is not given to another process within a second.
_START_TOLERANCE = 1.0
#: How long `spawn(..., lifeline="watch")` waits for its watchdog to say it is watching.
WATCH_START = 10.0
# How often a `Handle` that holds no system handle reads whether its process is there.
_HANDLE_POLL = 0.05
#: The lifeline kinds `spawn` takes.
LIFELINES = ("stdin", "fd", "watch")
#: How long `spawn(..., cap=)` waits for its command to start under the cap, in seconds.
CAP_START_S = 30.0
# The nice value `lower_priority` gives this process on Linux and macOS.
_LOWERED_NICE = 10
# The most of each output stream `run(..., leave_tree=True)` returns.
_LEAVE_TREE_OUTPUT_LIMIT_BYTES = 1 << 20

Argv = Sequence[str | os.PathLike]

#: The last `KeyboardInterrupt` that ended a `run`, as {"argv", "pid", "at"} (the
#: child's pid and a `time.monotonic` reading), or None when no run has been
#: interrupted. A caller that catches the interrupt reads it to say which run
#: was under way; the interrupt itself is always raised on.
_LAST_INTERRUPT: dict | None = None


def last_interrupt() -> dict | None:
    """The record `run` kept of the last interrupt that ended one of its waits."""
    return _LAST_INTERRUPT


# -- run ---------------------------------------------------------------------------------

#: How a terminal run ended (`TerminalRun.ended`): its first process exited by itself,
#: `watch` said to end it, or the deadline passed.
ENDED_EXIT = "exit"
ENDED_WATCH = "watch"
ENDED_DEADLINE = "deadline"


@dataclass(frozen=True)
class TerminalRun:
    """What `run(..., terminal=True)` gives back.

    `code` is the first process's exit code. When `run` ended it (`ended` is
    `ENDED_WATCH` or `ENDED_DEADLINE`) it is what that end left: on POSIX the negative
    number of the signal that ended it, as `Popen.returncode` has (`-15` for SIGTERM), or
    the code it exited with on that signal; on Windows 1, the code terminating the job
    gives. So read `ended` before `code`. `output` is the plain text of all the terminal
    showed (`plain_text`), `ended` is `ENDED_EXIT`, `ENDED_WATCH` or `ENDED_DEADLINE`, and
    `elapsed_s` the seconds the run took."""

    code: int
    output: str
    ended: str
    elapsed_s: float


class NoTerminal(OSError):
    """`run(..., terminal=True)` on a system that can't open a private terminal: a
    Windows with no pseudo-console. `terminal_here()` says so beforehand."""


def terminal_here() -> str | None:
    """None when this system can open the private terminal `run(..., terminal=True)` runs
    on; else one line saying why not, for the doctor."""
    from . import _pty

    return _pty.here()


def plain_text(data: bytes | str) -> str:
    """The plain text of what a terminal was sent: escape sequences removed (an OSC 8
    hyperlink's whole, so its visible text stays), carriage returns resolved per line
    (what follows one overwrites the line from column 0, so `\\r\\n` is `\\n`), and the
    cursor moves and erases a terminal renders with applied to the text. Bytes are read
    as UTF-8, an undecodable byte as U+FFFD. `moxi._pty.Screen` makes the same text from
    pieces, as `run(..., terminal=True)` reads them."""
    from . import _pty

    return _pty.plain_text(data)


def run(argv: Argv, *, timeout_s: float, stdin_data: bytes | str | None = None,
        env: Mapping[str, str] | None = None, cwd: str | os.PathLike | None = None,
        capture: bool = True, output: str | os.PathLike | None = None,
        first_signal: str = "SIGTERM", grace_s: float | None = None,
        leader_grace_s: float | None = None,
        end_tree: bool = False, leave_tree: bool = False, tag: str | None = None,
        on_start: Callable[[ProcId], None] | None = None,
        end_leftovers: bool = False, cap=None, no_window: bool = False,
        terminal: bool = False,
        watch: Callable[[str], bool] | None = None,
        keys: Callable[[str], bytes | str | None] | None = None,
        stop: Stop | None = None
        ) -> subprocess.CompletedProcess | TerminalRun:
    """Run `argv` to its end, or kill everything it started once `timeout_s` seconds pass.

    stdin is closed (`/dev/null`), or a pipe fed `stdin_data` and then closed. A str is
    written as UTF-8 with the newlines it contains, not the platform's line ending. With `capture`
    stdout and stderr are collected; without it they are this process's own. Output is
    `str` when `stdin_data` is a `str` and `bytes` otherwise. With `output`, a file path,
    stdout and stderr both go straight to that file instead, whatever `capture` says, so
    nothing of a long run's output is held in memory: the file is created 0600 with its
    folder, or appended to when it is there, and the result's stdout and stderr are None,
    as is what a timeout carries. `env` is the child's whole
    environment, used as given (None: this process's), less `MOXI_LIFELINE_FD`: the child
    holds no lifeline, so it must not see a value meant for this process, whether it came
    from this process's environment or from `env`. The start mark, `MOXI_STARTED_BY`, is
    added when `env` lacks it, so a child given an environment built from scratch is still
    known as one Moxi started. The exit status is not checked.

    POSIX: the child starts in a new session, so it and everything it starts form one
    process group; on timeout the group gets SIGTERM and, two seconds later, SIGKILL
    for any member still running, whether or not the first child has ended by then.
    `first_signal` names another signal to send first (`"SIGINT"`, which test runners
    stop cleanly on), and `grace_s` another wait than `KILL_GRACE` before the SIGKILL.
    Windows: the child starts suspended in a new process group, is put in a Job Object
    and only then runs, so everything it starts is in the job too; on timeout the job is
    terminated, which ends the whole tree.

    With `leader_grace_s`, a timeout on POSIX sends `first_signal` to the first child
    alone, then gives it and the rest of its group up to that many seconds to end by
    themselves. `run` raises as soon as the group is empty; only when a member still runs
    after `leader_grace_s` does the group get `first_signal`, `grace_s` and SIGKILL as
    above. It is for a child whose helper has work left once the child ends: an ssh with
    a ProxyCommand, which still has to carry ssh's goodbye. On Windows it changes
    nothing. `terminal`, `leave_tree` and `end_leftovers` end a run by rules of their
    own, so `leader_grace_s` with any of them raises `ValueError`.

    With `end_tree`, whatever the child left running is ended once it exits too, so
    nothing it started outlives the run: POSIX: its process group gets SIGKILL; Windows:
    its job is terminated. A process that left the group (POSIX) still escapes.

    With `leave_tree`, stdin is closed and stdout and stderr go to separate unnamed
    temporary files. `run` waits only for the first process, then returns at most the
    first 1 MiB of each stream; another process that inherited either file cannot hold
    the wait open. A timeout sends `first_signal` to the first process only on POSIX,
    waits `grace_s` (`KILL_GRACE` when None), then sends SIGKILL if it is still running.
    On Windows it terminates that process only. An interrupt ends that process at once.
    Whatever the command started is always left alone, including after a normal exit.
    The process still starts in a new session on POSIX. On Windows it starts with
    `CREATE_NEW_PROCESS_GROUP` and `CREATE_NO_WINDOW`, and makes no Job Object.
    `leave_tree` takes no `stdin_data`,
    `capture=False`, `output`, `end_tree`, `end_leftovers`, `cap` or `terminal`.

    With `no_window`, the child gets a console with no window on Windows
    (`CREATE_NO_WINDOW`); without it, a console program started by a process that has no
    console opens a console window of its own. What the child starts shares that console,
    so a question one of them asks there is never seen. Elsewhere it does nothing, and it
    changes nothing for a `leave_tree` run, which never has a window, or a `terminal` one.

    On timeout `subprocess.TimeoutExpired` is raised, carrying what was captured. Any
    other exception while a usual run waits (an interrupt) kills the tree at once and
    is raised; a leave-tree run ends only the first process, as above.

    Three options, each off unless given, name and end the run as a whole:

    - `tag`: put in the child's environment as `MOXI_RUN_TAG` (`RUN_TAG_ENV`), replacing
      any value there, so every process that inherits the environment carries it, one
      that left the process group included. A process started with an environment built
      from scratch doesn't.
    - `on_start`: called with the first process as a `ProcId` once it has started (on
      Windows, once it is in its job), before the wait. One that raises ends the run as
      an interrupt does, and its exception is raised.
    - `end_leftovers=True`: before `run` returns or raises, everything the run started
      is ended. POSIX: once the first process has ended, every member of its process
      group and every process carrying `tag` that still runs gets `first_signal`, then up
      to `grace_s`, then SIGKILL (`moxi._watch.end`); `run` returns once none is left,
      and when none is, as is usual, this costs one look. A timeout does the same, and so
      does an interrupt, in place of the SIGKILL at once; a second interrupt during the
      grace sends SIGKILL at once. Windows: the job is made kill-on-close, so the tree
      also ends when this process dies, and it is terminated on every end; terminating
      only starts its processes' ending, so `run` then waits up to `grace_s`
      (`KILL_GRACE` when None) for the job to hold no running process, and returns once
      none is left; when none is, as is usual, this costs one look. A job still holding
      processes when the grace passes is logged as a warning with their count, and
      `run` returns or raises as it would have.

    `stop`, a `Stop`, lets another thread ask the run to stop (`Stop.ask`), and the run
    alone acts on it, so only it sends a signal, and only while its first process is
    not yet reaped, to what it started: no number that may name another process by then.
    It reads the ask at most `_STOP_POLL_S` seconds apart while it waits. At each read,
    under the `Stop`'s lock, it decides once: a first process that has ended by then has
    finished, and the run goes on as without a stop, whatever was asked; one still
    running is stopped, ended as a timeout ends it (with `end_leftovers`, the first
    signal reaches every member of its group and every process carrying `tag` at once),
    and `Stopped` is raised. Once `run` has returned or raised, no signal goes out for the
    stop any more. `Stop.stopped` says which it was, and `Stop.left` what of the run
    still lives, read from what the run has seen of it (on Windows from its job, which
    the `Stop` keeps open until `Stop.close`), so a caller can wait until nothing does.
    Without `stop`, nothing changes. It takes no `terminal` or `leave_tree`.

    `cap`, a `Cap` or a `CapPlan`, starts the command under that memory cap, and changes
    nothing else `run` does. The backend comes from `cap_plan` (a `CapPlan` names its own):

    - a systemd scope: `argv` runs inside `systemd-run --user --scope` and the binder,
      each of which execs, so the first process `on_start` hears and the group a timeout
      signals are the command's own. Before it starts, every Moxi scope whose waiter is
      gone is ended (`reap`), and a cap in the `tests` group sets that group's figure
      (`memory_cap.tests_max_mib`). With `Cap.waiter` the scope ends when this process
      ends, by any death.
    - a watch: `argv` runs under `moxi.capwatch`, which execs it and ends its tree past
      the cap or when this process is gone.
    - a Windows job: the run's job (made whatever `end_leftovers` says) is kill-on-close
      and, for a run or a job cap with a MemoryMax, limited to `max_mib`; past it the
      whole job is ended. So a capped run's leftovers end when `run` returns.

    A cap that can't be made raises `CapError` (an `OSError`) and runs nothing of the
    command: no backend for its kind here, a group figure that can't be set, or a scope
    or watch that ended before the command started (systemd-run's message is in the
    error when output is captured).

    With `terminal=True` the command runs on a terminal of its own and `run` returns a
    `TerminalRun`, at the deadline too, never raising `subprocess.TimeoutExpired`:

    - Its stdin, stdout and stderr are one new pseudo-terminal of 120 columns and 40
      rows, opened for this run and closed after it. POSIX: the standard library's pty;
      the child leads a new session with that terminal as its controlling one. Windows: a
      pseudo-console (`CreatePseudoConsole`, through `moxi._win.PseudoConsole`), the
      child started suspended and put in the run's Job Object before it runs, as above;
      a Windows with none raises `NoTerminal`, which `terminal_here()` says beforehand.
    - `watch`, when given, is called with the plain text read so far while the first
      process runs: after each read, and after each 0.25 s with nothing read, so it is
      called on a still screen too. When it returns true the run is ended at once, as at
      the deadline, and `ended` is `ENDED_WATCH`. What the command writes after that
      moment is not waited for: a watch that matches part of a line the command writes
      in two pieces may end it before the rest is written. One that raises ends the run
      as an interrupt does, and its exception is raised. What is read once the first
      process has exited is not shown to it.
    - `keys`, when given, is called with the same plain text at the same times, after
      `watch` (not once `watch` has said to end the run). What it returns, bytes or text
      (written as UTF-8; None or empty is nothing), is typed into the terminal's input,
      as keys: `\r` is Enter, `\x1b` Esc, `\x03` Ctrl+C. The write never holds the run:
      POSIX writes the terminal non-blocking, as much as it takes at once and the rest as
      it drains; Windows writes the pseudo-console's input from a thread of its own that
      the run doesn't wait on. Nothing is written at or after the deadline; what is still
      unwritten when the run ends is dropped, and so is a write the closed terminal
      refuses, the run then ending by exit or deadline as before. A `keys` that raises,
      or returns something else, ends the run as a raising `watch` does.
    - Without `keys` nothing is ever written to the terminal's input. A child that asks
      the terminal something (a cursor position report, its device attributes) gets no
      answer from this side, and one that waits for it, or for a key nothing types, ends
      at the deadline.
    - The deadline and `watch` end the tree as a timeout does above (POSIX: the group
      gets `first_signal`, up to `grace_s` while the terminal is still read, then
      SIGKILL; Windows: the job is terminated). When the first process exits by itself,
      what it left in its group (POSIX) or job (Windows) is ended at once, as `end_tree`
      does, whatever `end_tree` says, and what the terminal still holds is read.
    - `env`, `cwd`, `tag`, `on_start` and `end_leftovers` work as above. `stdin_data`,
      `capture=False`, `output` and `cap` raise `ValueError`, and so do `watch` and `keys`
      without `terminal=True`.
    """
    if leader_grace_s is not None:
        for refused, given in (("terminal=True", terminal), ("leave_tree=True", leave_tree),
                               ("end_leftovers=True", end_leftovers)):
            if given:
                raise ValueError(f"run(..., leader_grace_s=...) takes no {refused}: such a "
                                 "run is ended by rules of its own")
    if stop is not None and (terminal or leave_tree):
        raise ValueError("run(..., stop=...) takes no terminal or leave_tree: such a run "
                         "is ended by rules of its own")
    if leave_tree and terminal:
        raise ValueError("run(..., leave_tree=True) takes no terminal: it waits on the "
                         "command's own process and captures output in temporary files")
    if terminal:
        for refused, given in (("stdin_data", stdin_data is not None),
                               ("capture=False", not capture),
                               ("output", output is not None), ("cap", cap is not None)):
            if given:
                raise ValueError(f"run(..., terminal=True) takes no {refused}: the command "
                                 "runs on a terminal of its own, its output read as text")
        from . import _pty

        return _pty.run(argv, timeout_s=timeout_s, watch=watch, env=env, cwd=cwd,
                        first_signal=first_signal, grace_s=grace_s, tag=tag,
                        on_start=on_start, end_leftovers=end_leftovers, keys=keys)
    if watch is not None:
        raise ValueError("run takes watch only with terminal=True")
    if keys is not None:
        raise ValueError("run takes keys only with terminal=True")
    if leave_tree:
        for refused, given in (("stdin_data", stdin_data is not None),
                               ("capture=False", not capture),
                               ("output", output is not None), ("end_tree", end_tree),
                               ("end_leftovers", end_leftovers), ("cap", cap is not None)):
            if given:
                raise ValueError(f"run(..., leave_tree=True) takes no {refused}: stdin "
                                 "is closed and output goes to temporary files")
        return _run_leaving_tree(argv, timeout_s=timeout_s, env=env, cwd=cwd,
                                 first_signal=first_signal, grace_s=grace_s, tag=tag,
                                 on_start=on_start)
    plan = None if cap is None else _cap_plan_for(cap)
    started_r = started_w = -1
    if plan is not None and plan.backend in ("scope", "watch"):
        from . import _cap

        started_r, started_w = os.pipe()
        try:
            argv = _cap.capped_argv(plan, argv, started_fd=started_w)
        except BaseException:
            os.close(started_r)
            os.close(started_w)
            raise
    return _run(argv, timeout_s=timeout_s, stdin_data=stdin_data, env=env, cwd=cwd,
                capture=capture, output=output, first_signal=first_signal, grace_s=grace_s,
                end_tree=end_tree, tag=tag, on_start=on_start,
                end_leftovers=end_leftovers, leader_grace_s=leader_grace_s,
                no_window=no_window, plan=plan, started=[started_r, started_w], stop=stop)


def _run_leaving_tree(argv: Argv, *, timeout_s: float, env, cwd, first_signal: str,
                      grace_s: float | None, tag: str | None, on_start
                      ) -> subprocess.CompletedProcess:
    """Run one process through temporary output files, ending no process below it."""
    global _LAST_INTERRUPT

    import tempfile

    options: dict = {}
    if _WINDOWS:
        options["creationflags"] = (subprocess.CREATE_NEW_PROCESS_GROUP
                                    | subprocess.CREATE_NO_WINDOW)
    else:
        options["start_new_session"] = True
    child_env = _lifeline_env(env, None)
    if tag is not None:
        _set_var(child_env, RUN_TAG_ENV, tag)
    with tempfile.TemporaryFile() as out_fh, tempfile.TemporaryFile() as err_fh:
        proc = subprocess.Popen(
            _argv(argv), stdin=subprocess.DEVNULL, stdout=out_fh, stderr=err_fh,
            env=child_env, cwd=cwd, **options)
        try:
            if on_start is not None:
                on_start(identity(proc.pid) or ProcId(proc.pid, 0.0))
            try:
                proc.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                _end_one(proc, first_signal=first_signal, grace_s=grace_s)
                out, err = _temporary_output(out_fh, err_fh)
                raise subprocess.TimeoutExpired(proc.args, timeout_s, output=out,
                                                stderr=err) from None
        except BaseException as exc:
            if isinstance(exc, KeyboardInterrupt):
                import time

                _LAST_INTERRUPT = {"argv": list(proc.args), "pid": proc.pid,
                                   "at": time.monotonic()}
            if proc.poll() is None:
                _kill_one(proc)
            raise
        out, err = _temporary_output(out_fh, err_fh)
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)


def _temporary_output(out_fh, err_fh) -> tuple[bytes, bytes]:
    """Read the bounded heads of a leave-tree run's two temporary files."""
    streams = []
    for fh in (out_fh, err_fh):
        fh.seek(0)
        streams.append(fh.read(_LEAVE_TREE_OUTPUT_LIMIT_BYTES))
    return tuple(streams)


def _end_one(proc: subprocess.Popen, *, first_signal: str,
             grace_s: float | None) -> None:
    """End only `proc`: the leave-tree timeout path."""
    if _WINDOWS:
        _terminate_one_windows(proc)
        return
    grace_s = KILL_GRACE if grace_s is None else grace_s
    proc.send_signal(_sig(first_signal))
    try:
        proc.wait(timeout=grace_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def _kill_one(proc: subprocess.Popen) -> None:
    """End and reap only `proc`, immediately: the leave-tree interrupt path."""
    if _WINDOWS:
        _terminate_one_windows(proc)
        return
    proc.kill()
    proc.wait()


def _terminate_one_windows(proc: subprocess.Popen) -> None:
    """Terminate and reap one Windows process, including an end racing the call."""
    if proc.poll() is None:
        try:
            proc.terminate()
        except PermissionError:
            if proc.poll() is None:
                raise
    proc.wait()


def _run(argv: Argv, *, timeout_s, stdin_data, env, cwd, capture, output, first_signal,
         grace_s, end_tree: bool, tag, on_start, end_leftovers: bool, leader_grace_s,
         no_window: bool, plan, started: list[int], stop: Stop | None = None
         ) -> subprocess.CompletedProcess:
    """`run`'s body. It owns `started`, the pipe a capped command writes its started byte
    to (`[-1, -1]` without one), and closes each end it holds; an end already closed reads
    -1."""
    import time

    begun = time.monotonic()
    try:
        return _run_started(argv, timeout_s=timeout_s, stdin_data=stdin_data, env=env,
                            cwd=cwd, capture=capture, output=output,
                            first_signal=first_signal, grace_s=grace_s,
                            end_tree=end_tree, tag=tag,
                            on_start=on_start, end_leftovers=end_leftovers,
                            leader_grace_s=leader_grace_s, no_window=no_window,
                            plan=plan, started=started, begun=begun, stop=stop)
    finally:
        for fd in started:
            if fd >= 0:
                os.close(fd)


def _run_started(argv: Argv, *, timeout_s, stdin_data, env, cwd, capture, output,
                 first_signal, grace_s, end_tree: bool, tag, on_start,
                 end_leftovers: bool, leader_grace_s, no_window: bool, plan,
                 started: list, begun: float,
                 stop: Stop | None = None) -> subprocess.CompletedProcess:
    global _LAST_INTERRUPT

    started_r, started_w = started
    text = isinstance(stdin_data, str)
    pipe = subprocess.PIPE if capture else None
    options: dict = {}
    if _WINDOWS:
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | _CREATE_SUSPENDED
        if no_window:
            options["creationflags"] |= subprocess.CREATE_NO_WINDOW
    else:
        options["start_new_session"] = True
    if started_w >= 0:
        options["pass_fds"] = (started_w,)
    child_env = _lifeline_env(env, None)
    if tag is not None:
        _set_var(child_env, RUN_TAG_ENV, tag)
    root_name = _cap_root_name(plan, child_env)
    out_fd = None if output is None else _output_file(output)
    try:
        proc = subprocess.Popen(
            _argv(argv), stdin=subprocess.DEVNULL if stdin_data is None else subprocess.PIPE,
            stdout=pipe if out_fd is None else out_fd,
            stderr=pipe if out_fd is None else out_fd, env=child_env,
            cwd=cwd, text=text, encoding="utf-8" if text else None, **options)
    finally:
        if out_fd is not None:
            os.close(out_fd)  # the child holds its own copy
        if started_w >= 0:
            os.close(started_w)  # the child holds its own copy
            started[1] = -1
    job = None
    ended = False
    # What every way out below reads has its value before the first step that can fail,
    # so the first error is the one raised. A run given a `stop` names what it signals
    # by identity alone (`_Group`): the members it reads by pid and start time, and its
    # first process while it is not reaped; without a `stop`, by the group's number.
    members = None
    group = _Group(proc)
    if stop is not None and not _WINDOWS:
        members = stop._members = _run_members(proc.pid, tag)
        group = _Group(proc, members if end_leftovers or tag is None
                       else _run_members(proc.pid, None))
    try:
        # Text mode would turn each `\n` into `\r\n` on Windows. Rewrap stdin so the
        # bytes are the UTF-8 of the string as given. Output decoding stays as it is.
        if text and proc.stdin is not None:
            proc.stdin = io.TextIOWrapper(
                proc.stdin.detach(), encoding="utf-8", newline="", write_through=True)
        if _WINDOWS:
            from . import _win

            if plan is not None and plan.backend == "job":
                job = _cap_job(plan, proc.pid, root_name)
            else:
                job = _win.Job(kill_on_close=end_leftovers)
            if stop is not None:
                stop._job = job
            _join_job(proc, job)
        left_s = timeout_s
        if started_r >= 0:
            left_s = _await_cap(proc, started_r, plan, timeout_s, begun, output=output,
                                capture=capture, group=group)
        if on_start is not None:
            # A child that has ended is not reaped before the wait, so its start time
            # still reads; a start time no process has stands in when it doesn't.
            on_start(identity(proc.pid) or ProcId(proc.pid, 0.0))
        try:
            if stop is None:
                out, err = proc.communicate(stdin_data, timeout=left_s)
            else:
                said = _communicate_unless_stopped(proc, stdin_data, left_s, stop)
                if said is None:
                    ended = True
                    if end_leftovers:
                        out, err = _end_run(proc, job, tag, first_signal=first_signal,
                                            grace_s=grace_s, members=members, group=group)
                    else:
                        out, err = _end_timed_out(proc, job, first_signal=first_signal,
                                                  grace_s=grace_s,
                                                  leader_grace_s=leader_grace_s,
                                                  group=group)
                    raise Stopped(proc.args, output=out, stderr=err)
                out, err = said
        except subprocess.TimeoutExpired:
            ended = True
            if end_leftovers:
                out, err = _end_run(proc, job, tag, first_signal=first_signal,
                                    grace_s=grace_s, members=members, group=group)
            else:
                out, err = _end_timed_out(proc, job, first_signal=first_signal,
                                          grace_s=grace_s, leader_grace_s=leader_grace_s,
                                          group=group)
            raise subprocess.TimeoutExpired(proc.args, timeout_s, output=out,
                                            stderr=err) from None
        if end_leftovers:
            ended = True
            _end_run(proc, job, tag, first_signal=first_signal, grace_s=grace_s,
                     members=members, group=group)
        elif end_tree:
            _end_left(proc, job, group)
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt):
            import time

            _LAST_INTERRUPT = {"argv": list(proc.args), "pid": proc.pid,
                               "at": time.monotonic()}
        if end_leftovers and not ended:
            _end_run(proc, job, tag, first_signal=first_signal, grace_s=grace_s,
                     members=members, group=group)
        elif proc.returncode is None:
            _kill_now(proc, job, group)
        raise
    finally:
        if stop is not None:
            stop._end()
        elif job is not None:
            job.close()  # a `Stop` keeps it, to read what is left, until `Stop.close`
    return subprocess.CompletedProcess(proc.args, proc.returncode, out, err)


class Stopped(subprocess.SubprocessError):
    """A `run` was stopped from outside (`run(..., stop=)`): everything it started has
    been ended as a timeout ends it. `output` and `stderr` are what was captured."""

    def __init__(self, cmd, output=None, stderr=None):
        super().__init__(cmd)
        self.cmd = cmd
        self.output = output
        self.stderr = stderr

    def __str__(self) -> str:
        return f"Command '{self.cmd}' was stopped"


class Stop:
    """A stop from outside for one `run` (`run(..., stop=)`), which owns it: another
    thread asks (`ask`), and the run alone decides, under this object's lock, whether its
    command had finished by then or is stopped, and does the stopping. Once the run has
    returned or raised, `stopped` says which it was (False when it finished, was never
    asked or never started), and `left` what of it still lives. Use one `Stop` for one
    run, and `close` it once `left` is empty: on Windows it holds the run's job."""

    def __init__(self):
        self._lock = threading.Lock()
        self._asked = False
        self._state: str | None = None
        self._job = None
        self._members: Callable[[], list] | None = None

    def ask(self) -> None:
        """Ask the run to stop. It does at its next read, unless its command has ended by
        then; an ask after the run's end changes nothing."""
        with self._lock:
            self._asked = True

    @property
    def stopped(self) -> bool:
        """Whether the run decided it was stopped, and ended its command for it."""
        with self._lock:
            return self._state == "stopped"

    def _deciding(self, proc: subprocess.Popen) -> None:
        """Called under the lock as the run decides, with its first process `proc`,
        before it reads whether that has ended; nothing here, for a test to hold the
        decision at."""

    def _decide(self, proc: subprocess.Popen) -> bool:
        """Under the lock, while `proc` is not reaped: whether the run is stopped now.
        Asked, it stops a command that still runs and finishes one that has ended; it
        decides once."""
        with self._lock:
            if self._state is not None:
                return self._state == "stopped"
            if not self._asked:
                return False
            self._deciding(proc)
            self._state = "finished" if proc.poll() is not None else "stopped"
            return self._state == "stopped"

    def _end(self) -> None:
        """The run returns or raises: what was not decided has finished."""
        with self._lock:
            if self._state is None:
                self._state = "finished"

    def left(self) -> list[str]:
        """What of the run still lives, read now, each by name and pid. On Linux and
        macOS: every member of its process group and every process carrying its tag,
        and every process the run has seen as either that has not been seen to end,
        though a look finds it no more by its group or tag. On Windows: its job's
        running processes by their count, or that the count can't be read; either holds
        until the job is read empty. Empty when nothing does, or nothing was started."""
        if self._job is not None:
            try:
                running = self._job.running()
            except OSError as exc:
                return [f"the processes of its job, whose count can't be read ({exc})"]
            return [f"{running} running process(es) of its job"] if running else []
        if self._members is None:
            return []
        found = {one.pid: one for one in self._members()}
        for one in self._members.seen():
            if one.pid not in found and _lives(one):
                found[one.pid] = one
        return [f"{_name_of(found[pid])} ({pid})" for pid in sorted(found)]

    def close(self) -> None:
        """Let go of what the run kept for `left`: on Windows its job, which ends what
        it still holds as it closes. Once only; a second call does nothing."""
        job, self._job = self._job, None
        if job is not None:
            job.close()


def _lives(process) -> bool:
    """Whether the `psutil.Process` `process`, named by its pid and start time, still
    runs: neither gone nor a zombie."""
    import psutil

    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _name_of(process) -> str:
    import psutil

    try:
        return process.name()
    except psutil.Error:
        return "a process"


def _communicate_unless_stopped(proc: subprocess.Popen, stdin_data, left_s: float | None,
                                stop: Stop) -> tuple | None:
    """`proc.communicate(stdin_data, timeout=left_s)`, reading `stop` at most
    `_STOP_POLL_S` apart while it waits: what the command wrote when it has ended, None
    when `stop` decided it is stopped. A first process that has ended is never stopped,
    and none is reaped before the decision. Raises `subprocess.TimeoutExpired` at
    `left_s` as `communicate` does."""
    import time

    deadline = None if left_s is None else time.monotonic() + left_s
    data = stdin_data
    while True:
        wait_s = _STOP_POLL_S if deadline is None else min(
            _STOP_POLL_S, max(deadline - time.monotonic(), 0.0))
        try:
            return proc.communicate(data, timeout=wait_s)
        except subprocess.TimeoutExpired:
            data = None  # written once; a later call goes on from there
            if stop._decide(proc):
                return None
            if deadline is not None and time.monotonic() >= deadline:
                raise


def _join_job(proc: subprocess.Popen, job) -> None:
    """Put `proc`, started suspended (`_CREATE_SUSPENDED`), in `job`, then let it run.

    A child that ran before it was in the job could start a process of its own outside
    it (a launcher such as Git for Windows' `bash.exe` starts its real program at once),
    and terminating the job would leave that one running. A failure to put it there is
    raised with `proc` still suspended, for the caller to kill."""
    job.assign(proc.pid)
    _resume(proc)


def _resume(proc: subprocess.Popen) -> None:
    """Let `proc`, started suspended (`_CREATE_SUSPENDED`), run. One that can't be resumed
    would never run, so it is killed and the failure raised. psutil does it in one call;
    a Python without psutil (`python -m moxi.source` needs none) does it through a
    snapshot of the system's threads, which is slower."""
    try:
        try:
            import psutil
        except ImportError:
            from . import _win

            _win._resume(proc.pid)
        else:
            psutil.Process(proc.pid).resume()
    except BaseException:
        proc.kill()
        raise


def _cap_plan_for(cap):
    """The plan a `cap=` argument starts under, after the steps every capped start takes:
    refused when no backend makes it here; on the scope backend, the Moxi scopes whose
    waiter is gone are ended first, and a `tests` cap sets its group's figure."""
    from . import _cap, _reap, config

    plan = cap if isinstance(cap, _cap.CapPlan) else _cap.cap_plan(cap)
    plan.refuse()
    if (plan.backend == "job") != _WINDOWS:
        raise _cap.CapError(f"a {plan.backend} cap can't be made on {sys.platform}")
    if plan.backend == "scope":
        try:
            _reap.reap()
        except OSError:
            pass  # the reaper's own trouble never stops a start; the doctor shows what's left
        if plan.cap.group == "tests":
            try:
                policy = _cap.cap_policy()
            except config.ConfigError as exc:
                raise _cap.CapError(f"the core's memory_cap settings can't be read: "
                                    f"{exc}") from None
            _cap.set_group_figure(plan, policy)
    return plan


def _await_cap(proc: subprocess.Popen, started_r: int, plan, timeout_s: float,
               begun: float, *, output, capture: bool, group: _Group | None = None) -> float:
    """Wait for a capped command's started byte; return what is left of `timeout_s`.

    A child that closes the pipe without it ended before its command started: the cap
    could not be made, and `CapError` is raised once it is reaped. One that says nothing
    before the deadline raises `subprocess.TimeoutExpired`."""
    import selectors
    import time

    from . import _cap

    with selectors.DefaultSelector() as waiting:
        waiting.register(started_r, selectors.EVENT_READ)
        left = timeout_s - (time.monotonic() - begun)
        if left <= 0 or not waiting.select(left):
            raise subprocess.TimeoutExpired(proc.args, timeout_s)
    if os.read(started_r, 1):
        return max(timeout_s - (time.monotonic() - begun), 0.0)
    try:
        _, err = proc.communicate(timeout=KILL_GRACE)
    except subprocess.TimeoutExpired:
        _kill_now(proc, None, group)
        err = None
    if isinstance(err, bytes):
        err = err.decode(errors="replace")
    if output is not None:
        said = f"see {os.fspath(output)}"
    elif capture:
        said = (err or "").strip() or "it said nothing"
    else:
        said = "its message is above"
    raise _cap.CapError(f"the memory cap could not be made ({plan.backend}, exit "
                        f"{proc.returncode}): {said}")


def _spawn_capped(argv: Argv, cap, *, lifeline, env, cwd, stdout, stderr, detached: bool,
                  output, windows_command,
                  extra_fds: tuple[int, ...] = ()) -> subprocess.Popen | int:
    """`spawn` with `cap=`; `extra_fds` are passed to the command as well (POSIX)."""
    import selectors

    from . import _cap

    plan = _cap_plan_for(cap)
    if plan.backend == "job":
        return _spawn_in_job(argv, plan, lifeline=lifeline, env=env, cwd=cwd, stdout=stdout,
                             stderr=stderr, detached=detached, output=output,
                             windows_command=windows_command)
    if windows_command is not None:
        raise ValueError("a scope or watch cap starts argv, not windows_command")
    started_r, started_w = os.pipe()
    try:
        command = _cap.capped_argv(plan, argv, started_fd=started_w)
        child = _spawn(command, lifeline=lifeline, env=env, cwd=cwd, stdout=stdout,
                       stderr=stderr, detached=detached, output=output,
                       windows_command=None, extra_fds=(started_w, *extra_fds))
        os.close(started_w)
        started_w = -1
        with selectors.DefaultSelector() as waiting:
            waiting.register(started_r, selectors.EVENT_READ)
            ready = waiting.select(CAP_START_S)
        if ready and os.read(started_r, 1):
            return child
    finally:
        os.close(started_r)
        if started_w >= 0:
            os.close(started_w)
    pid = child if isinstance(child, int) else child.pid
    root = identity(pid)
    if root is not None:
        end_tree(root, grace_s=0, reap=False)
    if isinstance(child, subprocess.Popen):
        child.wait()
        code = child.returncode
    else:
        code = None
    said = f"see {os.fspath(output)}" if output is not None else "its message is above"
    if not ready:
        said = f"it did not start within {CAP_START_S:g} seconds"
    raise _cap.CapError(f"the memory cap could not be made ({plan.backend}"
                        f"{'' if code is None else f', exit {code}'}): {said}")


def _cap_root_name(plan, env: dict[str, str]) -> str | None:
    """For a Windows cap, a new name for the cell its job's root pid goes in, set in
    `env`, the root's environment, as `MOXI_CAP_JOB`; None for any other start."""
    if not _WINDOWS or plan is None or plan.backend != "job":
        return None
    from . import _cap, _win

    root_name = _win.cap_root_name()
    _set_var(env, _cap.CAP_JOB_ENV, root_name)
    return root_name


def _cap_job(plan, pid: int, root_name: str | None):
    """The kill-on-close job a Windows cap puts process `pid` in, limited to the cap's
    `max_mib` when it has one, named by `moxi._win.cap_job_name` so `capped_here` in a
    descendant finds it, with `pid` in the cell `root_name` (`_cap_root_name`) so one
    whose parent has ended finds it too; unnamed when the name is taken."""
    from . import _win

    try:
        job = _win.Job(kill_on_close=True, memory_mib=plan.cap.max_mib,
                       name=_win.cap_job_name(plan.cap.kind, pid))
    except FileExistsError:
        return _win.Job(kill_on_close=True, memory_mib=plan.cap.max_mib)
    if root_name is not None:
        try:
            job.name_root(root_name, pid)
        except BaseException:
            job.close()
            raise
    return job


# Jobs this process holds for the detached children `spawn` started under a Windows cap,
# by pid, each kept until `status` reads the child's end.
_cap_jobs: dict[int, object] = {}


def _spawn_in_job(argv: Argv, plan, *, lifeline, env, cwd, stdout, stderr, detached: bool,
                  output, windows_command) -> subprocess.Popen | int:
    """`spawn` under a Windows job cap: the child is put in a kill-on-close job, limited
    when the cap has a MemoryMax, that this process holds.

    The child starts suspended and runs only once it is in the job, as `run`'s does: one
    that ran first could start a process outside the job (a venv's `python.exe` starts
    the real interpreter at once), which the cap would then neither limit nor end."""
    from . import _win

    env = dict(os.environ if env is None else env)
    root_name = _cap_root_name(plan, env)
    child = _spawn(argv, lifeline=lifeline, env=env, cwd=cwd, stdout=stdout, stderr=stderr,
                   detached=detached, output=output, windows_command=windows_command,
                   suspended=True)
    pid = child if isinstance(child, int) else child.pid
    job = None
    try:
        job = _cap_job(plan, pid, root_name)
        job.assign(pid)
        _win._resume(pid)
    except BaseException:
        if job is not None:
            job.close()
        root = identity(pid)
        if root is not None:
            end_tree(root, grace_s=0, reap=False)
        if isinstance(child, subprocess.Popen):
            child.wait()
        raise
    if isinstance(child, subprocess.Popen):
        child.cap_job = job
    else:
        with _detached_guard:
            _cap_jobs[pid] = job
    return child


def _set_var(env: dict[str, str], name: str, value: str) -> None:
    """Set `name` in `env`; on Windows, where names are the same whatever their case,
    every other spelling of it is taken out first."""
    if _WINDOWS:
        for other in [one for one in env if one.upper() == name]:
            del env[other]
    env[name] = value


def _end_run(proc: subprocess.Popen, job, tag: str | None, *, first_signal: str,
             grace_s: float | None, members: Callable[[], list] | None = None,
             group: _Group | None = None) -> tuple:
    """End everything a run started, its first process included, and collect what it
    wrote: what `run`'s `end_leftovers` promises. A second interrupt while it waits
    sends SIGKILL to all of it at once, and is raised. `members`, when given, is the
    run's own reading of what it started (`_run_members`), kept across its ends;
    `group` names the group as the run does (`_Group`), by its number when None."""
    grace_s = KILL_GRACE if grace_s is None else grace_s
    if _WINDOWS:
        if job is not None:
            job.terminate()
            _await_job_empty(job, grace_s)
        if proc.returncode is None:
            # The job may not hold it, if making the job or putting it there failed; a
            # child started suspended would then wait for ever.
            proc.kill()
            return _drain(proc)
        return None, None
    import time

    from . import _watch

    members = members or _run_members(proc.pid, tag)
    if proc.returncode is not None and not members():
        return None, None  # the usual end: nothing was left
    said: list = [None, None]

    def wait(deadline: float) -> None:
        # The first process's pipes are read while the grace runs, so a child that
        # writes as it stops is not held on a full pipe.
        if proc.returncode is None:
            try:
                said[:] = proc.communicate(timeout=max(deadline - time.monotonic(), 0))
            except subprocess.TimeoutExpired:
                pass

    try:
        _watch.end(members, first_signal=_sig(first_signal), grace_s=grace_s, wait=wait)
    except BaseException:
        _watch._send(members(), _sig("SIGKILL"))
        (group or _Group(proc)).signal(_sig("SIGKILL"))
        if proc.returncode is None:
            _drain(proc)
        raise
    if proc.returncode is None:
        return _drain(proc)
    return tuple(said)


def _await_job_empty(job, grace_s: float) -> None:
    """Wait, up to `grace_s` seconds, until the terminated Windows `job` holds no running
    process: terminating a job only starts its processes' ending. A job already empty
    costs one look. One still holding processes when the grace passes, or whose count
    can't be read, is logged as a warning, and the wait ends."""
    import logging
    import time

    deadline = time.monotonic() + grace_s
    while True:
        try:
            running = job.running()
        except OSError as exc:
            logging.getLogger("moxi.proc").warning(
                "could not read how many processes a run's job still holds: %s", exc)
            return
        if not running:
            return
        if time.monotonic() >= deadline:
            logging.getLogger("moxi.proc").warning(
                "a run's job still holds %d running process(es) %.1f s after it was"
                " terminated", running, grace_s)
            return
        time.sleep(_JOB_POLL_S)


def _run_members(pgid: int, tag: str | None) -> Callable[[], list]:
    """What `_end_run` ends, as `moxi._watch.end` reads a set: every live process in the
    group `pgid` and, with a `tag`, every one whose environment carries it, this process
    left out. A process whose environment can't be read is in the set only by its
    group, unless an earlier look found its tag: one found so stays in the set until it
    has ended, as a process being killed can stop showing its environment while it still
    runs (Linux reads it empty once the process has let go of its memory). One an earlier
    look found by its group stays too while its group can't be read: on macOS that read
    fails for a killed process some milliseconds before the process list lets it go."""
    me = os.getpid()
    # psutil compares processes by pid and start time
    tagged: set = set()
    grouped: set = set()

    def members() -> list:
        import psutil

        found = []
        for process in psutil.process_iter():
            if process.pid == me:
                continue
            try:
                in_group = os.getpgid(process.pid) == pgid
            except OSError:
                in_group = process in grouped  # gone, or about to be: the list says which
            if in_group:
                grouped.add(process)
            elif process not in tagged:
                if tag is None or (process_env(process.pid) or {}).get(RUN_TAG_ENV) != tag:
                    continue
                tagged.add(process)
            try:
                if process.status() == psutil.STATUS_ZOMBIE:
                    continue
            except psutil.Error:
                continue
            found.append(process)
        return found

    members.seen = lambda: [*grouped, *tagged]
    return members


def _output_file(output: str | os.PathLike) -> int:
    """Open `output` for a child's stdout and stderr: appended to, created 0600 with its
    folder when it is not there."""
    from pathlib import Path

    from . import files

    path = Path(output)
    files._make_dirs(path.parent)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0),
                 0o600)
    if _WINDOWS:
        # The C runtime appends by seeking before each of its own writes; a child is
        # handed the bare handle, so it starts where this descriptor stands: the end.
        os.lseek(fd, 0, os.SEEK_END)
    return fd


def _end_timed_out(proc: subprocess.Popen, job, *, first_signal: str = "SIGTERM",
                   grace_s: float | None = None,
                   leader_grace_s: float | None = None,
                   group: _Group | None = None) -> tuple:
    """Kill a timed-out child's whole tree and collect what it wrote.

    POSIX: `first_signal` to the group, then up to `grace_s` seconds for the group to
    empty (`KILL_GRACE` when None), then SIGKILL to whatever of it is left. The first
    child may end and close its pipes well before then while another member, one that
    ignores SIGTERM and holds no pipe, keeps running; the group, not the first child,
    decides when the grace is over. An interrupt during a wait kills the group at once.

    With `leader_grace_s`, `first_signal` goes to the first child alone before that, and
    the group gets its own only if a member still runs `leader_grace_s` seconds later.
    The first child's end is no reason to signal the rest: they may be finishing its work.

    `group` names the group as the run does (`_Group`): by its number when None.
    """
    if job is not None:
        job.terminate()
        return _drain(proc)
    group = group or _Group(proc)
    try:
        return _end_group(proc, _sig(first_signal),
                          KILL_GRACE if grace_s is None else grace_s, leader_grace_s,
                          group)
    except BaseException:
        # `communicate` may have reaped the first child as it was interrupted, and then
        # nothing after this would end the rest of the group.
        group.signal(_sig("SIGKILL"))
        raise


def _end_group(proc: subprocess.Popen, signum: int, grace_s: float,
               leader_grace_s: float | None, group: _Group) -> tuple:
    """`_end_timed_out`'s POSIX end: the signals and the waits between them, each sent
    and read through `group`."""
    import time

    said = None
    if leader_grace_s is not None:
        deadline = time.monotonic() + leader_grace_s
        try:
            group.leader(signum)  # not reaped yet, so the pid is still its own
        except PermissionError:
            pass  # it runs as another account; the group's signal is tried after the grace
        said = _said_within(proc, leader_grace_s)
        if said is not None and group.ends(deadline):
            return said
    group.signal(signum)
    deadline = time.monotonic() + grace_s
    if said is None:
        said = _said_within(proc, grace_s)
    if said is None:
        group.signal(_sig("SIGKILL"))
        return _drain(proc)
    if not group.ends(deadline):
        group.signal(_sig("SIGKILL"))
    return said


def _said_within(proc: subprocess.Popen, wait_s: float) -> tuple | None:
    """What the first child wrote, once it has ended and its pipes are closed; None when
    that takes more than `wait_s` seconds, and a later call goes on from there."""
    try:
        return proc.communicate(timeout=wait_s)
    except subprocess.TimeoutExpired:
        return None


def _group_ends(pgid: int, deadline: float) -> bool:
    """Wait until process group `pgid`, whose first child is reaped, is empty, or the
    `time.monotonic` time `deadline` passes; whether it is empty. The kernel gives no new
    process a pid that still names a group, so the group id stays ours while any member
    lives."""
    import time

    while _group_alive(pgid):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def _end_left(proc: subprocess.Popen, job, group: _Group | None = None) -> None:
    """End what an exited child left running in its tree."""
    if job is not None:
        job.terminate()
    else:
        (group or _Group(proc)).signal(_sig("SIGKILL"))


def _kill_now(proc: subprocess.Popen, job, group: _Group | None = None) -> None:
    if not _WINDOWS:
        (group or _Group(proc)).signal(_sig("SIGKILL"))
    else:
        if job is not None:
            job.terminate()
        proc.kill()  # the job may not hold it yet, if putting it there was what failed
    _drain(proc)


def _drain(proc: subprocess.Popen) -> tuple:
    """Reap a killed child and take what output is left, without waiting on a descendant
    that escaped the kill and still holds a pipe open."""
    try:
        return proc.communicate(timeout=KILL_GRACE)
    except subprocess.TimeoutExpired:
        proc.wait()
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        return None, None


def _group_alive(pgid: int) -> bool:
    """Whether process group `pgid` has a member (one that ended but is not yet reaped
    counts)."""
    try:
        os.killpg(pgid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


class _Group:
    """How a run names its process group (POSIX) when it signals it or asks whether it
    still lives. Without `members`, by its number, as a run without a `stop` does: the
    kernel gives no new process a pid that still names a group, so the number stays the
    run's while a member lives. With `members` (`_run_members`), as a run given a `stop`
    does, by identity alone: its first process through its `Popen`, which signals only
    while it is not reaped, and every other process `members` reads, each by its pid and
    start time (`moxi._watch`), so no signal goes to a bare number."""

    def __init__(self, proc: subprocess.Popen, members: Callable[[], list] | None = None):
        self.proc = proc
        self.members = members

    def signal(self, signum: int) -> None:
        """`signum` to the group: each member once."""
        if self.members is None:
            _signal_group(self.proc.pid, signum)
            return
        from . import _watch

        self._own(signum)
        _watch._send([one for one in self.members() if one.pid != self.proc.pid], signum)

    def leader(self, signum: int) -> None:
        """`signum` to the first process alone, which is not reaped yet."""
        if self.members is None:
            os.kill(self.proc.pid, signum)
        else:
            self._own(signum)

    def ends(self, deadline: float) -> bool:
        """Wait until the group, its first process reaped, is empty or the
        `time.monotonic` time `deadline` passes; whether it is empty."""
        if self.members is None:
            return _group_ends(self.proc.pid, deadline)
        import time

        while self.members():
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)
        return True

    def _own(self, signum: int) -> None:
        # `Popen.send_signal` sends nothing once the process is reaped.
        try:
            self.proc.send_signal(signum)
        except ProcessLookupError:
            pass


def _signal_group(pgid: int, signum: int) -> None:
    try:
        os.killpg(pgid, signum)
    except (ProcessLookupError, PermissionError):
        pass  # the group is gone (or, after a reuse, not ours)


def _sig(name: str) -> int:
    import signal

    return getattr(signal, name)


# -- spawn -------------------------------------------------------------------------------

def spawn(argv: Argv, *, lifeline: str | None = None,
          env: Mapping[str, str] | None = None, cwd: str | os.PathLike | None = None,
          stdout=None, stderr=None, detached: bool = False,
          output: str | os.PathLike | None = None,
          windows_command: str | None = None, cap=None,
          pass_fds: Sequence[int] = ()) -> subprocess.Popen | int:
    """Start `argv` without waiting for it.

    Without `detached`, the child holds a lifeline and ends when this process goes, by
    any death. `lifeline` (default `"stdin"`) is how:

    - `"stdin"`: the child's stdin is a pipe this process keeps open; a child that stops
      at EOF on stdin stops when the pipe closes. `MOXI_LIFELINE_FD` is set to `0`, so
      the child can tell it holds a lifeline without reading stdin (`lifeline_kind`).
    - `"fd"`: an extra pipe whose read end the child inherits, named in
      `MOXI_LIFELINE_FD`, so its stdin stays free. The child calls `moxi.proc.lifeline()`.
    - `"watch"`: for a program that knows nothing of lifelines and may keep the terminal.
      The child has the terminal exactly as a plain child of this process has it, and
      the terminal's foreground group is never moved. POSIX: the child stays in this
      process's group and session, so a stop, Ctrl-C, a resize or a background read
      reaches it as it reaches this process. A small watchdog in a session of its own
      holds the lifeline and keeps a set of the child's descendants, each named by pid
      and start time; when the lifeline closes it sends SIGTERM to the child and that
      set and, two seconds later, SIGKILL to what is left (see `moxi._watch`). `spawn`
      returns once the watchdog says it is watching; one that fails to start has the
      child and its descendants killed and `OSError` raised. Windows: the child starts
      suspended and runs once it is in a Job Object that kills it, and all it starts,
      when this process closes it or dies.

    The returned `Popen` carries the lifeline as `lifeline`, an object with `close()`:
    closing it tells the child to stop, as this process's death would. It is closed when
    the `Popen` is garbage collected, so keep the `Popen`. `stdout` and `stderr` are
    passed to `Popen` (the parent may take stdout as a pipe); stdin is the child's own
    unless the lifeline is `"stdin"`.

    With `detached=True` the child is meant to outlive this process: it starts in a new
    session (POSIX) or as a detached process in a new process group outside any job
    (Windows), its stdin is `/dev/null`, and its stdout and stderr are appended to
    `output` (created 0600; `/dev/null` when None). The child's pid is returned at once;
    its `Popen` is kept in this process, so `status(pid)` can read how it ended.
    A lifeline, `stdout` or `stderr` with `detached=True` raises `ValueError`.

    `env` is the child's whole environment, used as given (None: this process's), with
    one variable the core owns: the `"stdin"` and `"fd"` lifelines set `MOXI_LIFELINE_FD`
    in it, and `"watch"` and `detached=True` take it out, whether it came from this
    process's environment or from `env`. A watched or detached child holds no lifeline it
    could read, so it must not see a value meant for its parent: its `lifeline_kind()`
    answers None, as a child of a parent outside Moxi does. The start mark,
    `MOXI_STARTED_BY`, is added when `env` lacks it, as `run` adds it.

    `windows_command` is one Windows command line, passed to `Popen` as that string on
    every lifeline, so `Popen` does not rebuild it. The caller builds the line. On any
    other system a set value raises `ValueError`. None starts `argv` as a sequence. A
    string `argv` raises `TypeError`.

    `cap`, a `Cap` or a `CapPlan`, starts the child under that memory cap, as `run` does,
    bound to this process: a scope or a watch wraps `argv` (and `spawn` returns once the
    command has started under it, waiting up to `CAP_START_S`), and on Windows the child
    is put in a kill-on-close job before it runs, so every process it starts is born in
    that job. The job is limited to the cap's `max_mib` when the cap has one, and this
    process holds it (with the `Popen` as `cap_job`, or, detached, until `status` reads
    the child's end). A cap that can't be made raises `CapError` and leaves no
    child running. A scope or watch cap with `windows_command` raises `ValueError`.

    `pass_fds` are descriptors the command inherits at the same numbers, as `Popen`'s
    `pass_fds`, through a scope's or a watch's wrapper too. POSIX only: a value on
    Windows raises `ValueError`.
    """
    extra_fds = tuple(pass_fds)
    if extra_fds and _WINDOWS:
        raise ValueError("pass_fds is POSIX only")
    if cap is not None:
        return _spawn_capped(argv, cap, lifeline=lifeline, env=env, cwd=cwd, stdout=stdout,
                             stderr=stderr, detached=detached, output=output,
                             windows_command=windows_command, extra_fds=extra_fds)
    return _spawn(argv, lifeline=lifeline, env=env, cwd=cwd, stdout=stdout, stderr=stderr,
                  detached=detached, output=output, windows_command=windows_command,
                  extra_fds=extra_fds)


def _spawn(argv: Argv, *, lifeline, env, cwd, stdout, stderr, detached: bool, output,
           windows_command, extra_fds: tuple[int, ...] = (),
           suspended: bool = False) -> subprocess.Popen | int:
    """`spawn` without a cap; `extra_fds` are passed to the child as well (POSIX). With
    `suspended` (Windows) the child is created suspended and left so, for the caller to
    put in a job and resume; a `"watch"` child is in its lifeline's job by then."""
    if detached:
        if lifeline is not None:
            raise ValueError("a detached child has no lifeline")
        if stdout is not None or stderr is not None:
            raise ValueError("a detached child writes to output=, not stdout= or stderr=")
        return _spawn_detached(argv, env=env, cwd=cwd, output=output,
                               windows_command=windows_command, extra_fds=extra_fds,
                               suspended=suspended)
    if output is not None:
        raise ValueError("output= is for a detached child; pass stdout= and stderr=")
    kind = "stdin" if lifeline is None else lifeline
    if kind == "stdin":
        proc = subprocess.Popen(_command(argv, windows_command), stdin=subprocess.PIPE,
                                stdout=stdout, stderr=stderr, env=_lifeline_env(env, "0"),
                                cwd=cwd, **_fds(extra_fds), **_created(suspended=suspended))
        proc.lifeline = proc.stdin
        return proc
    if kind == "fd":
        return _spawn_fd(argv, env=env, cwd=cwd, stdout=stdout, stderr=stderr,
                         windows_command=windows_command, extra_fds=extra_fds,
                         suspended=suspended)
    if kind == "watch":
        return _spawn_watched(argv, env=env, cwd=cwd, stdout=stdout, stderr=stderr,
                              windows_command=windows_command, extra_fds=extra_fds,
                              suspended=suspended)
    raise ValueError(f"lifeline must be one of {', '.join(LIFELINES)}, not {kind!r}")


def tie(args, /, **options) -> subprocess.Popen:
    """Start `args` with `options` and tie the child to this process's life.

    `args` and `options` are what `subprocess.Popen` takes, used as given (on Windows
    with one flag added, below): the child's process group, session, console,
    environment and pipes are the caller's choice and are never changed. With no `env`,
    or `env=None`, the child gets a copy of this process's environment, as `run` and
    `spawn` give it (`moxi._mark`, Programs named without a folder). The `Popen`
    is returned once the child is tied; it carries the lifeline as `lifeline`, an
    object with `close()`, as `spawn`'s child does. Closing it, or this process ending
    by any death, ends the child and its descendants. Keep the lifeline for as long as
    the child may run.

    POSIX: the watchdog `spawn(lifeline="watch")` starts watches the child and its
    descendants by pid and start time; on the lifeline's end it sends SIGTERM to them
    all and SIGKILL two seconds later to what is left. The `Popen` also carries the
    watchdog as `watchdog`. A watchdog that fails to start has the child and its
    descendants killed and `OSError` raised.

    Windows: the child is started by `Job.start` of a kill-on-close Job Object:
    suspended (`CREATE_SUSPENDED` is added to the caller's `creationflags`), put in the
    job and only then let run, so it and every process it starts are in the job from
    its first instruction, a launcher's real program included. The lifeline is the
    `Job`: `close()` or this process's death ends the job's processes. When the child
    can't be put in the job or let run, it is ended, the job closed and the error
    raised.
    """
    if options.get("env") is None:
        options["env"] = dict(os.environ)
    if _WINDOWS:
        from . import _win

        job = _win.Job(kill_on_close=True)
        try:
            proc = job.start(args, **options)
        except BaseException:
            job.close()
            raise
        proc.lifeline = job
        return proc
    proc = subprocess.Popen(args, **options)
    try:
        watchdog = _start_watchdog(proc)
    except BaseException:
        _kill_tree(proc)
        raise
    proc.lifeline = watchdog.stdin
    proc.watchdog = watchdog
    threading.Thread(target=watchdog.wait, name=f"moxi-watchdog-{watchdog.pid}",
                     daemon=True).start()
    return proc


class Handle:
    """A handle on one process, taken in the process that waits on it.

    `Handle.open(pid, started)` takes the system's handle first, then reads the
    process's start time with `identity` and raises `ProcessLookupError` when it
    is not `started`, so a pid the system has given to another process since
    never stands in for the process named. Linux holds a pidfd, macOS a kqueue
    watching the pid for its exit, and Windows a process handle. A Linux Python or
    kernel without pidfds holds nothing: the handle then polls the pid and its
    start time, signals by pid after reading the start time again, as on macOS,
    and has no `fileno()`. A handle is a context manager, and `close()` lets go
    of it.
    """

    def __init__(self, pid: int, started: float, *, fd: int | None = None,
                 kqueue=None, win_handle: int | None = None):
        self.pid = pid
        self.started = started
        self._fd = fd
        self._kqueue = kqueue
        self._win_handle = win_handle
        self._closed = False
        self._ended = False

    @classmethod
    def open(cls, pid: int, started: float | ProcId) -> Handle:
        """Take a handle on process `pid` and check that it started at `started`.

        `started` is a start time as `identity` reads it (a `ProcId` is taken for
        its start time). Raises `ProcessLookupError` when no process `pid` that
        started then is there, and `OSError` when the system gives no handle.
        """
        if isinstance(started, ProcId):
            started = started.started
        if not _a_pid(pid):
            raise ProcessLookupError(f"no process {pid!r}")
        fd, kqueue, win_handle = None, None, None
        if _WINDOWS:
            from . import _win

            win_handle = _win.process_handle(pid)
        elif sys.platform.startswith("linux"):
            fd = _pidfd_open(pid)
        elif sys.platform == "darwin":
            import select

            if not hasattr(select, "kqueue"):
                raise OSError("no process handle on this system")
            kqueue = select.kqueue()
            try:
                event = select.kevent(pid, filter=select.KQ_FILTER_PROC,
                                      flags=select.KQ_EV_ADD, fflags=select.KQ_NOTE_EXIT)
                kqueue.control([event], 0, 0)
            except BaseException:
                kqueue.close()
                raise
        else:
            raise OSError(f"no process handle on {sys.platform}")
        handle = cls(pid, float(started), fd=fd, kqueue=kqueue, win_handle=win_handle)
        found = identity(pid)
        if found is None or abs(found.started - handle.started) >= _START_TOLERANCE:
            handle.close()
            raise ProcessLookupError(
                f"process {pid} did not start at {handle.started}")  # noqa: MX7 -- a process identity value
        return handle

    def _check_open(self) -> None:
        if self._closed:
            raise ValueError("the handle is closed")

    def wait(self, timeout_s: float | None = None) -> bool:
        """Whether the process ended within `timeout_s` seconds (None: as long as
        it takes). Once it has ended, later calls answer True at once."""
        self._check_open()
        if self._ended:
            return True
        if timeout_s is not None and timeout_s < 0:
            timeout_s = 0.0
        if self._win_handle is not None:
            from . import _win

            timeout_ms = _win._INFINITE if timeout_s is None else int(timeout_s * 1000)
            self._ended = _win.wait_process(self._win_handle, timeout_ms)
        elif self._kqueue is not None:
            events = self._kqueue.control(None, 1, timeout_s)
            self._ended = bool(events) or not alive(ProcId(self.pid, self.started))
        elif self._fd is None:
            self._ended = self._poll(timeout_s)
        else:
            import select

            poller = select.poll()
            poller.register(self._fd, select.POLLIN)
            try:
                self._ended = bool(poller.poll(
                    None if timeout_s is None else int(timeout_s * 1000)))
            finally:
                poller.unregister(self._fd)
        return self._ended

    def _poll(self, timeout_s: float | None) -> bool:
        import time

        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        me = ProcId(self.pid, self.started)
        while alive(me):
            if deadline is not None and time.monotonic() >= deadline:
                return False
            left = _HANDLE_POLL if deadline is None else deadline - time.monotonic()
            time.sleep(max(0.0, min(_HANDLE_POLL, left)))
        return True

    def ended(self) -> bool:
        """Whether the process has ended, without waiting."""
        return self.wait(0)

    def end(self, grace_s: float = KILL_GRACE) -> None:
        """End the process: SIGTERM, then SIGKILL after `grace_s` on POSIX, and
        `TerminateProcess` on Windows. A process that has ended is left alone.
        On macOS, and on Linux without pidfds, the start time is read again
        before each signal, since there the signal goes by pid."""
        self._check_open()
        if self.ended():
            return
        if self._win_handle is not None:
            from . import _win

            try:
                _win.terminate_process(self._win_handle)
            except OSError:
                # It may have ended between the look above and the call, and Windows
                # refuses to end a process that has ended.
                if not self.wait(0):
                    raise
                return
            self.wait(KILL_GRACE)
            return
        import signal

        self._signal(signal.SIGTERM)
        if self.wait(grace_s):
            return
        self._signal(signal.SIGKILL)
        self.wait(5.0)

    def _signal(self, signum: int) -> None:
        import signal

        try:
            if self._fd is not None:
                signal.pidfd_send_signal(self._fd, signum)
            else:
                found = identity(self.pid)
                if found is None or abs(found.started - self.started) >= _START_TOLERANCE:
                    self._ended = True
                    return
                os.kill(self.pid, signum)
        except ProcessLookupError:
            self._ended = True

    def fileno(self) -> int:
        """The descriptor of the handle, where the system has one (Linux with
        pidfds, and macOS). Windows, and a Linux handle that polls, raise
        `OSError`: they hold no descriptor."""
        self._check_open()
        if self._kqueue is not None:
            return self._kqueue.fileno()
        if self._fd is not None:
            return self._fd
        if self._win_handle is not None:
            raise OSError("a Windows process handle has no file descriptor")
        raise OSError("a handle that polls its process has no file descriptor")

    def close(self) -> None:
        """Let go of the handle. The process named is not ended."""
        if self._closed:
            return
        self._closed = True
        if self._kqueue is not None:
            self._kqueue.close()
            self._kqueue = None
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
        if self._win_handle is not None:
            from . import _win

            _win.close_handle(self._win_handle)
            self._win_handle = None

    def __enter__(self) -> Handle:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001 - nothing can be done about it at collection
            pass


def _pidfd_open(pid: int) -> int | None:
    """A pidfd on process `pid`, or None when this Python or kernel has none."""
    import signal

    if not (hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal")):
        return None
    try:
        return os.pidfd_open(pid)
    except OSError as exc:
        import errno

        if exc.errno == errno.ENOSYS:
            return None
        raise


def _command(argv: Argv, windows_command: str | None):
    """What `Popen` is given: `windows_command` on Windows, otherwise the argv list.

    A set `windows_command` off Windows raises `ValueError`.
    """
    if windows_command is None:
        return _argv(argv)
    if not _WINDOWS:
        raise ValueError("windows_command is a Windows command line")
    if not isinstance(windows_command, str):
        raise TypeError("windows_command is one command line")
    return windows_command


def _fds(extra_fds: tuple[int, ...]) -> dict:
    """`Popen`'s `pass_fds` for `extra_fds`, or nothing when there are none."""
    return {"pass_fds": tuple(extra_fds)} if extra_fds else {}


def _created(*, suspended: bool) -> dict:
    """`Popen`'s `creationflags` for a child created suspended (Windows), or nothing."""
    return {"creationflags": _CREATE_SUSPENDED} if suspended else {}


def _spawn_fd(argv: Argv, *, env, cwd, stdout, stderr,
              windows_command: str | None = None,
              extra_fds: tuple[int, ...] = (), suspended: bool = False) -> subprocess.Popen:
    read_end, write_end = os.pipe()
    try:
        options: dict = _created(suspended=suspended)
        if _WINDOWS:
            import msvcrt

            handle = msvcrt.get_osfhandle(read_end)
            os.set_handle_inheritable(handle, True)
            child_env = _lifeline_env(env, str(handle))
            info = subprocess.STARTUPINFO()
            info.lpAttributeList = {"handle_list": [handle]}
            options["startupinfo"] = info
        else:
            child_env = _lifeline_env(env, str(read_end))
            options["pass_fds"] = (read_end, *extra_fds)
        proc = subprocess.Popen(_command(argv, windows_command), stdout=stdout,
                                stderr=stderr, env=child_env, cwd=cwd, **options)
    except BaseException:
        os.close(write_end)
        raise
    finally:
        os.close(read_end)
    proc.lifeline = open(write_end, "wb", buffering=0)
    return proc


def exec_env(lifeline_fd: int, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment for a program this process is about to exec into, holding a
    lifeline: the `spawn(..., lifeline="fd")` contract for a parent that becomes its
    child rather than starting one. POSIX only.

    `lifeline_fd` is the read end of a pipe whose write end another process holds (one
    this process forked before the exec, say). It is made inheritable, so it survives the
    exec, and named in `MOXI_LIFELINE_FD`; the program calls `moxi.proc.lifeline()` and
    stops when the holder closes the write end or dies. Close every other copy of the
    write end in this process first, or the program holds its own lifeline open.

    `env` is the program's whole environment, used as given (None: this process's) and
    left unchanged, with `MOXI_LIFELINE_FD` set and the start mark added when it lacks
    one, as `spawn` sets them. Pass the result to `os.execve`. On Windows, where an exec
    starts a new process, it raises `OSError`.
    """
    if _WINDOWS:
        raise OSError("exec_env is POSIX only: an exec on Windows starts a new process")
    os.set_inheritable(lifeline_fd, True)
    return _lifeline_env(env, str(lifeline_fd))


def _spawn_watched(argv: Argv, *, env, cwd, stdout, stderr,
                   windows_command: str | None = None,
                   extra_fds: tuple[int, ...] = (), suspended: bool = False) -> subprocess.Popen:
    if _WINDOWS:
        from . import _win

        proc = subprocess.Popen(_command(argv, windows_command), stdout=stdout,
                                stderr=stderr,
                                env=_lifeline_env(env, None), cwd=cwd,
                                creationflags=_CREATE_SUSPENDED)
        job = None
        try:
            job = _win.Job(kill_on_close=True)
            if suspended:
                job.assign(proc.pid)
            else:
                _join_job(proc, job)
        except BaseException:
            if job is not None:
                job.close()
            proc.kill()   # suspended, or out of a job: it never runs unwatched
            proc.wait()
            raise
        proc.lifeline = job
        return proc
    # The child stays in this process's group and session, as a plain child does, so
    # the terminal treats the two alike: a stop, Ctrl-C, a resize or a background read
    # reaches both. Nothing here moves the terminal's foreground group.
    proc = subprocess.Popen(_command(argv, windows_command), stdout=stdout,
                            stderr=stderr, env=_lifeline_env(env, None), cwd=cwd,
                            **_fds(extra_fds))
    try:
        watchdog = _start_watchdog(proc)
    except BaseException:
        _kill_tree(proc)
        raise
    proc.lifeline = watchdog.stdin
    proc.watchdog = watchdog
    # The watchdog is reaped as soon as it exits, so a long-running parent keeps no
    # ended watchdog for each child it watched. `wait` and `poll` still answer.
    threading.Thread(target=watchdog.wait, name=f"moxi-watchdog-{watchdog.pid}",
                     daemon=True).start()
    return proc


def _start_watchdog(proc: subprocess.Popen) -> subprocess.Popen:
    """Start the watchdog for `proc` and wait until it says it is watching.

    The watchdog sits in a session of its own, so no signal from this process's terminal
    (Ctrl-C, a stop, a hangup) reaches it: only the end of its stdin ends it. `-P`: the
    watchdog's directory is not put on its path, so no file there can stand in for moxi.
    Raises `OSError` when it can't be started or exits without saying it is ready.
    """
    import selectors
    import time

    from . import _watch
    from .paths import python

    ident = identity(proc.pid)
    if ident is None:
        if proc.poll() is None:
            raise OSError(f"can't read the start time of process {proc.pid}")
        started = 0.0  # it has ended already: a start time no process has
    else:
        started = ident.started
    # stderr has a pipe of its own: an interpreter may write to it before the ready
    # line (a warning, an import-time profile), and that must not hide the line.
    watchdog = subprocess.Popen(
        [str(python()), "-P", "-m", "moxi._watch", str(proc.pid), repr(started)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        cwd="/", start_new_session=True)
    said = b""
    err = b""
    late = False
    # A selector, not select.select: a descriptor numbered past 1024, in a process that
    # holds many, is out of select's range.
    waiting = None
    try:
        deadline = time.monotonic() + WATCH_START
        out = watchdog.stdout.fileno()
        waiting = selectors.DefaultSelector()
        waiting.register(out, selectors.EVENT_READ)
        waiting.register(watchdog.stderr.fileno(), selectors.EVENT_READ)
        # Read until the ready line, or to the end of what a failing watchdog writes
        # (a traceback's last line says why).
        while (waiting.get_map() and not said.startswith(_watch.READY)
               and len(said) < 65536):
            left = deadline - time.monotonic()
            if left <= 0:
                late = True
                break
            for key, _ in waiting.select(left):
                part = os.read(key.fd, 4096)
                if not part:
                    waiting.unregister(key.fd)
                elif key.fd == out:
                    said += part
                else:
                    err = (err + part)[-65536:]
        if said.startswith(_watch.READY):
            return watchdog
    except Exception as exc:
        _end_watchdog(watchdog)
        if isinstance(exc, OSError):
            raise
        raise OSError(f"the watchdog for process {proc.pid} did not start: {exc}") from exc
    except BaseException:
        _end_watchdog(watchdog)
        raise
    finally:
        if waiting is not None:
            waiting.close()
        watchdog.stdout.close()
        watchdog.stderr.close()
    _end_watchdog(watchdog)
    lines = (err.decode(errors="replace").strip().splitlines()
             or said.decode(errors="replace").strip().splitlines())
    if lines:
        why = lines[-1]
    elif late:
        why = f"it said nothing within {WATCH_START:g} seconds"
    else:
        why = f"it exited with status {watchdog.returncode}"
    raise OSError(f"the watchdog for process {proc.pid} did not start: {why}")


def _end_watchdog(watchdog: subprocess.Popen) -> None:
    if watchdog.poll() is None:
        watchdog.kill()
    watchdog.wait()
    watchdog.stdin.close()


def _kill_tree(proc: subprocess.Popen) -> None:
    """End a child and its descendants at once with `end_tree` (no grace), the child
    first so it starts no more, and reap the child."""
    root = identity(proc.pid)
    if root is not None:
        end_tree(root, grace_s=0, reap=False)
    if proc.poll() is None:
        proc.kill()
    proc.wait()


def _spawn_detached(argv: Argv, *, env, cwd, output,
                    windows_command: str | None = None,
                    extra_fds: tuple[int, ...] = (), suspended: bool = False) -> int:
    out = os.open(os.devnull, os.O_WRONLY) if output is None else _output_file(output)
    try:
        common = dict(stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                      env=_lifeline_env(env, None), cwd=cwd)
        command = _command(argv, windows_command)
        if not _WINDOWS:
            proc = subprocess.Popen(command, start_new_session=True, **common,
                                    **_fds(extra_fds))
        else:
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            if suspended:
                flags |= _CREATE_SUSPENDED
            try:
                proc = subprocess.Popen(
                    command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                    **common)
            except PermissionError:
                # This process is in a job that forbids breaking away; the child then
                # stays in that job, as any child of this process would.
                proc = subprocess.Popen(command, creationflags=flags, **common)
    finally:
        os.close(out)
    # The new child is started before the old ones are polled: a pid is free for reuse
    # only once its child is reaped, and the reap below keeps that child's code, so a new
    # child can only get a pid whose earlier code is already kept.
    with _detached_guard:
        still = []
        for child in _detached:
            code = child.poll()
            if code is None:
                still.append(child)
            else:
                _keep_code(child.pid, code)
        still.append(proc)
        _detached[:] = still
    return proc.pid


def _keep_code(pid: int, code: int) -> None:
    """Keep an ended detached child's code until `status` reads it. Past the bound the
    oldest unread code is dropped. The caller holds `_detached_guard`."""
    _codes.append((pid, code))
    while len(_codes) > CODES_KEPT:
        _codes.popleft()


def status(pid: int) -> int | None:
    """How a child this process started with `spawn(..., detached=True)` ended.

    None while it runs; its exit code once it has ended, read by `Popen.poll()` on the
    `Popen` `spawn` kept, which also reaps it. On POSIX a negative code -N means signal N
    ended it; on Windows the code is the process's own exit code. The first call that
    returns a code forgets the child: a later call for that pid raises `LookupError`
    (unless a later detached child has the pid by then, below), and so does a call for
    any pid this process did not start detached. For another process's liveness use
    `identity` and `alive`.

    An ended child's code is kept until `status` returns it, and no ended child stays a
    zombie past this process's next detached `spawn`, which reaps every ended one and
    keeps its code. For one pid, children are answered in the order they were started: a
    reaped child's pid is free, so a later detached child can get it while the earlier
    code is unread; the earlier code comes first, then the later child's state. A caller
    that reads its children oldest first, or each before it starts the next, always
    reads its own child's end.

    The kept codes are one table for the whole process, shared by every caller of
    `spawn(..., detached=True)` in it, and the order holds only among the children one
    caller reads. A caller that shares the process with another user of detached
    children must read every child it starts, or a later child of the other caller that
    gets the same pid is answered with its unread code first.

    At most `CODES_KEPT` (1024) unread codes are held, oldest dropped first. A dropped
    code is lost: its `status` answers as if it never existed, or by the pid's later
    child when one is kept. A caller that reads each child it starts never reaches the
    bound.

    The code is `Popen`'s own. In a process that reaps its children itself
    (`os.waitpid(-1, ...)`, or SIGCHLD ignored), a child it took reads 0. With SIGCHLD
    ignored a pid can come back while its earlier `Popen` is still kept; the pid's oldest
    kept `Popen` is polled first.
    """
    if isinstance(pid, int) and not isinstance(pid, bool):
        with _detached_guard:
            for position, (kept, code) in enumerate(_codes):
                if kept == pid:
                    del _codes[position]
                    _release_job(pid)
                    return code
            for position, child in enumerate(_detached):
                if child.pid == pid:
                    code = child.poll()
                    if code is not None:
                        del _detached[position]
                        _release_job(pid)
                    return code
    raise LookupError(f"process {pid!r} is not a detached child of this process whose "
                      f"status is still unread")


def _release_job(pid: int) -> None:
    """Let go of the Windows cap job a detached child `pid` ran in, once its end is read.
    The caller holds `_detached_guard`."""
    job = _cap_jobs.pop(pid, None)
    if job is not None:
        job.close()


#: The most unread exit codes of ended detached children `status` keeps.
CODES_KEPT = 1024

# Detached children this process started and has not yet seen end, oldest first. Each
# `spawn(..., detached=True)` polls them, so one that has ended is reaped (no zombie is
# left) without this process ever waiting for one, and its code moves to `_codes`.
_detached: list[subprocess.Popen] = []
# The codes of ended detached children no `status` call has returned yet, as (pid, code),
# in the order they were seen to end, which for one pid is the order they were started.
_codes: deque[tuple[int, int]] = deque()
_detached_guard = threading.Lock()


def _argv(argv: Argv) -> list[str]:
    if isinstance(argv, (str, bytes)):
        raise TypeError("argv is a sequence of arguments, not one string")
    return [os.fspath(part) for part in argv]


def _lifeline_env(env: Mapping[str, str] | None, value: str | None) -> dict[str, str]:
    """A child's whole environment: `env` (None: this process's) with `MOXI_LIFELINE_FD`
    set to `value`, or taken out when `value` is None, and with the start mark
    (`moxi._mark`) added when it lacks one. On Windows, where names are the same whatever
    their case, every spelling of the name is taken out first."""
    child = _mark.marked(env)
    if _WINDOWS:
        for name in [name for name in child if name.upper() == LIFELINE_ENV]:
            del child[name]
    else:
        child.pop(LIFELINE_ENV, None)
    if value is not None:
        child[LIFELINE_ENV] = value
    return child


# -- in a child --------------------------------------------------------------------------

# What `lifeline()` read from `MOXI_LIFELINE_FD` (None: it was unset), kept from its first
# call; `_UNREAD` until then.
_UNREAD = object()
_lifeline_value: object = _UNREAD


def _lifeline_number(value: str | None) -> int | None:
    """The number a `MOXI_LIFELINE_FD` value names: a non-negative decimal integer in
    ASCII digits, nothing around it. None for anything else."""
    if value is None or not (value.isascii() and value.isdigit()):
        return None
    return int(value)


def lifeline_kind() -> str | None:
    """Which lifeline `spawn` gave this process: `"stdin"`, `"fd"`, or None.

    It reads `MOXI_LIFELINE_FD` and nothing else, never stdin, and checks no file
    descriptor is open: `0` is `"stdin"`, any other non-negative decimal integer `"fd"`,
    and an unset or malformed value None. None means no lifeline this process can know
    of: its parent is outside Moxi, or started it with `lifeline="watch"` or
    `detached=True`, or is a Moxi from before the stdin lifeline set the variable (its
    stdin child reads None). Once `lifeline()` has run it answers from what that call
    read, since `lifeline()` takes the variable out of the environment, so a call after
    `lifeline()` gives the same answer as one before. A module that wants to know reads
    this, not the variable.
    """
    value = os.environ.get(LIFELINE_ENV) if _lifeline_value is _UNREAD else _lifeline_value
    number = _lifeline_number(value)
    if number is None:
        return None
    return "stdin" if number == 0 else "fd"


def lifeline(on_close: Callable[[], None] | None = None) -> None:
    """Stop this process when its parent goes: call this once, early, in a Moxi child.

    The lifeline is the pipe named by `MOXI_LIFELINE_FD` (a child started with
    `spawn(..., lifeline="fd")`), else stdin: stdin when the variable is unset, empty or
    `0`, on every OS (on Windows `0` is never taken for a handle; any other value is
    one). A daemon thread reads it until EOF, which comes when the parent closes it or
    dies. Then it calls `on_close`; by default it interrupts the main thread (SIGINT on
    POSIX, so a `KeyboardInterrupt` there unless SIGINT is ignored) and, if the process
    is still running five seconds later, ends it with exit status 1.

    The variable is removed from this process's environment, so a process it starts in
    turn does not take the pipe for its own. What the first call read is kept:
    `lifeline_kind()` answers from it, and a later call holds the same lifeline again
    rather than stdin. A value that is not a non-negative decimal integer raises
    `ValueError`, since no lifeline can be held by it.
    """
    global _lifeline_value
    value = os.environ.pop(LIFELINE_ENV, None)
    if _lifeline_value is _UNREAD:
        _lifeline_value = value
    value = _lifeline_value
    if not value:
        fd = 0
    else:
        number = _lifeline_number(value)
        if number is None:
            raise ValueError(f"{LIFELINE_ENV} is {value!r}, not a file descriptor or "
                             "handle")
        if number == 0:
            fd = 0
        elif _WINDOWS:
            import msvcrt

            fd = msvcrt.open_osfhandle(number, os.O_RDONLY)
        else:
            fd = number
    thread = threading.Thread(target=_hold, args=(fd, on_close), name="moxi-lifeline",
                              daemon=True)
    thread.start()


def _hold(fd: int, on_close: Callable[[], None] | None) -> None:
    while True:
        try:
            if not os.read(fd, 4096):
                break
        except OSError:
            break
    if on_close is not None:
        on_close()
        return
    import time

    _interrupt_main()
    time.sleep(EXIT_GRACE)
    os._exit(1)


def _interrupt_main() -> None:
    """Raise `KeyboardInterrupt` in the main thread, even one blocked in a system call.

    POSIX: a real SIGINT sent to the main thread, which breaks a blocking call such as a
    sleep or a read (`_thread.interrupt_main` only sets a flag the thread sees once the
    call returns). Windows: SIGINT raised in this thread, which runs Python's handler: it
    sets the flag and the event a sleep there waits on (`_thread.interrupt_main` sets only
    the flag, so a sleeping main thread slept on). Where Python doesn't handle SIGINT
    (it is ignored or left to the system), nothing is raised, as `interrupt_main` would
    raise nothing there.
    """
    if _WINDOWS:
        import signal

        if callable(signal.getsignal(signal.SIGINT)):
            signal.raise_signal(signal.SIGINT)
        return
    import signal

    signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)


# -- identity ----------------------------------------------------------------------------

@dataclass(frozen=True)
class ProcId:
    """A process named by its pid and its start time, in seconds since the epoch."""

    pid: int
    started: float


def identity(pid: int) -> ProcId | None:
    """The process `pid` as a `ProcId`, or None when there is no such process (or it
    can't be read). On Windows an ended process can still be named while a handle on
    it is open, and `alive` says whether it runs."""
    if pid <= 0:
        return None
    import psutil

    try:
        return ProcId(pid, psutil.Process(pid).create_time())
    except psutil.Error:
        return None


def alive(proc: ProcId) -> bool:
    """Whether the process `proc` names is still running: its pid exists, started at the
    same time (so a pid given to another process since never matches) and has not ended
    (a child that ended and was not yet reaped by its parent is not alive).

    "The same time" is within a second: a start time is the boot time plus the
    ticks since, and the boot time read moves when the wall clock is adjusted (NTP), so
    two reads of one process's start time can differ.

    On Windows psutil can still list a process that has exited while some handle on it
    is open, and it has no zombie status, so the process is also read through a handle
    of this call's own, opened first: one the system has signalled ended is not alive.
    Where this account may not open the process, psutil's reading stands.
    """
    if proc.pid <= 0:
        return False
    if not _WINDOWS:
        return _listed_alive(proc)
    from . import _win

    try:
        handle = _win.wait_handle(proc.pid)
    except ProcessLookupError:
        return False
    if handle is None:
        return _listed_alive(proc)
    try:
        return _listed_alive(proc) and not _win.wait_process(handle, 0)
    except OSError:
        return True
    finally:
        _win.close_handle(handle)


def _listed_alive(proc: ProcId) -> bool:
    """`alive` as psutil reads it: the pid is listed, started at `proc`'s time and is no
    zombie."""
    import psutil

    try:
        found = psutil.Process(proc.pid)
        return (abs(found.create_time() - proc.started) < _START_TOLERANCE
                and found.status() != psutil.STATUS_ZOMBIE)
    except psutil.Error:
        return False


def children(proc: ProcId) -> list[ProcId] | None:
    """The live direct children of the process `proc` names, ordered by start time, then
    pid: `[]` when it has none, None when that can't be told.

    A child is a process whose parent pid is `proc`'s pid and whose start time is not
    earlier than the parent's: psutil's `Process.children()` reads the process table
    (`/proc` on Linux, the kernel's process list on macOS, a Toolhelp snapshot on
    Windows) and keeps only such children, so a process that names an earlier holder of
    the pid as its parent is left out (Windows never reparents, so that happens there).
    A child that ended and was not yet reaped (a zombie), or that ends while the read
    runs, is left out, as `alive` reads it ended. Grandchildren are not listed: call
    `children` on each child. On Linux and macOS a process whose parent ended is listed
    under its new parent (init or a subreaper); on Windows it is listed under no one.

    None when `proc` names no live process (`alive` is false before or after the walk,
    so a pid given to another process while the read runs never lists that process's
    children, and a pid that is not a positive `int` gives None), and when the system
    refuses a child's start time or the process table can't be read: leaving such a
    child out could read a busy parent as idle. It raises no psutil error. Each call
    walks the whole process table once.
    """
    if not _a_pid(proc.pid) or not alive(proc):
        return None
    import psutil

    try:
        found = psutil.Process(proc.pid).children()
    except psutil.Error:
        return None
    listed = []
    for child in found:
        try:
            if child.status() == psutil.STATUS_ZOMBIE:
                continue
            listed.append(ProcId(child.pid, child.create_time()))
        except psutil.NoSuchProcess:
            continue
        except psutil.Error:
            return None
    if not alive(proc):
        return None
    return sorted(listed, key=lambda item: (item.started, item.pid))


def end_tree(root: ProcId, *, grace_s: float | None = None, reap: bool = True) -> None:
    """End the process `root` names and every descendant, on every system: TERM first,
    then KILL to whatever is left after `grace_s` seconds (`KILL_GRACE` when None).
    Nothing is signalled when `root`'s pid no longer names that process, so a pid given
    to another process since is never touched.

    On Linux and macOS a root that leads its own process group (a detached or headless
    start) has its group signalled too, for a member that left the tree; on Windows
    each descendant found from the pid is ended, the root first so it starts no more.
    With `reap` false, a root that is this process's child is left for its caller to
    read; else it is reaped, so it leaves no zombie that reads alive."""
    import time

    import psutil

    if not alive(root):
        return
    grace_s = KILL_GRACE if grace_s is None else grace_s
    try:
        top = psutil.Process(root.pid)
        below = top.children(recursive=True)
    except psutil.Error:
        top, below = None, []
    members = ([top] if top is not None else []) + below
    if not _WINDOWS:
        _signal_group(root.pid, _sig("SIGTERM"))
    for item in members:
        _quiet(item.terminate)
    deadline = time.monotonic() + grace_s

    def left() -> bool:
        return alive(root) or any(_quiet(item.is_running) for item in below)

    while time.monotonic() < deadline and left():
        time.sleep(0.05)
    if not _WINDOWS and left():
        _signal_group(root.pid, _sig("SIGKILL"))
    for item in ([top] if top is not None and alive(root) else []) + below:
        _quiet(item.kill)
    if reap and not _WINDOWS:
        try:
            os.waitpid(root.pid, os.WNOHANG)
        except (ChildProcessError, OSError):
            pass


def _quiet(call):
    """`call()`, or None when the process it reads has gone."""
    import psutil

    try:
        return call()
    except psutil.Error:
        return None


# -- environment and command line ---------------------------------------------------------

def process_env(pid: int) -> dict[str, str] | None:
    """The environment of process `pid`, or None when it can't be read.

    Linux reads `/proc/<pid>/environ` and macOS asks the kernel for the process's
    arguments (`sysctl` with `KERN_PROCARGS2`), which answers only for a process of the
    same user; both read the environment the process started with, so a variable it set
    or removed itself since is not seen. Windows asks psutil, which reads the process's
    current environment, so a variable it set or removed since it started is seen there,
    and which is refused another account's processes and protected ones. Any other
    system returns None. A process that is gone, or one the system won't show, returns
    None everywhere.

    On Linux and macOS an entry without `=` is skipped and bytes that are not UTF-8 are
    replaced. Names keep the case the process holds them in; Windows compares them
    without case.
    """
    if not _a_pid(pid):
        return None
    try:
        return _env(pid)
    except OSError:
        return None


def cmdline(pid: int) -> list[str] | None:
    """The command line of process `pid` as the system shows it, or None when it can't be
    read: one string per argument, the first being the program as it was started or the
    title the process gave itself since.

    Linux reads `/proc/<pid>/cmdline`, which the system shows for every account's
    processes. macOS asks the kernel (`sysctl` with `KERN_PROCARGS2`), which answers only
    for a process of the same user. Windows asks psutil, which is refused another
    account's processes and protected ones. A process that is gone gives None.
    """
    if not _a_pid(pid):
        return None
    try:
        return _cmdline(pid)
    except OSError:
        return None


def lower_priority() -> bool:
    """Lower the calling process's priority: nice 10 on Linux and macOS, the below-normal
    priority class on Windows. A process that already runs at that priority or a lower one
    is left as it is, so this never raises one.

    Returns whether the process runs at that priority or a lower one now. False means the
    system refused, and the process goes on as it was; nothing is raised. A process
    started afterwards inherits the priority, on every system; one already running keeps
    its own. A process can't be sure of getting its old priority back, so call this only
    in one whose remaining work may all run slower.
    """
    if _WINDOWS:
        from . import _win

        try:
            return _win.lower_priority()
        except OSError:
            return False
    try:
        for thread in _own_threads():
            try:
                if os.getpriority(os.PRIO_PROCESS, thread) < _LOWERED_NICE:
                    os.setpriority(os.PRIO_PROCESS, thread, _LOWERED_NICE)
            except ProcessLookupError:
                pass  # a thread that has ended since it was listed
        return os.getpriority(os.PRIO_PROCESS, 0) >= _LOWERED_NICE
    except OSError:
        return False


def _own_threads() -> list[int]:
    """The ids `os.setpriority` takes to reach all of this process: on Linux, where the
    nice value is each thread's own, its threads; elsewhere 0, the process itself."""
    if sys.platform != "linux":
        return [0]
    try:
        return [int(name) for name in os.listdir("/proc/self/task")]
    except OSError:
        return [0]


def _a_pid(pid) -> bool:
    return not isinstance(pid, bool) and isinstance(pid, int) and pid > 0


def _env(pid: int) -> dict[str, str]:
    """`process_env`'s read on every system, Windows through psutil, raising instead of
    answering None: `ProcessLookupError` when there is no such process (gone, or ended
    and not yet reaped), `PermissionError` when the system refuses it, any other `OSError`
    for a read that failed."""
    if sys.platform.startswith("linux"):
        return _linux_read_env(pid, "/proc")
    if sys.platform == "darwin":
        return _pairs(_procargs2_parts(_mac_procargs(pid))[1])
    if _WINDOWS:
        return dict(_psutil_read(pid, "environ"))
    raise OSError(f"no reader of another process's environment on {sys.platform}")


def _cmdline(pid: int) -> list[str]:
    """`cmdline`'s read, raising as `_env` does."""
    if sys.platform.startswith("linux"):
        return _linux_cmdline(pid, "/proc")
    if sys.platform == "darwin":
        return _procargs2_parts(_mac_procargs(pid))[0]
    if _WINDOWS:
        return list(_psutil_read(pid, "cmdline"))
    raise OSError(f"no reader of another process's command line on {sys.platform}")


def _linux_read_env(pid: int, root: str) -> dict[str, str]:
    raw = _linux_file(pid, root, "environ")
    # A zombie reads as an empty environment; it has ended, so it is gone.
    if not raw and _linux_ended(pid, root):
        raise ProcessLookupError(f"process {pid} has ended")
    return _pairs(raw.split(b"\0"))


def _linux_cmdline(pid: int, root: str = "/proc") -> list[str]:
    raw = _linux_file(pid, root, "cmdline")
    # A zombie, like a kernel thread, reads as an empty command line.
    if not raw and _linux_ended(pid, root):
        raise ProcessLookupError(f"process {pid} has ended")
    parts = raw.split(b"\0")
    # Each argument ends with a NUL; a process that wrote a title over its arguments may
    # leave a run of them.
    while parts and not parts[-1]:
        parts.pop()
    return [part.decode("utf-8", "replace") for part in parts]


def _linux_file(pid: int, root: str, name: str) -> bytes:
    try:
        with open(os.path.join(root, str(pid), name), "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        raise ProcessLookupError(f"process {pid} is gone") from None
    except ProcessLookupError:
        raise
    except OSError as exc:
        # A read of a process that ended while it was open fails with ESRCH.
        if exc.errno == _ESRCH:
            raise ProcessLookupError(f"process {pid} is gone") from None
        raise


_ESRCH = 3


def _linux_ended(pid: int, root: str) -> bool:
    """Whether `pid` has ended (a zombie, or gone) by its `stat` file's state."""
    try:
        with open(os.path.join(root, str(pid), "stat"), "rb") as fh:
            stat = fh.read()
    except OSError:
        return True
    # The state follows the command name, which is in parentheses and may hold any byte.
    state = stat[stat.rfind(b")") + 1:].split()[:1]
    return state in ([b"Z"], [b"X"], [b"x"])


def _psutil_read(pid: int, what: str):
    """psutil's `Process(pid).<what>()`, its errors as `_env` raises them."""
    import psutil

    try:
        return getattr(psutil.Process(pid), what)()
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        raise ProcessLookupError(f"process {pid} is gone") from None
    except psutil.AccessDenied:
        raise PermissionError(f"the system refuses reading process {pid}") from None
    except psutil.Error as exc:
        raise OSError(f"process {pid} can't be read: {exc}") from None


def _mac_procargs(pid: int) -> bytes:
    """The kernel's `KERN_PROCARGS2` answer for `pid`, raising as `_env` does."""
    import ctypes
    import ctypes.util

    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        sysctl = libc.sysctl
    except (OSError, AttributeError) as exc:
        raise OSError(f"sysctl can't be called: {exc}") from None
    sysctl.argtypes = (ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                       ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t)
    sysctl.restype = ctypes.c_int
    # The largest argument area a process may have, which bounds what PROCARGS2 returns.
    mib = (ctypes.c_int * 2)(_CTL_KERN, _KERN_ARGMAX)
    argmax = ctypes.c_int(0)
    size = ctypes.c_size_t(ctypes.sizeof(argmax))
    if sysctl(mib, 2, ctypes.byref(argmax), ctypes.byref(size), None, 0) != 0:
        raise OSError(ctypes.get_errno(), "sysctl KERN_ARGMAX failed")
    if argmax.value <= 0:
        raise OSError("sysctl KERN_ARGMAX gave no size")
    buffer = ctypes.create_string_buffer(argmax.value)
    size = ctypes.c_size_t(argmax.value)
    mib = (ctypes.c_int * 3)(_CTL_KERN, _KERN_PROCARGS2, pid)
    if sysctl(mib, 3, buffer, ctypes.byref(size), None, 0) != 0:
        code = ctypes.get_errno()
        # The kernel answers EINVAL both for a gone pid and for another user's process.
        if code == _ESRCH or not _exists(pid):
            raise ProcessLookupError(f"process {pid} is gone")
        raise PermissionError(code, f"the system refuses reading process {pid}")
    return buffer.raw[:size.value]


def _exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True  # another user's: it exists
    return True


# macOS's sysctl names: <sys/sysctl.h>.
_CTL_KERN = 1
_KERN_ARGMAX = 8
_KERN_PROCARGS2 = 49
#: The size of a pointer in a 64-bit process, the boundary the path is padded to.
_POINTER = 8


def _procargs2_path(raw: bytes) -> str:
    """The path a program was started by, a link's own path where it was one, in a
    `KERN_PROCARGS2` answer (`_procargs2_parts` gives its layout)."""
    return raw[4:].split(b"\0", 1)[0].decode("utf-8", "surrogateescape")


def _procargs2_parts(raw: bytes) -> tuple[list[str], list[bytes]]:
    """The arguments and the environment's entries in a `KERN_PROCARGS2` answer. Raises
    `OSError` for an answer cut short.

    Its layout: `argc` as a C int; the executable's path, NUL-terminated, then NUL
    padding to a pointer-size boundary counted from the path's start; the `argc`
    arguments, each NUL-terminated; the environment's entries, each NUL-terminated, ended
    by an empty string; then strings the system keeps for itself, which are not the
    environment.
    """
    short = OSError("the kernel's answer for the process is cut short")
    width = 4
    if len(raw) < width:
        raise short
    argc = int.from_bytes(raw[:width], sys.byteorder, signed=True)
    if argc < 0:
        raise short
    position = raw.find(b"\0", width)
    if position < 0:
        raise short
    # The path is padded with NULs to a pointer-size boundary from its start; only that
    # padding is skipped, so an empty argv[0] after it is still read as an argument. Fewer
    # NULs than that rule asks for means another layout: then every NUL is padding.
    nuls = 0
    while position + nuls < len(raw) and raw[position + nuls] == 0:
        nuls += 1
    padded = width + _round_up(position + 1 - width, _POINTER)
    position = padded if position + nuls >= padded else position + nuls
    args = []
    for _ in range(argc):
        end = raw.find(b"\0", position)
        if end < 0:
            raise short
        args.append(raw[position:end].decode("utf-8", "replace"))
        position = end + 1
    entries = []
    while position < len(raw):
        end = raw.find(b"\0", position)
        if end < 0:
            end = len(raw)
        if end == position:
            break  # the empty string that ends the environment
        entries.append(raw[position:end])
        position = end + 1
    return args, entries


def _round_up(n: int, to: int) -> int:
    return -(-n // to) * to


# -- parent ------------------------------------------------------------------------------

def parent(pid: int) -> int | None:
    """The pid of process `pid`'s parent, or None when it can't be read.

    A pid that is gone, can't be read, or is not a positive `int` gives None. A process
    with no parent the reader can see gives the 0 the system gives: Linux's pid 1 and
    `kthreadd`, a process whose parent is outside the reader's pid namespace, and macOS's
    `launchd`. So 0 means no parent is visible, and None means no answer.

    Linux reads `/proc/<pid>/stat`. macOS asks the kernel (`sysctl` with
    `KERN_PROC_PID`), which answers for any user's process. Windows walks a snapshot of
    the process list (Toolhelp). Standard library only, so no psutil import.

    On Linux and macOS a child whose parent ended reads its new parent (init, or a
    subreaper). Windows never reparents: the pid named is the parent's at the child's
    start, and that parent may have ended since and its pid been given to another
    process. A caller that must know the parent pairs this with `identity` and compares
    start times: a process started after the child is not its parent.
    """
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None
    if sys.platform.startswith("linux"):
        return _linux_parent(pid)
    if sys.platform == "darwin":
        return _mac_parent(pid)
    if _WINDOWS:
        return _windows_parent(pid)
    return None


def _linux_parent(pid: int, root: str = "/proc") -> int | None:
    try:
        with open(os.path.join(root, str(pid), "stat"), "rb") as fh:
            stat = fh.read()
    except OSError:
        return None
    # The command name is in parentheses and may hold spaces and parentheses, so the
    # fields are counted from the last ")": the state, then the parent's pid.
    fields = stat[stat.rfind(b")") + 1:].split()
    try:
        return int(fields[1])
    except (IndexError, ValueError):
        return None


# macOS's `struct kinfo_proc` of a 64-bit process (x86_64 and arm64): its size, and the
# offsets of `kp_proc.p_pid` and `kp_eproc.e_ppid`, both 32-bit ints.
_KERN_PROC = 14
_KERN_PROC_PID = 1
_KINFO_PROC_SIZE = 648
_KINFO_PID_AT = 40
_KINFO_PPID_AT = 560


def _mac_parent(pid: int) -> int | None:
    import ctypes
    import ctypes.util

    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        sysctl = libc.sysctl
    except (OSError, AttributeError):
        return None
    sysctl.argtypes = (ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                       ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t)
    sysctl.restype = ctypes.c_int
    mib = (ctypes.c_int * 4)(_CTL_KERN, _KERN_PROC, _KERN_PROC_PID, pid)
    buffer = ctypes.create_string_buffer(_KINFO_PROC_SIZE)
    size = ctypes.c_size_t(_KINFO_PROC_SIZE)
    if sysctl(mib, 4, buffer, ctypes.byref(size), None, 0) != 0:
        return None
    return _kinfo_parent(buffer.raw[:size.value], pid)


def _kinfo_parent(raw: bytes, pid: int) -> int | None:
    """The parent's pid in a `KERN_PROC_PID` answer for `pid`. An empty answer is a gone
    pid. Any other size, or a `p_pid` that is not `pid`, is a layout other than the one
    named above, and gives None rather than a wrong number."""
    if len(raw) != _KINFO_PROC_SIZE:
        return None

    def field(position: int) -> int:
        return int.from_bytes(raw[position:position + 4], sys.byteorder, signed=True)

    if field(_KINFO_PID_AT) != pid:
        return None
    return field(_KINFO_PPID_AT)


def _windows_parent(pid: int) -> int | None:
    parents = _windows_parents()
    return None if parents is None else parents.get(pid)


def _windows_parents() -> dict[int, int] | None:
    """Every process's parent pid from one Toolhelp snapshot, or None when no snapshot
    could be taken."""
    import ctypes
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):  # PROCESSENTRY32W
        _fields_ = [("dwSize", w.DWORD), ("cntUsage", w.DWORD),
                    ("th32ProcessID", w.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", w.DWORD), ("cntThreads", w.DWORD),
                    ("th32ParentProcessID", w.DWORD), ("pcPriClassBase", w.LONG),
                    ("dwFlags", w.DWORD), ("szExeFile", w.WCHAR * 260)]

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    except OSError:
        return None
    snapshot_of = kernel32.CreateToolhelp32Snapshot
    snapshot_of.argtypes = (w.DWORD, w.DWORD)
    snapshot_of.restype = w.HANDLE
    first, following = kernel32.Process32FirstW, kernel32.Process32NextW
    for call in (first, following):
        call.argtypes = (w.HANDLE, ctypes.POINTER(Entry))
        call.restype = w.BOOL
    kernel32.CloseHandle.argtypes = (w.HANDLE,)
    kernel32.CloseHandle.restype = w.BOOL
    snapshot = snapshot_of(_TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return None
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        parents = {}
        found = first(snapshot, ctypes.byref(entry))
        while found:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            found = following(snapshot, ctypes.byref(entry))
        return parents
    finally:
        kernel32.CloseHandle(snapshot)


_TH32CS_SNAPPROCESS = 0x00000002


def _pairs(entries) -> dict[str, str]:
    env: dict[str, str] = {}
    for item in entries:
        key, sep, value = item.partition(b"=")
        if sep and key:
            env[key.decode("utf-8", "replace")] = value.decode("utf-8", "replace")
    return env


# The cap's names, from `moxi._cap`, `moxi._kills` and `moxi._reap`, loaded at their
# first use so that importing this module stays cheap.
_CAP_NAMES = {"Cap": "_cap", "CapError": "_cap", "CapPlan": "_cap", "HeldCap": "_cap",
              "KillLog": "_kills", "MemoryKill": "_kills", "MemoryKills": "_kills",
              "Policy": "_cap", "SuggestedCap": "_cap", "cap_plan": "_cap",
              "cap_policy": "_cap", "capped_argv": "_cap", "capped_here": "_cap",
              "memory_kills": "_kills", "suggested_cap": "_cap", "Reaped": "_reap",
              "reap": "_reap"}


def __getattr__(name: str):
    where = _CAP_NAMES.get(name)
    if where is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    return getattr(importlib.import_module(f".{where}", __package__), name)


__all__ = ["LIFELINE_ENV", "RUN_TAG_ENV", "CODES_KEPT", "CAP_START_S", "ENDED_EXIT",
           "ENDED_WATCH", "ENDED_DEADLINE", "TerminalRun", "NoTerminal", "terminal_here",
           "plain_text", "ProcId", "Stop", "Stopped", "run",
           "spawn", "tie", "Handle", "exec_env", "lifeline", "lifeline_kind",
           "last_interrupt", "identity",
           "alive", "children", "end_tree", "process_env", "cmdline", "lower_priority",
           "status", "parent",
           "Cap",
           "CapError", "CapPlan", "HeldCap", "KillLog", "MemoryKill", "MemoryKills",
           "Policy", "Reaped", "SuggestedCap", "cap_plan",
           "cap_policy", "capped_argv", "capped_here", "memory_kills", "reap",
           "suggested_cap"]
