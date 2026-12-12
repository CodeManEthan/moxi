"""A command run to its end on a terminal of its own: `moxi.proc.run(..., terminal=True)`.

- `run` opens a new pseudo-terminal of `COLUMNS` by `ROWS`, starts the command on it as
  its session's leader (POSIX: the standard library's pty, the terminal its controlling
  one; Windows: a pseudo-console, `moxi._win.PseudoConsole`, the process in a Job
  Object), reads all it writes, and ends the run when the command exits, when `watch`
  says so, or at the deadline. Nothing is ever written to the terminal's input.
- `Screen` makes plain text of what a terminal is sent, fed in pieces of any size;
  `plain_text` does it for one piece.
- `here` says why this system can't open such a terminal, or None when it can.

`moxi.proc` loads this module at the first terminal run, so importing `moxi.proc` stays
cheap.
"""

from __future__ import annotations

import codecs
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable

from . import proc

_WINDOWS = sys.platform == "win32"

#: The terminal's size, in columns and rows.
COLUMNS = 120
ROWS = 40
# How long a wait goes between two looks at the child while nothing is read, in seconds.
_STEP_S = 0.05
#: What `here` says on a Windows with no pseudo-console.
NO_CONSOLE = "this Windows has no pseudo-console (Windows 10 1809 or later has one)"


def here() -> str | None:
    """None when this system can open a private terminal; else one line saying why not."""
    if _WINDOWS:
        from . import _win

        return None if _win.pseudo_console_here() else NO_CONSOLE
    if not hasattr(os, "openpty"):
        return f"this system ({sys.platform}) has no pseudo-terminals"
    return None


# -- plain text ---------------------------------------------------------------------------

# A character that is not plain text: a C0 control, DEL, or a C1 control.
_SPECIAL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
# The C1 controls that open a control string, ended by ST (`ESC \` or U+009C) or BEL:
# DCS, SOS, OSC, PM and APC.
_C1_STRINGS = "\x90\x98\x9d\x9e\x9f"


