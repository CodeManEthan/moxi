"""The Codex window attached to a hosted thread through ``--remote``.

The window is a foreign binary that keeps the terminal, so it runs under
``moxi.proc.spawn(lifeline="watch")``. On Linux and macOS it stays in the host's process
group and session and has the terminal exactly as the host has it (the terminal's
foreground group is never moved), and the watchdog ends it and its descendants when the
host goes. So there the host must hold the terminal's foreground when it opens a window. If its app-server
generation ends, the host closes the old window and opens another after the resumed
thread is ready. If the operator closes a live window, the host ends too.

On Windows the window runs in a kill-on-close job, which ends it and its descendants
when the job is closed or the host goes, and it is given the console's own handles: none
are passed, so it draws on the console the host has. A host whose standard input or
output is not a console opens no window (`window_refusal`). The window is ended there by
TerminateProcess, which runs nothing in it, so the console's modes, saved before each
window opens, are put back by the host whatever ended the window, a stopped host
included.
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

from .procs import TERM_GRACE, with_stdin

log = logging.getLogger("moxi.turns.codex.window")

ENTER_ALT_SCREEN = b"\x1b[?1049h"
LEAVE_ALT_SCREEN = b"\x1b[?1049l"
SHOW_CURSOR = b"\x1b[?25h"
RESTORE_SCREEN = ENTER_ALT_SCREEN + LEAVE_ALT_SCREEN + SHOW_CURSOR
#: The output mode bit that makes a Windows console read escape sequences.
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
#: Windows has no job control, so there the tuple is empty.
JOB_CONTROL_SIGNALS = tuple(getattr(signal, name) for name in ("SIGTSTP", "SIGTTIN", "SIGTTOU")
                            if hasattr(signal, name))

#: The setting that bounds the window's wait for its thread to be ready, in seconds.
READY_WAIT_KEY = "codex.ready_wait_s"
#: Its default, and the wait when turns' config can't be read.
READY_WAIT_S = 180
#: The least it may be: a value below is read as this.
READY_WAIT_LEAST_S = 1
POLL = 0.1
GENERATION_CHECK_WAIT = 2.0
WAITING = ("waiting for the Codex thread to be ready (up to {wait:g}s, codex.ready_wait_s; "
           "Ctrl-C stops)")


def ready_wait_s(env=None) -> tuple[int, int | None]:
    """`codex.ready_wait_s` now: the wait used, and the value written when it is below
    `READY_WAIT_LEAST_S` and was read as that (else None). The default when turns' config
    can't be read."""
    from moxi.config import ConfigError

    from . import config

    try:
        written = int(config.load(env)[READY_WAIT_KEY])
    except ConfigError:
        return READY_WAIT_S, None
    if written < READY_WAIT_LEAST_S:
        return READY_WAIT_LEAST_S, written
    return written, None


def _windows() -> bool:
    """Whether this is Windows, where the window has the console's handles and is ended
    by its job."""
    return os.name == "nt"


def terminal_fd():
    """The first of the three standard descriptors that is a terminal, else, on Linux and
    macOS, `/dev/tty` opened; None when there is none. Windows has no `/dev/tty`, so there
    it is one of the three or None."""
    for fd in (0, 1, 2):
        with contextlib.suppress(OSError):
            if os.isatty(fd):
                return fd
    if _windows():
        return None
    with contextlib.suppress(OSError):
        return os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    return None


def in_terminal_foreground(fd) -> bool:
    if fd is None:
        return False
    try:
        return os.tcgetpgrp(fd) == os.getpgrp()
    except OSError:
        return False


def window_refusal() -> str | None:
    """Why no Codex window can open from this process, or None. On Linux and macOS always
    None. On Windows the window is given the console's own handles, so the host's
    standard input and output must both be a console; each is read by its console mode,
    since `isatty` is true for the NUL device there too. Standard error may be anything."""
    if not _windows():
        return None
    for fd, name in ((0, "input"), (1, "output")):
        if _console_mode(fd) is None:
            return (f"a Codex window needs a console, and standard {name} is not one: "
                    "run the host in a console window, or give --no-window")
    return None


def window_argv(binary: str, thread_id: str, socket_path) -> list[str]:
    """The argv of the window for `binary`: the launch `launch_argv` builds.

    An npm shim is the native executable. A custom Windows ``.cmd`` is
    ``cmd.exe /d /s /c`` and one quoted command. A ``.exe`` is itself.
    """
    from .codex_appserver import launch_argv

    return launch_argv(binary, ["-c", "check_for_update_on_startup=false", "resume",
                                str(thread_id), "--remote", f"unix://{socket_path}"])


