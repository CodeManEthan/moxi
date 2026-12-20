"""A wrapper's window: the harness CLI the person sits in, run as the wrapper's child.

`moxi-comms-opencode --window` runs one (`opencode_window.OpenCodeWindow`). The Codex
window is turns' now (its Codex host opens it); this is the lifecycle comms keeps for the
harness whose delivery is still its own.

One rule governs the window's lifecycle. **The wrapper alone owns the window, and it
knows why every window ends.** Before it ends a window for a reason of its own (the
server connection is lost, or the wrapper is stopping) it records that cause on the
window. A window that exits with no cause recorded, while the generation it was opened
on still answers, was closed by the person, and the wrapper then stops, so the identity
goes offline. A window opens only on the current generation, once that generation is
ready. Every wait has a deadline, and every give-up exits loudly with its reason.

Everything here runs on the main thread, so with one thread both recording causes and
sending signals, the cause is always recorded before the signal is sent. A window is
started through the core's `moxi.proc.tie`: it and everything it starts end when the
wrapper does, by any death, and once a window has ended its lifeline is closed, so
nothing it left runs on.

On Windows a console has no job control. The window is a plain child in the wrapper's
console, tied the same way; the wrapper ignores Ctrl-C while it runs (the console sends
it to both, and it is the window's), ends it by closing its lifeline once the cause is
recorded, and when the console's window is closed acts on its last window in two cases.
A running window with no cause gets "console closed" and its lifeline is closed. An
exited window with no cause gets "console closed" only when the handler runs within
`GENERATION_CHECK_WAIT` of the wrapper first observing its exit, and its lifeline stays
closed. A window that already has a cause, or whose observed exit is older, is left
alone (`console_closed`).
"""

from __future__ import annotations

import contextlib
import logging
import os
import signal
import subprocess
import sys
import threading
import time

from moxi import proc as moxi_proc

from . import terminal
from .opencode_server import release
from .terminal import TERM_GRACE
from .terminal import (ENTER_ALT_SCREEN, JOB_CONTROL_SIGNALS, LEAVE_ALT_SCREEN,
                       RESTORE_SCREEN, SHOW_CURSOR, WINDOWS, in_terminal_foreground,
                       terminal_fd)

log = logging.getLogger("comms.window")

#: How long a wait for a ready generation lasts before the wrapper gives up. A generation
#: is ready once its server answers and its event stream is open; the deadline covers a
#: slow first server start with room to spare.
READY_WAIT = 180.0
#: How long the generation check waits for an answer before it reads the generation as
#: lost.
GENERATION_CHECK_WAIT = 5.0
#: The main thread's poll interval while a window runs and while it waits.
POLL = 0.1
#: Exit status when the wrapper gives up waiting for a window it can show.
EXIT_GAVE_UP = 3

#: The causes the wrapper records on a window it ends.
CAUSE_LOST = "generation lost"
CAUSE_SHUTDOWN = "shutdown"
CAUSE_HANGUP = "hangup"
CAUSE_CONSOLE_CLOSED = "console closed"

#: The console's interrupts a Windows wrapper leaves to its window while one runs.
WINDOW_INTERRUPTS = tuple(getattr(signal, name) for name in ("SIGINT", "SIGBREAK")
                          if hasattr(signal, name))


class GaveUp(Exception):
    """No window could be shown before the deadline."""


class Terminal(terminal.Terminal):
    """The terminal a window borrows (`terminal.Terminal`), saying its trouble in the
    window's log."""

    log = log


class Window:
    """One window: its process, generation, observed exit time, and the cause the
    wrapper recorded before ending it (None until then)."""

    def __init__(self, proc: subprocess.Popen, generation):
        self.proc = proc
        self.pgid = proc.pid
        self.generation = generation
        self.cause: str | None = None
        self.exited_at: float | None = None
        self.exit_code: int | None = None     # once it exited

    @property
    def exited(self) -> bool:
        return self.exit_code is not None