class Screen:
    """Plain text made from what a terminal is sent.

    `feed(data)` takes the next piece, bytes (UTF-8, an undecodable byte read as U+FFFD,
    a character split between two pieces read whole) or str; `text()` is the plain text
    so far, and `finish()` the plain text once the last piece is in.

    Every escape sequence is removed: CSI, OSC (an OSC 8 hyperlink's two sequences go
    whole, its visible text stays), the other control strings (DCS, SOS, PM, APC, each
    ended by ST or BEL) and the short ones (`ESC 7`, `ESC ( B`). The text keeps the
    terminal's lines and columns: a carriage return goes back to column 0 and what
    follows overwrites the line from there, so `\\r\\n` is `\\n`; a backspace goes back one
    column; the line and cursor moves and erases a terminal renders with (`CSI C`,
    `CSI G`, `CSI H`, `CSI K`, `CSI X` and their kin) move and erase in the text too, a
    row counted from the top of the last `rows` lines, the screen; and erasing the whole
    screen keeps what it showed and starts a new screen below it. A line is never
    wrapped. Other controls but a tab are dropped.
    """

    def __init__(self, rows: int = ROWS):
        self._rows = rows
        self._lines: list[list[str]] = [[]]
        self._row = self._col = self._top = self._reach = 0
        self._mode = ""
        self._seq: list[str] = []
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

    def feed(self, data: bytes | str) -> None:
        text = self._decoder.decode(data) if isinstance(data, bytes) else data
        at, end = 0, len(text)
        while at < end:
            if not self._mode:
                found = _SPECIAL.search(text, at)
                stop = end if found is None else found.start()
                if stop > at:
                    self._put(text[at:stop])
                    at = stop
                    continue
                self._control(text[at])
            else:
                self._escape(text[at])
            at += 1

    def text(self) -> str:
        return "\n".join("".join(line) for line in self._lines[:self._reach + 1])

    def finish(self) -> str:
        self.feed(self._decoder.decode(b"", final=True))
        return self.text()

    def _control(self, char: str) -> None:
        if char in "\n\x0b\x0c":
            self._down(1, newline=True)
        elif char == "\r":
            self._col = 0
        elif char == "\b":
            self._col = max(self._col - 1, 0)
        elif char == "\t":
            self._put(char)
        elif char == "\x1b":
            self._mode = "esc"
        elif char == "\x9b":
            self._mode, self._seq = "csi", []
        elif char in _C1_STRINGS:
            self._mode = "string"

    def _escape(self, char: str) -> None:
        mode, code = self._mode, ord(char)
        if mode == "esc":
            if char == "[":
                self._mode, self._seq = "csi", []
            elif char in "]PX^_":
                self._mode = "string"
            elif 0x20 <= code <= 0x2F:
                self._mode = "intermediate"
            elif 0x30 <= code <= 0x7E:
                self._mode = ""
                if char == "E":  # NEL, next line
                    self._down(1, newline=True)
            elif char != "\x1b":
                self._mode = ""
                self._control(char)
        elif mode == "intermediate":
            if not 0x20 <= code <= 0x2F:
                self._mode = ""
                if not 0x30 <= code <= 0x7E:
                    self._control(char)
        elif mode == "csi":
            if 0x20 <= code <= 0x3F:
                self._seq.append(char)
            else:
                self._mode = ""
                if 0x40 <= code <= 0x7E:
                    self._csi("".join(self._seq), char)
                else:
                    self._control(char)
        elif mode == "string":
            if char in "\x07\x9c":
                self._mode = ""
            elif char == "\x1b":
                self._mode = "string-esc"
        elif mode == "string-esc":
            # ST ends the string; any other escape ends it too and is read as one.
            self._mode = "" if char == "\\" else "esc"
            if char != "\\":
                self._escape(char)

    def _csi(self, params: str, final: str) -> None:
        if params[:1] in ("?", ">", "<", "=") or not params.replace(";", "").isdigit() \
                and params:
            return  # a private or malformed sequence: modes, queries, colours
        numbers = [int(part) if part else 0 for part in params.split(";")] if params else []
        first = numbers[0] if numbers else 0
        count = max(first, 1)
        line = self._lines[self._row]
        if final in "Ca":
            self._col += count
        elif final == "D":
            self._col = max(self._col - count, 0)
        elif final in "G`":
            self._col = count - 1
        elif final == "E":
            self._down(count)
            self._col = 0
        elif final in "Be":
            self._down(count)
        elif final in "AF":
            self._row = max(self._row - count, self._top)
            if final == "F":
                self._col = 0
        elif final == "d":
            self._to_row(count)
        elif final in "Hf":
            self._to_row(count)
            self._col = max(numbers[1] if len(numbers) > 1 else 1, 1) - 1
        elif final == "K":
            if first == 0:
                del line[self._col:]
            elif first == 1:
                line[:self._col + 1] = " " * min(self._col + 1, len(line))
            elif first == 2:
                line.clear()
        elif final == "X":
            stop = min(self._col + count, len(line))
            line[self._col:stop] = " " * max(stop - self._col, 0)
        elif final == "P":
            del line[self._col:self._col + count]
        elif final == "@":
            if self._col < len(line):
                line[self._col:self._col] = " " * count
        elif final == "J":
            self._erase(first)

    def _erase(self, how: int) -> None:
        if how == 0:
            del self._lines[self._row][self._col:]
            del self._lines[self._row + 1:]
            self._reach = min(self._reach, self._row)
        elif how == 1:
            for row in range(self._top, self._row):
                self._lines[row] = []
            line = self._lines[self._row]
            line[:self._col + 1] = " " * min(self._col + 1, len(line))
        else:
            # The whole screen: what it showed is kept, and a new screen starts below it.
            kept = self._reach + 1
            while kept > 0 and not self._lines[kept - 1]:
                kept -= 1
            shift = kept - self._top
            self._top = kept
            self._row += shift
            self._reach = max(kept - 1, 0)
            del self._lines[kept:]
            self._grow()

    def _put(self, text: str) -> None:
        line = self._lines[self._row]
        if self._col > len(line):
            line.extend(" " * (self._col - len(line)))
        line[self._col:self._col + len(text)] = text
        self._col += len(text)
        self._reach = max(self._reach, self._row)

    def _down(self, count: int, *, newline: bool = False) -> None:
        self._row += count
        if self._row - self._top >= self._rows:
            self._top = self._row - self._rows + 1
        self._grow()
        if newline:
            self._col = 0
            self._reach = max(self._reach, self._row)

    def _to_row(self, row: int) -> None:
        self._row = self._top + min(max(row, 1), self._rows) - 1
        self._grow()

    def _grow(self) -> None:
        while len(self._lines) <= self._row:
            self._lines.append([])