class Terminal:
    """The terminal mode one window borrows, put back when it ends."""

    def __init__(self, fd):
        self.fd = fd
        self.saved = None
        self.hung_up = False
        self._console = None

    def _console_streams(self) -> tuple:
        """Windows' console input and output, opened once."""
        if self._console is None:
            conin = os.open("CONIN$", os.O_RDWR)
            try:
                conout = os.open("CONOUT$", os.O_RDWR)
            except OSError:
                os.close(conin)
                raise
            self._console = (conin, conout)
        return self._console

    def save(self) -> None:
        if _windows():
            try:
                conin, conout = self._console_streams()
            except OSError:
                self.saved = None
                return
            self.saved = (_console_mode(conin), _console_mode(conout))
            return
        import termios  # POSIX only; the module's other names import on any system

        try:
            self.saved = termios.tcgetattr(self.fd)
        except termios.error:
            self.saved = None

    def take_back(self) -> None:
        if self.hung_up:
            return
        if _windows():
            self._take_back_console()
            return
        import termios

        try:
            if self.saved is not None:
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)
            os.write(self.fd, RESTORE_SCREEN)
        except (OSError, termios.error) as exc:
            log.warning("could not take the terminal back: %s", exc)

    def _take_back_console(self) -> None:
        """Restore the screen and the console modes saved before the window opened."""
        try:
            conin, conout = self._console_streams()
            in_mode, out_mode = self.saved or (None, None)
            current = out_mode if out_mode is not None else _console_mode(conout) or 0
            _set_console_mode(conout, current | ENABLE_VIRTUAL_TERMINAL_PROCESSING)
            os.write(conout, RESTORE_SCREEN)
            if out_mode is not None:
                _set_console_mode(conout, out_mode)
            if in_mode is not None:
                _set_console_mode(conin, in_mode)
        except OSError as exc:
            log.warning("could not take the console back: %s", exc)


def _kernel32():
    import ctypes

    return ctypes.WinDLL("kernel32", use_last_error=True)


def _console_mode(fd) -> int | None:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    mode = wintypes.DWORD()
    try:
        handle = msvcrt.get_osfhandle(fd)
    except OSError:
        return None
    if not _kernel32().GetConsoleMode(wintypes.HANDLE(handle), ctypes.byref(mode)):
        return None
    return mode.value


def _set_console_mode(fd, mode: int) -> None:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
    if not _kernel32().SetConsoleMode(handle, wintypes.DWORD(mode)):
        raise ctypes.WinError(ctypes.get_last_error())


class Window:
    """One window process, a watched child: `proc.lifeline` closed ends it and its
    descendants (on Windows, its job). Once it has ended, `status` is its wait status on
    Linux and macOS, and `code` its exit code on Windows, as the system gave it."""

    def __init__(self, proc: subprocess.Popen, generation):
        self.proc = proc
        self.generation = generation
        self.status: int | None = None
        self.code: int | None = None

    @property
    def exited(self) -> bool:
        return self.status is not None or self.code is not None

    @property
    def exit_code(self) -> int | None:
        if self.code is not None:
            return self.code
        return None if self.status is None else os.waitstatus_to_exitcode(self.status)


