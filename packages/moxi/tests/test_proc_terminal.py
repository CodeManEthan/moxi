"""`proc.run(..., terminal=True)`: a command run to its end on a pseudo-terminal of its own
(a pseudo-console on Windows), and `proc.plain_text`. Real processes: a small child script
the test writes to its own folder reports what it sees, prints, waits and exits."""

from __future__ import annotations

import os
import signal
import sys
import textwrap
import time
from pathlib import Path

import pytest

from moxi import proc
from moxi_dev.testing import PROC_WAIT_S

POSIX = pytest.mark.skipif(sys.platform == "win32",
                           reason="POSIX sessions, process groups and signals")
WINDOWS = pytest.mark.skipif(sys.platform != "win32",
                             reason="the pseudo-console's absence is a Windows case")

# The child: reports its streams and terminal, prints a colour, a hyperlink and a line it
# redraws, says `ready`, then waits and exits. Each line goes out in one write, so a watch
# never sees half of one. Options: --sleep-s S (wait S seconds after `ready`), --code N
# (exit with N), --grandchild FILE (start a process that sleeps, its pid written to FILE,
# before `ready`), --stdin-s S (wait up to S seconds for anything on stdin and say what
# came).
CHILD = r'''
import os, subprocess, sys, threading, time

args = sys.argv[1:]
def option(name, default):
    return args[args.index(name) + 1] if name in args else default

if sys.platform == "win32":
    # A Windows console renders escape sequences only once asked to, as a terminal
    # program such as claude does.
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32")
    handle = kernel32.GetStdHandle(-11)
    mode = ctypes.c_uint32()
    kernel32.GetConsoleMode(handle, ctypes.byref(mode))
    kernel32.SetConsoleMode(handle, mode.value | 0x0004)

def say(text):
    os.write(1, text.encode())

say("streams %d %d %d\n" % (os.isatty(0), os.isatty(1), os.isatty(2)))
size = os.get_terminal_size(1)
say("size %d %d\n" % (size.columns, size.lines))
if sys.platform != "win32":
    say("leader %d\n" % (os.getsid(0) == os.getpid()))
    say("foreground %d\n" % (os.tcgetpgrp(0) == os.getpgrp()))
    fd = os.open("/dev/tty", os.O_RDWR)
    os.close(fd)
    say("tty opened\n")
say("tag %s\n" % os.environ.get("MOXI_RUN_TAG", "-"))
say("\x1b[1;31mred\x1b[0m and \x1b[32mgreen\x1b[0m\n")
say("see \x1b]8;;https://example.com/page\x1b\\the page\x1b]8;;\x1b\\ here\n")
say("loading...\rdone\x1b[K\n")
os.write(2, b"on stderr\n")
grandchild = option("--grandchild", None)
if grandchild:
    subprocess.Popen([sys.executable, "-c",
                      "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); "
                      "time.sleep(120)", grandchild])
    while not os.path.exists(grandchild) or not open(grandchild).read():
        time.sleep(0.02)
stdin_s = option("--stdin-s", None)
if stdin_s:
    got = []
    reader = threading.Thread(target=lambda: got.append(os.read(0, 100)), daemon=True)
    reader.start()
    reader.join(float(stdin_s))
    say("stdin %r\n" % (got[0] if got else "nothing"))
say("ready\n")
time.sleep(float(option("--sleep-s", "0")))
say("late\n")
os._exit(int(option("--code", "0")))
'''


@pytest.fixture
def child(tmp_path: Path):
    path = tmp_path / "child.py"
    path.write_text(textwrap.dedent(CHILD))

    def argv(*options: str) -> list[str]:
        return [sys.executable, str(path), *options]

    return argv


def ended(pid: int) -> bool:
    ident = proc.identity(pid)
    return ident is None or not proc.alive(ident)


def wait_for(check, timeout_s: float = PROC_WAIT_S) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return bool(check())