def plain_text(data: bytes | str) -> str:
    """The plain text of `data`, everything a terminal was sent, as `Screen` makes it."""
    screen = Screen()
    screen.feed(data)
    return screen.finish()


# -- run ----------------------------------------------------------------------------------

def run(argv: proc.Argv, *, timeout_s: float, watch: Callable[[str], bool] | None, env,
        cwd, first_signal: str, grace_s: float | None, tag: str | None,
        on_start: Callable[[proc.ProcId], None] | None,
        end_leftovers: bool) -> proc.TerminalRun:
    """`moxi.proc.run(..., terminal=True)`; its docstring says what it does."""
    begun = time.monotonic()
    child_env = proc._lifeline_env(env, None)
    if tag is not None:
        proc._set_var(child_env, proc.RUN_TAG_ENV, tag)
    screen = Screen()
    how = _run_windows if _WINDOWS else _run_posix
    ended, code = how(proc._argv(argv), deadline=begun + timeout_s, watch=watch,
                      env=child_env, cwd=cwd, first_signal=first_signal,
                      grace_s=proc.KILL_GRACE if grace_s is None else grace_s, tag=tag,
                      on_start=on_start, end_leftovers=end_leftovers, screen=screen)
    return proc.TerminalRun(code=code, output=screen.finish(), ended=ended,
                            elapsed_s=time.monotonic() - begun)


def _interrupted(argv: list[str], pid: int) -> None:
    proc._LAST_INTERRUPT = {"argv": list(argv), "pid": pid, "at": time.monotonic()}


def _started(on_start, pid: int) -> None:
    if on_start is not None:
        on_start(proc.identity(pid) or proc.ProcId(pid, 0.0))


# -- POSIX --------------------------------------------------------------------------------

def _run_posix(argv: list[str], *, deadline: float, watch, env, cwd, first_signal: str,
               grace_s: float, tag, on_start, end_leftovers: bool,
               screen: Screen) -> tuple[str, int]:
    import fcntl
    import functools
    import struct
    import termios

    master, slave = os.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLUMNS, 0, 0))
        # The child is a new session's leader (`start_new_session`); taking the terminal
        # on its stdin makes it the session's controlling terminal. `preexec_fn` runs
        # only this one C call between fork and exec.
        child = subprocess.Popen(
            argv, stdin=slave, stdout=slave, stderr=slave, env=env, cwd=cwd,
            start_new_session=True,
            preexec_fn=functools.partial(fcntl.ioctl, 0, termios.TIOCSCTTY, 0))
        os.close(slave)
        slave = -1
        try:
            _started(on_start, child.pid)
            ended, code = _follow_posix(child, master, screen, deadline=deadline,
                                        watch=watch, first_signal=first_signal,
                                        grace_s=grace_s)
            if end_leftovers:
                _end_tagged(child.pid, tag, first_signal=first_signal, grace_s=grace_s)
        except BaseException as exc:
            if isinstance(exc, KeyboardInterrupt):
                _interrupted(argv, child.pid)
            proc._signal_group(child.pid, proc._sig("SIGKILL"))
            if end_leftovers:
                from . import _watch

                _watch._send(proc._run_members(child.pid, tag)(), proc._sig("SIGKILL"))
            child.wait()
            raise
    finally:
        os.close(master)
        if slave >= 0:
            os.close(slave)
    return ended, code