class WindowSession:
    """Background owner for windows opened on successive app-server generations."""

    def __init__(self, host, *, binary: str, cwd: str, env, ready_wait=None,
                 fd=None, say=None):
        self.host = host
        self.binary = binary
        self.cwd = cwd
        self.env = env
        #: The wait for the thread, in seconds; None reads `codex.ready_wait_s` at each
        #: wait (`ready_wait_s`).
        self.ready_wait = ready_wait
        if fd is None:
            reason = window_refusal()
            if reason is not None:
                raise RuntimeError(reason)
            fd = terminal_fd()
        self.fd = fd
        self.say = say or (lambda message: print(message, file=sys.stderr, flush=True))
        if self.fd is None:
            raise RuntimeError("window=True needs a controlling terminal")
        self.terminal = Terminal(self.fd)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.windows: list[Window] = []
        # On Windows the terminal is taken back once for each window that opened, and
        # a window's exit code is read once, under this lock.
        self._lock = threading.Lock()
        self._taken_back = True

    def start(self) -> "WindowSession":
        self._thread = threading.Thread(
            target=self.run, daemon=True, name="turns-codex-window",
        )
        self._thread.start()
        return self

    def stop(self) -> None:
        """Stop the thread and end its windows. On Linux and macOS each live window is
        ended first and the thread then joined; the window puts the terminal back itself
        on SIGTERM. On Windows the thread is joined first, then every window not yet ended
        is ended, one the thread opened meanwhile included, and the console is taken back
        if a window opened since it was last taken back."""
        self._stop.set()
        if _windows():
            self._join(POLL + GENERATION_CHECK_WAIT + TERM_GRACE * 2
                       + moxi_proc.KILL_GRACE)
            for window in list(self.windows):
                if not window.exited:
                    self.end(window)
            self._take_back()
            return
        for window in list(self.windows):
            if not window.exited:
                self.end(window)
        self._join(TERM_GRACE * 2)

    def _join(self, timeout: float) -> None:
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=timeout)

    def _take_back(self) -> None:
        """Take the terminal back. On Windows only once for each window that opened: a
        window's end there and a stopping host may both come here."""
        if not _windows():
            self.terminal.take_back()
            return
        with self._lock:
            if self._taken_back:
                return
            self.terminal.take_back()
            self._taken_back = True

    def run(self) -> None:
        while not self._stop.is_set():
            generation = self._wait_ready()
            if generation is None:
                return
            window = self.spawn(generation)
            while not self._stop.is_set():
                if generation.ended.is_set():
                    self.end(window)
                    self._take_back()
                    break
                if self.poll(window):
                    self.reap(window)
                    self._take_back()
                    if not generation.ended.is_set() and not self._stop.is_set():
                        if not self.host.generation_answers(
                                generation, GENERATION_CHECK_WAIT):
                            self.host.drop_generation(generation)
                            break
                        self.host.window_closed(window.exit_code)
                    return
                self._stop.wait(POLL)
            else:  # pragma: no cover - the condition exits through the loop body
                continue
            if self._stop.is_set():
                self.end(window)
                self._take_back()
                return

    def _wait_ready(self):
        wait = (self.ready_wait if self.ready_wait is not None
                else ready_wait_s(self.env)[0])
        deadline = time.monotonic() + wait
        said = False
        while not self._stop.is_set() and time.monotonic() < deadline:
            generation = self.host.generation
            if (generation is not None and generation.ready.is_set()
                    and not generation.ended.is_set() and generation.thread_id):
                return generation
            if not said:
                self.say(WAITING.format(wait=wait))
                said = True
            self._stop.wait(POLL)
        if not self._stop.is_set():
            self.host.window_failed(self.host.give_up_reason())
        return None

    def spawn(self, generation) -> Window:
        from .codex_appserver import windows_command_line

        argv = window_argv(self.binary, generation.thread_id,
                           self.host.app_socket)
        line = windows_command_line(argv)
        if _windows():
            with self._lock:
                self._taken_back = False
        self.terminal.save()
        out = fd = self.fd
        if _windows():
            # The console's own handles: the window inherits all three.
            out = None
        elif fd != 0:
            # The window inherits the host's stdin, which is not this terminal.
            # The interpreter execs `argv`, so the command line is rebuilt there.
            argv = with_stdin(os.ttyname(fd), argv, self.env)
            line = None
        proc = moxi_proc.spawn(argv, lifeline="watch", cwd=self.cwd, env=self.env,
                               stdout=out, stderr=out, windows_command=line)
        window = Window(proc, generation)
        self.windows.append(window)
        log.info("window pid %s opened on thread %s", proc.pid, generation.thread_id)
        return window

    def poll(self, window: Window) -> bool:
        if window.exited:
            return True
        if _windows():
            code = window.proc.poll()
            if code is None:
                return False
            with self._lock:
                if window.code is None:
                    window.code = code
            return True
        try:
            pid, status = os.waitpid(window.proc.pid, os.WNOHANG | os.WUNTRACED)
        except ChildProcessError:
            window.status = 0
            window.proc.returncode = 0
            return True
        if pid == 0:
            return False
        if os.WIFSTOPPED(status):
            with contextlib.suppress(OSError):
                os.kill(window.proc.pid, signal.SIGCONT)
            return False
        window.status = status
        window.proc.returncode = os.waitstatus_to_exitcode(status)
        return True

    def end(self, window: Window) -> None:
        """SIGTERM to the window (and SIGCONT, should it be stopped), up to `TERM_GRACE`
        for it to end, then its lifeline closed, which ends what is left of it and its
        descendants. Only the window's own pid is signalled here: it shares the host's
        process group. On Windows the window is terminated (TerminateProcess, which
        runs nothing in it), then its job closed. A window already ended is only reaped.
        The terminal is not taken back here."""
        if not self.poll(window):
            if _windows():
                with contextlib.suppress(OSError):
                    window.proc.terminate()
            else:
                for sig in (signal.SIGTERM, signal.SIGCONT):
                    with contextlib.suppress(OSError):
                        os.kill(window.proc.pid, sig)
            self._wait(window, TERM_GRACE)
        self.reap(window)
        self._wait(window, TERM_GRACE + moxi_proc.KILL_GRACE)

    def reap(self, window: Window) -> None:
        """Close the window's lifeline: the watchdog ends the window, if it still runs,
        and every descendant it started; on Windows, closing its job does."""
        lifeline = getattr(window.proc, "lifeline", None)
        if lifeline is not None:
            with contextlib.suppress(OSError):
                lifeline.close()

    def _wait(self, window: Window, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while not self.poll(window):
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)
        return True


__all__ = [
    "READY_WAIT_KEY", "READY_WAIT_S", "READY_WAIT_LEAST_S", "ready_wait_s", "TERM_GRACE",
    "ENABLE_VIRTUAL_TERMINAL_PROCESSING", "ENTER_ALT_SCREEN", "LEAVE_ALT_SCREEN",
    "SHOW_CURSOR",
    "RESTORE_SCREEN", "JOB_CONTROL_SIGNALS", "Terminal", "Window", "WindowSession",
    "in_terminal_foreground", "terminal_fd", "window_argv",
    "window_refusal",
]