def kill(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
    except OSError:
        pass


def lines(output: str) -> list[str]:
    return [line.rstrip() for line in output.split("\n")]


# -- a run to its end ----------------------------------------------------------------------

def test_the_child_runs_on_a_terminal_of_120_by_40_and_its_exit_code_is_given(child):
    run = proc.run(child("--code", "3"), timeout_s=PROC_WAIT_S, terminal=True)

    assert isinstance(run, proc.TerminalRun)
    assert run.ended == proc.ENDED_EXIT
    assert run.code == 3
    assert 0 < run.elapsed_s < PROC_WAIT_S
    shown = lines(run.output)
    assert "streams 1 1 1" in shown
    assert "size 120 40" in shown
    assert "late" in shown


@POSIX
def test_the_child_leads_its_session_with_the_terminal_as_its_controlling_one(child):
    shown = lines(proc.run(child(), timeout_s=PROC_WAIT_S, terminal=True).output)

    assert "leader 1" in shown
    assert "foreground 1" in shown
    assert "tty opened" in shown


def test_the_output_is_plain_text(child):
    run = proc.run(child(), timeout_s=PROC_WAIT_S, terminal=True)

    assert "\x1b" not in run.output
    assert "\r" not in run.output
    assert "]8;;" not in run.output
    shown = lines(run.output)
    assert "red and green" in shown
    assert "see the page here" in shown
    assert "done" in shown
    assert "loading" not in run.output
    assert "on stderr" in shown


def test_a_run_the_command_ends_returns_0_and_its_last_line(child):
    run = proc.run(child(), timeout_s=PROC_WAIT_S, terminal=True)

    assert (run.ended, run.code) == (proc.ENDED_EXIT, 0)
    assert run.output.rstrip("\n").endswith("ready\nlate")


def test_the_tag_reaches_the_command_and_on_start_hears_it(child):
    heard = []

    run = proc.run(child(), timeout_s=PROC_WAIT_S, terminal=True, tag="pty-tag",
                   on_start=heard.append)

    assert "tag pty-tag" in lines(run.output)
    assert len(heard) == 1 and isinstance(heard[0], proc.ProcId)


# -- watch and the deadline ----------------------------------------------------------------

def test_watch_ends_the_run_and_the_output_keeps_the_line_it_saw(child):
    seen: list[str] = []

    def watch(text: str) -> bool:
        seen.append(text)
        return "ready\n" in text

    run = proc.run(child("--sleep-s", "60"), timeout_s=60, terminal=True, watch=watch)

    assert run.ended == proc.ENDED_WATCH
    assert run.elapsed_s < 30
    assert "late" not in run.output
    # The line the watch matched is whole in the output, its newline included.
    assert run.output.rstrip(" ").endswith("ready\n")
    assert seen and all("\x1b" not in text for text in seen)
    assert run.code != 0


def test_watch_on_part_of_a_line_still_ends_the_run_with_what_was_read(child):
    run = proc.run(child("--sleep-s", "60"), timeout_s=60, terminal=True,
                   watch=lambda text: "read" in text)

    assert run.ended == proc.ENDED_WATCH
    assert "ready" in run.output


def test_a_watch_that_raises_ends_the_run_and_raises(child):
    def watch(text: str) -> bool:
        if "ready" in text:
            raise LookupError("watch failed")
        return False

    began = time.monotonic()
    with pytest.raises(LookupError, match="watch failed"):
        proc.run(child("--sleep-s", "60"), timeout_s=60, terminal=True, watch=watch)
    assert time.monotonic() - began < 30


def test_the_deadline_ends_the_run_as_a_result_not_an_exception(child):
    run = proc.run(child("--sleep-s", "60"), timeout_s=2, terminal=True)

    assert run.ended == proc.ENDED_DEADLINE
    assert 2 <= run.elapsed_s < 2 + proc.KILL_GRACE + 20
    assert "ready" in lines(run.output)
    assert "late" not in run.output
    if sys.platform == "win32":
        assert run.code == 1
    else:
        assert run.code == -signal.SIGTERM


@pytest.mark.parametrize("how", ["watch", "deadline"])
def test_a_watch_or_deadline_end_ends_what_the_command_started(child, tmp_path, how):
    marker = tmp_path / "grandchild.pid"
    watch = (lambda text: "ready" in text) if how == "watch" else None

    run = proc.run(child("--grandchild", str(marker), "--sleep-s", "60"), timeout_s=60
                   if how == "watch" else 3, terminal=True, watch=watch)

    pid = int(marker.read_text())
    try:
        assert run.ended == (proc.ENDED_WATCH if how == "watch" else proc.ENDED_DEADLINE)
        assert wait_for(lambda: ended(pid)), "the grandchild outlived the run"
    finally:
        kill(pid)


def test_what_the_command_leaves_ends_when_it_exits(child, tmp_path):
    marker = tmp_path / "grandchild.pid"

    run = proc.run(child("--grandchild", str(marker)), timeout_s=PROC_WAIT_S,
                   terminal=True)

    pid = int(marker.read_text())
    try:
        assert run.ended == proc.ENDED_EXIT
        assert wait_for(lambda: ended(pid)), "the grandchild outlived the run"
    finally:
        kill(pid)


# -- without keys, nothing is written to the input ----------------------------------------

def test_nothing_is_written_to_the_terminal_input(child):
    run = proc.run(child("--stdin-s", "1.5"), timeout_s=PROC_WAIT_S, terminal=True)

    assert run.ended == proc.ENDED_EXIT
    assert "stdin 'nothing'" in lines(run.output)


@POSIX
def test_the_terminal_is_closed_after_the_run(child):
    fd_dir = "/proc/self/fd" if os.path.isdir("/proc/self/fd") else "/dev/fd"
    before = len(os.listdir(fd_dir))

    for _ in range(3):
        proc.run(child(), timeout_s=PROC_WAIT_S, terminal=True)

    assert len(os.listdir(fd_dir)) == before


# -- refusals and the system ---------------------------------------------------------------

@pytest.mark.parametrize(("given", "named"), [
    ({"stdin_data": "x"}, "stdin_data"),
    ({"capture": False}, "capture=False"),
    ({"output": "out.log"}, "output"),
])
def test_a_terminal_run_refuses_what_it_cannot_honour(child, given, named):
    with pytest.raises(ValueError, match=named):
        proc.run(child(), timeout_s=PROC_WAIT_S, terminal=True, **given)


def test_watch_is_refused_without_terminal(child):
    with pytest.raises(ValueError, match="watch"):
        proc.run(child(), timeout_s=PROC_WAIT_S, watch=lambda text: False)


def test_this_system_can_open_a_private_terminal():
    assert proc.terminal_here() is None


@WINDOWS
def test_a_windows_with_no_pseudo_console_is_refused_by_name(child, monkeypatch):
    from moxi import _win

    monkeypatch.setattr(_win, "pseudo_console_here", lambda: False)

    assert "pseudo-console" in proc.terminal_here()
    with pytest.raises(proc.NoTerminal, match="pseudo-console"):
        proc.run(child(), timeout_s=PROC_WAIT_S, terminal=True)


# -- keys ----------------------------------------------------------------------------------

# The child keys type into: --line (say `line ready`, read a line, say what came, exit),
# --raw (put its terminal in raw mode, say `raw ready`, then say each key it reads by its
# number until it has had Ctrl+C and Esc, and exit), or --still (say `once`, then sleep
# without reading). Text it got is said with ascii(), so the console's code page can't
# change it.
KEYS_CHILD = r"""
import os, sys, time

def say(text):
    os.write(1, text.encode())

mode = sys.argv[1]
if mode == "--line":
    say("line ready\n")
    say("got %s\n" % ascii(input()))
elif mode == "--raw":
    if sys.platform == "win32":
        import ctypes, msvcrt
        kernel32 = ctypes.WinDLL("kernel32")
        # No processed input: Ctrl+C is read as a key, not raised as a signal.
        kernel32.SetConsoleMode(kernel32.GetStdHandle(-10), 0)
        read = msvcrt.getwch
    else:
        import tty
        tty.setraw(0)
        read = lambda: os.read(0, 1).decode()
    say("raw ready\n")
    seen = set()
    while not {3, 27} <= seen:
        key = ord(read())
        seen.add(key)
        say("key %d\n" % key)
    say("raw done\n")
else:
    say("once\n")
    time.sleep(60)
"""


@pytest.fixture
def keys_child(tmp_path: Path):
    path = tmp_path / "keys_child.py"
    path.write_text(textwrap.dedent(KEYS_CHILD))

    def argv(mode: str) -> list[str]:
        return [sys.executable, str(path), mode]

    return argv


def test_keys_types_a_line_the_child_reads(keys_child):
    sent = []

    def keys(text: str) -> str | None:
        if "line ready" in text and not sent:
            sent.append(text)
            return "h\u00e9llo\r"
        return None

    run = proc.run(keys_child("--line"), timeout_s=PROC_WAIT_S, terminal=True, keys=keys)

    assert run.ended == proc.ENDED_EXIT
    assert run.code == 0
    assert "got 'h\\xe9llo'" in lines(run.output)


def test_keys_reach_a_raw_child_as_ctrl_c_and_esc(keys_child):
    sent: list[bytes] = []

    def keys(text: str) -> bytes | None:
        # Each key once, the next only when the child said it read the one before.
        shown = lines(text)
        due = b"\x1b" if "key 3" in shown else b"\x03" if "raw ready" in shown else None
        if due is None or due in sent:
            return None
        sent.append(due)
        return due

    run = proc.run(keys_child("--raw"), timeout_s=PROC_WAIT_S, terminal=True, keys=keys)

    shown = lines(run.output)
    assert run.ended == proc.ENDED_EXIT, run.output
    assert "key 3" in shown
    assert "key 27" in shown
    assert "raw done" in shown


def test_keys_giving_nothing_writes_nothing_and_is_called_on_a_still_screen(child):
    seen: list[str] = []

    def keys(text: str) -> bytes | None:
        seen.append(text)
        return b"" if len(seen) % 2 else None

    run = proc.run(child("--stdin-s", "1.5"), timeout_s=PROC_WAIT_S, terminal=True,
                   keys=keys)

    assert run.ended == proc.ENDED_EXIT
    assert "stdin 'nothing'" in lines(run.output)
    # Two calls in a row with the same text: one came with nothing read between them.
    assert any(first == second for first, second in zip(seen, seen[1:]))


def test_watch_is_called_on_a_still_screen_and_ends_the_run_early(keys_child):
    seen: list[str] = []

    def watch(text: str) -> bool:
        seen.append(text)
        return "once" in text and len(seen) >= 2 and seen[-1] == seen[-2]

    run = proc.run(keys_child("--still"), timeout_s=60, terminal=True, watch=watch)

    assert run.ended == proc.ENDED_WATCH
    assert run.elapsed_s < 20


def test_keys_is_called_after_watch_and_not_once_watch_ends_the_run(keys_child):
    calls: list[str] = []

    def watch(text: str) -> bool:
        calls.append("watch")
        return calls.count("keys") >= 2

    def keys(text: str) -> None:
        calls.append("keys")

    run = proc.run(keys_child("--still"), timeout_s=60, terminal=True, watch=watch,
                   keys=keys)

    assert run.ended == proc.ENDED_WATCH
    assert calls[-1] == "watch"
    assert calls[:-1] == ["watch", "keys"] * (len(calls) // 2)


@pytest.mark.parametrize("given", [LookupError("keys failed"), 42, False, 0, []])
def test_a_keys_that_raises_or_gives_something_else_ends_the_run_and_raises(keys_child,
                                                                           given):
    def keys(text: str):
        if "once" in text:
            if isinstance(given, Exception):
                raise given
            return given
        return None

    began = time.monotonic()
    with pytest.raises(LookupError if isinstance(given, Exception) else TypeError):
        proc.run(keys_child("--still"), timeout_s=60, terminal=True, keys=keys)
    assert time.monotonic() - began < 30


def test_keys_more_than_the_input_takes_never_hold_the_run_past_its_deadline(
        keys_child, monkeypatch):
    from moxi import _pty

    writes: list[float] = []
    if sys.platform == "win32":
        from moxi import _win

        write = _win.PseudoConsole.write

        def counted(self, data):
            writes.append(time.monotonic())
            return write(self, data)

        monkeypatch.setattr(_win.PseudoConsole, "write", counted)
    else:
        write = _pty._write

        def counted(master, data):
            writes.append(time.monotonic())
            return write(master, data)

        monkeypatch.setattr(_pty, "_write", counted)
    started: list[float] = []
    timeout_s = 2

    run = proc.run(keys_child("--still"), timeout_s=timeout_s, terminal=True,
                   on_start=lambda ident: started.append(time.monotonic()),
                   keys=lambda text: b"x" * (8 << 20) if "once" in text else None)

    assert run.ended == proc.ENDED_DEADLINE
    assert run.elapsed_s < timeout_s + proc.KILL_GRACE + 20
    assert writes, "nothing was typed"
    # The run's deadline is no later than its start plus timeout_s.
    assert all(at < started[0] + timeout_s for at in writes)
    count = len(writes)
    time.sleep(0.5)
    assert len(writes) == count


def test_keys_is_refused_without_terminal(child):
    with pytest.raises(ValueError, match="keys"):
        proc.run(child(), timeout_s=PROC_WAIT_S, keys=lambda text: None)


# -- plain_text ----------------------------------------------------------------------------

def test_plain_text_removes_colour():
    assert proc.plain_text(b"\x1b[1;31mred\x1b[0m and \x1b[38;5;2mgreen\x1b[m\r\n") \
        == "red and green\n"


@pytest.mark.parametrize("end", ["\x1b\\", "\x07"])
def test_plain_text_removes_a_hyperlink_whole_and_keeps_its_text(end):
    sent = f"see \x1b]8;id=1;https://example.com/a?b=c{end}the page\x1b]8;;{end} here"

    assert proc.plain_text(sent) == "see the page here"


def test_plain_text_resolves_carriage_returns_per_line():
    assert proc.plain_text("loading 10%\rloading 99%\rdone\x1b[K\r\nnext\r\n") \
        == "done\nnext\n"
    assert proc.plain_text("abcdef\rXY\n") == "XYcdef\n"


def test_plain_text_reads_bytes_as_utf8_and_removes_other_escapes():
    assert proc.plain_text("café \x1b7\x1b(B\x1b[?25l\x1b[?2004hok\x1b8".encode()) \
        == "café ok"
    assert proc.plain_text(b"bad \xff byte") == "bad � byte"


def test_a_screen_fed_in_pieces_reads_a_character_split_between_them():
    from moxi import _pty

    screen = _pty.Screen()
    encoded = "\x1b[31mcafé\x1b[0m\r\n".encode()
    for at in range(len(encoded)):
        screen.feed(encoded[at:at + 1])

    assert screen.finish() == "café\n"