def _follow_posix(child: subprocess.Popen, master: int, screen: Screen, *,
                  deadline: float, watch, first_signal: str,
                  grace_s: float) -> tuple[str, int]:
    """Read the terminal until the run ends, and end it: how it ended, and the child's
    exit code."""
    import select

    reading = True
    while True:
        if child.poll() is not None:
            # What the child left on the terminal ends with it, and what it wrote is read.
            proc._signal_group(child.pid, proc._sig("SIGKILL"))
            if reading:
                _drain(master, screen, time.monotonic() + proc.KILL_GRACE)
            return proc.ENDED_EXIT, child.returncode
        left = deadline - time.monotonic()
        if left <= 0:
            return proc.ENDED_DEADLINE, _end_group(child, master, screen, reading=reading,
                                                   first_signal=first_signal,
                                                   grace_s=grace_s)
        if not reading:
            try:
                child.wait(min(left, _STEP_S))
            except subprocess.TimeoutExpired:
                pass
            continue
        ready, _, _ = select.select([master], [], [], min(left, _STEP_S))
        if not ready:
            continue
        data = _read(master)
        if not data:
            reading = False  # every holder of the terminal has closed it
            continue
        screen.feed(data)
        if watch is not None and watch(screen.text()):
            return proc.ENDED_WATCH, _end_group(child, master, screen, reading=reading,
                                                first_signal=first_signal, grace_s=grace_s)


def _read(master: int) -> bytes:
    """The next bytes on the terminal, or b"" at its end (Linux says EIO there)."""
    import errno

    try:
        return os.read(master, 65536)
    except OSError as exc:
        if exc.errno == errno.EIO:
            return b""
        raise


def _drain(master: int, screen: Screen, until: float) -> bool:
    """Read the terminal into `screen` until its end, or until monotonic time `until`;
    whether its end was read."""
    import select

    while True:
        left = until - time.monotonic()
        if left <= 0:
            return False
        ready, _, _ = select.select([master], [], [], left)
        if not ready:
            return False
        data = _read(master)
        if not data:
            return True
        screen.feed(data)


def _end_group(child: subprocess.Popen, master: int, screen: Screen, *, reading: bool,
               first_signal: str, grace_s: float) -> int:
    """End the child's process group as `run`'s timeout does: `first_signal`, up to
    `grace_s` seconds while the terminal is still read, then SIGKILL for what is left.
    Returns the child's exit code: the negative number of the signal that ended it, or
    the code it exited with on the first signal."""
    import select

    proc._signal_group(child.pid, proc._sig(first_signal))
    until = time.monotonic() + grace_s
    while True:
        child.poll()
        if child.returncode is not None and not proc._group_alive(child.pid):
            break
        left = until - time.monotonic()
        if left <= 0:
            proc._signal_group(child.pid, proc._sig("SIGKILL"))
            break
        if reading and select.select([master], [], [], min(left, _STEP_S))[0]:
            data = _read(master)
            if data:
                screen.feed(data)
            else:
                reading = False
        elif not reading:
            time.sleep(min(left, _STEP_S))
    code = child.wait()
    if reading:
        _drain(master, screen, time.monotonic() + proc.KILL_GRACE)
    return code


def _end_tagged(pgid: int, tag: str | None, *, first_signal: str, grace_s: float) -> None:
    """`end_leftovers`: end every process the run started that is still there, in its
    group or carrying its tag."""
    from . import _watch

    members = proc._run_members(pgid, tag)
    if members():
        _watch.end(members, first_signal=proc._sig(first_signal), grace_s=grace_s)


# -- Windows ------------------------------------------------------------------------------

# How long the console's output may be still before the console is closed, after the
# child has ended, in seconds; and how long that wait may take at most.
_SETTLE_S = 0.2
_SETTLE_MAX_S = 2.0