class WindowSession:
    """The main thread's loop for `--window`: wait for a ready generation, show a window
    on it, and act on how the window ended.

    A wrapper for another CLI subclasses it with its own window command (`argv`) and
    its own wording (the class attributes below); the lifecycle is the same. `prog`, when
    given, names the wrapper as it was run, in place of `PROG`."""

    #: What the wrapper says to the terminal, each formatted with `prog` (the
    #: wrapper's name), `identity`, `wait`, `status` and `log_path`.
    WAITING = ("{prog}: waiting for {identity}'s session to be ready (up to {wait:.0f}s; "
               "Ctrl-C stops)")
    LOST = ("{prog}: the server was lost; the window closed and reopens when the server "
            "is back")
    EXITED_LOST = ("{prog}: the window exited as its server went; reopening it when the "
                   "server is back")
    EXIT_STATUS = "{prog}: the window exited with status {status}; the log is {log_path}"
    OFFLINE = ("{prog}: {identity} is offline. `{prog} {identity} --window` launches it "
               "again, on a new session.")
    PROG = "moxi-comms"

    def __init__(self, adapter, *, binary: str, terminal: Terminal, log_path,
                 stopping: threading.Event, hangup: threading.Event,
                 ready_wait: float = READY_WAIT, say=None, env=None, prog=None):
        if prog is not None:
            self.PROG = prog
        self.adapter = adapter
        self.agent = adapter.agent
        self.binary = binary
        self.terminal = terminal
        self.log_path = log_path
        self.stopping = stopping
        self.hangup = hangup
        self.ready_wait = ready_wait
        self.say = say or (lambda text: print(text, file=sys.stderr, flush=True))
        self._env = env
        self.windows: list = []

    # ------------------------------------------------------------------ the loop
    def run(self) -> int:
        """Returns the wrapper's exit status. Raises GaveUp at a deadline."""
        while True:
            generation = self.wait_ready()
            if generation is None:
                return 0
            outcome = self.supervise(generation)
            if outcome == "lost":
                continue
            return 0

    def wait_ready(self):
        """The current generation once it is ready, or None when the wrapper is
        stopping. The deadline runs from the start of this wait."""
        deadline = time.monotonic() + self.ready_wait
        said = False
        while True:
            if self.stopping.is_set():
                return None
            generation = self.adapter.generation
            if (generation is not None and generation.ready.is_set()
                    and not generation.ended.is_set() and generation.thread_id):
                return generation
            if not said:
                self.say(self.text(self.WAITING, wait=self.ready_wait))
                said = True
            if time.monotonic() >= deadline:
                raise GaveUp(self.adapter.give_up_reason())
            self.stopping.wait(POLL)

    def supervise(self, generation) -> str:
        """One window on `generation`. Returns "lost" when it ended with its generation
        (a new one is waited for), "operator" when the operator closed it, and "stop"
        when the wrapper is stopping."""
        if not WINDOWS:
            return self._supervise(self.spawn(generation), generation)
        held = {sig: signal.signal(sig, signal.SIG_IGN) for sig in WINDOW_INTERRUPTS}
        try:
            return self._supervise(self.spawn(generation), generation)
        finally:
            for sig, handler in held.items():
                signal.signal(sig, handler)

    def _supervise(self, window: Window, generation) -> str:
        while True:
            if self.hangup.is_set():
                window.cause = window.cause or CAUSE_HANGUP
                self.terminal.hung_up = True
                self.end(window)
                return "stop"
            if self.stopping.is_set():
                window.cause = CAUSE_SHUTDOWN
                self.end(window)
                self.restore(window)
                return "stop"
            if generation.ended.is_set():
                window.cause = CAUSE_LOST
                self.end(window)
                self.restore(window)
                self.say(self.text(self.LOST))
                return "lost"
            if not self.poll(window):
                time.sleep(POLL)
                continue
            # The window exited by itself.
            assert window.exited_at is not None
            self.reap_group(window)
            if window.cause is None and not self.adapter.generation_answers(
                    generation, GENERATION_CHECK_WAIT):
                if WINDOWS:
                    wait_s = max(0.0, GENERATION_CHECK_WAIT -
                                 (time.monotonic() - window.exited_at))
                    if self.hangup.wait(wait_s):
                        window.cause = CAUSE_CONSOLE_CLOSED
                        return "stop"
                window.cause = CAUSE_LOST
                self.adapter.drop_generation(generation)
                self.restore(window)
                self.say(self.text(self.EXITED_LOST))
                return "lost"
            self.restore(window)
            if window.exit_code:
                self.say(self.text(self.EXIT_STATUS, status=window.exit_code))
            log.info("the operator closed the window for %s", self.agent.qualified)
            self.say(self.text(self.OFFLINE))
            return "operator"

    def text(self, template: str, **fields) -> str:
        return template.format(prog=self.PROG, identity=self.agent.qualified,
                               log_path=self.log_path, **fields)

    # ------------------------------------------------------------------ one window
    def argv(self, generation) -> list:
        """The window's command line, for `generation`."""
        raise NotImplementedError

    def spawn(self, generation) -> Window:
        """Spawn a window in its own process group, give it the terminal, and return.
        On Windows a plain child in the wrapper's console."""
        argv = self.argv(generation)
        fd = self.terminal.fd
        self.terminal.save()
        env = self._env if self._env is not None else self.agent.env()
        if WINDOWS:
            stdin, stdout, stderr = self.terminal.streams()
            proc = moxi_proc.tie(argv, cwd=self.agent.cwd, env=env, stdin=stdin,
                                 stdout=stdout, stderr=stderr)
            return self._opened(proc, generation)

        def preexec():
            os.setpgid(0, 0)
            # The wrapper ignores SIGTTOU, and the child inherits that until exec, so it
            # can make its own group the foreground before the CLI touches the terminal.
            with contextlib.suppress(OSError):
                os.tcsetpgrp(fd, os.getpid())
            for sig in JOB_CONTROL_SIGNALS:
                signal.signal(sig, signal.SIG_DFL)

        proc = moxi_proc.tie(argv, cwd=self.agent.cwd, env=env, stdin=fd, stdout=fd,
                             stderr=fd, preexec_fn=preexec, close_fds=True)
        with contextlib.suppress(OSError):
            os.setpgid(proc.pid, proc.pid)
        self.terminal.give(proc.pid)
        return self._opened(proc, generation)

    def _opened(self, proc: subprocess.Popen, generation) -> Window:
        window = Window(proc, generation)
        self.windows.append(window)
        log.info("window pid %s opened on generation %d (thread %s)", proc.pid,
                 generation.number, generation.thread_id)
        return window

    def poll(self, window: Window) -> bool:
        """True once the window has exited. A window that stopped itself (a CLI such as Codex stops
        its own process group on Ctrl-Z) is continued, so it never sits stopped in front
        of a wrapper that cannot be suspended."""
        if window.exited:
            return True
        if WINDOWS:
            code = window.proc.poll()
            if code is None:
                return False
            return self._exited(window, code)
        try:
            pid, status = os.waitpid(window.proc.pid, os.WNOHANG | os.WUNTRACED)
        except ChildProcessError:
            window.exited_at = time.monotonic()
            window.exit_code = 0
            window.proc.returncode = 0
            return True
        if pid == 0:
            return False
        if os.WIFSTOPPED(status):
            log.info("the window stopped itself (signal %d); continuing it: Ctrl-Z does "
                     "not suspend a window session, close the window to leave",
                     os.WSTOPSIG(status))
            self.terminal.give(window.pgid)
            with contextlib.suppress(OSError):
                os.killpg(window.pgid, signal.SIGCONT)
            return False
        window.proc.returncode = os.waitstatus_to_exitcode(status)
        return self._exited(window, window.proc.returncode)

    @staticmethod
    def _exited(window: Window, code: int) -> bool:
        window.exited_at = time.monotonic()
        window.exit_code = code
        log.info("window pid %s exited with status %s", window.proc.pid, code)
        return True

    def end(self, window: Window) -> None:
        """SIGTERM to the window's group, then SIGKILL after the grace period, then its
        lifeline is closed, which ends what it started outside its group. The cause is
        recorded before this is called. On Windows the lifeline's close ends the window
        and all it started."""
        log.info("ending window pid %s: %s", window.proc.pid, window.cause)
        if WINDOWS:
            release(window.proc)
            with contextlib.suppress(subprocess.TimeoutExpired):
                window.proc.wait(TERM_GRACE)
            self.poll(window)
            return
        try:
            self._end_group(window)
        finally:
            release(window.proc)

    def _end_group(self, window: Window) -> None:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            if window.exited and not self._group_alive(window):
                return
            with contextlib.suppress(OSError):
                os.killpg(window.pgid, sig)
            with contextlib.suppress(OSError):
                os.killpg(window.pgid, signal.SIGCONT)   # a stopped group takes it now
            deadline = time.monotonic() + TERM_GRACE
            while time.monotonic() < deadline:
                self.poll(window)
                if window.exited and not self._group_alive(window):
                    return
                time.sleep(0.02)

    def reap_group(self, window: Window) -> None:
        """After the window's leader exits, end anything left in its group, then close
        its lifeline. On Windows the lifeline's close ends what is left."""
        if not WINDOWS and self._group_alive(window):
            self.end(window)
        else:
            release(window.proc)

    @staticmethod
    def _group_alive(window: Window) -> bool:
        try:
            os.killpg(window.pgid, 0)
            return True
        except OSError:
            return False

    def console_closed(self) -> None:
        """Windows: the console's window was closed. Called on the system's thread for
        the event. A cause-less running last window is recorded as "console closed" and
        has its lifeline closed. A cause-less exited last window is recorded only within
        `GENERATION_CHECK_WAIT` of its observed exit, without another lifeline close. A
        window with a cause or an older exit is left alone. The main thread sees
        `hangup` and stops, and the system ends the wrapper once the caller returns."""
        self.terminal.hung_up = True
        window = self.windows[-1] if self.windows else None
        if window is None or window.cause is not None:
            return
        if (window.exited and (window.exited_at is None
                               or time.monotonic() - window.exited_at
                               > GENERATION_CHECK_WAIT)):
            return
        window.cause = CAUSE_CONSOLE_CLOSED
        log.info("ending window pid %s: %s", window.proc.pid, window.cause)
        if not window.exited:
            release(window.proc)

    def restore(self, window: Window) -> None:
        """The terminal back to the wrapper after a window ends, whatever ended it."""
        self.terminal.take_back()


__all__ = ["READY_WAIT", "GENERATION_CHECK_WAIT", "EXIT_GAVE_UP", "ENTER_ALT_SCREEN",
           "LEAVE_ALT_SCREEN", "SHOW_CURSOR", "RESTORE_SCREEN", "CAUSE_CONSOLE_CLOSED",
           "CAUSE_LOST", "CAUSE_SHUTDOWN", "CAUSE_HANGUP", "WINDOW_INTERRUPTS",
           "JOB_CONTROL_SIGNALS", "GaveUp", "Terminal", "Window", "WindowSession",
           "in_terminal_foreground", "terminal_fd"]