def _run_windows(argv: list[str], *, deadline: float, watch, env, cwd, first_signal: str,
                 grace_s: float, tag, on_start, end_leftovers: bool,
                 screen: Screen) -> tuple[str, int]:
    import queue
    import threading

    from . import _win

    if not _win.pseudo_console_here():
        raise proc.NoTerminal(NO_CONSOLE)
    job = _win.Job(kill_on_close=end_leftovers)
    try:
        console = _win.PseudoConsole(COLUMNS, ROWS)
    except BaseException:
        job.close()
        raise
    chunks: queue.SimpleQueue = queue.SimpleQueue()

    def pump() -> None:
        try:
            while data := console.read():
                chunks.put(data)
        finally:
            chunks.put(None)

    reader = threading.Thread(target=pump, name="moxi-terminal-read", daemon=True)
    reader.start()
    try:
        pid = console.start(subprocess.list2cmdline(argv), env=env, cwd=cwd, job=job)
        try:
            _started(on_start, pid)
            ended = _follow_windows(console, chunks, screen, deadline=deadline,
                                    watch=watch)
        except BaseException as exc:
            if isinstance(exc, KeyboardInterrupt):
                _interrupted(argv, pid)
            raise
        _end_job(job, console, None)
        code = console.exit_code()
    finally:
        try:
            # what the child left ends on every end, and is waited for here alone
            _end_job(job, console, grace_s if end_leftovers else None)
        finally:
            _close_windows(console, reader, chunks, screen)
            job.close()
    # `TerminateProcess` gives a process it ends exit code 1, as terminating the job does.
    return ended, 1 if code is None else code


def _end_job(job, console, leftovers_grace_s: float | None) -> None:
    """End everything in the run's job and the console's process, and wait up to
    `KILL_GRACE` for that process to be gone. With `leftovers_grace_s` (`end_leftovers`),
    wait up to that long for the job to hold no running process, as `proc.run` does."""
    try:
        job.terminate()
    except OSError:
        pass
    console.terminate()
    console.wait(int(proc.KILL_GRACE * 1000))
    if leftovers_grace_s is not None:
        proc._await_job_empty(job, leftovers_grace_s)


def _follow_windows(console, chunks, screen: Screen, *, deadline: float, watch) -> str:
    """Read the console until its process exits, `watch` says to end the run, or the
    deadline passes, and say which; the caller ends what is left."""
    import queue

    reading = True
    while True:
        if console.exit_code() is not None:
            return proc.ENDED_EXIT
        left = deadline - time.monotonic()
        if left <= 0:
            return proc.ENDED_DEADLINE
        if not reading:
            console.wait(int(min(left, _STEP_S) * 1000))
            continue
        try:
            data = chunks.get(timeout=min(left, _STEP_S))
        except queue.Empty:
            continue
        if data is None:
            reading = False
            continue
        screen.feed(data)
        if watch is not None and watch(screen.text()):
            return proc.ENDED_WATCH


def _close_windows(console, reader, chunks, screen: Screen) -> None:
    """Read what the console still holds once its process has ended, close it, and let
    go of it. The console renders what its process wrote a moment after the write, so it
    is closed only once its output has been still for `_SETTLE_S`."""
    import queue

    ended = False
    until = time.monotonic() + _SETTLE_MAX_S
    while not ended and time.monotonic() < until:
        try:
            data = chunks.get(timeout=_SETTLE_S)
        except queue.Empty:
            break
        if data is None:
            ended = True
        else:
            screen.feed(data)
    # On older Windows, closing waits until what the console wrote is read: `reader`
    # goes on reading meanwhile.
    console.close_console()
    reader.join(proc.KILL_GRACE)
    if reader.is_alive():
        console.cancel_read(reader.native_id)
        reader.join(proc.KILL_GRACE)
    while not ended:
        try:
            data = chunks.get_nowait()
        except queue.Empty:
            break
        if data is None:
            ended = True
        else:
            screen.feed(data)
    if not reader.is_alive():
        console.close()
