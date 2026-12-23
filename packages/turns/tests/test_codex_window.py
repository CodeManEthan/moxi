"""The stable command and terminal pieces of the Codex window. A test that names a system
takes that system's branch by replacing `codex_window._windows`, so each runs on every
system."""

import os
import signal
import sys
import threading
import time

import pytest

from conftest import write_config
from moxi_turns import codex_window, doctor
from moxi_turns.codex_window import (
    ENABLE_VIRTUAL_TERMINAL_PROCESSING,
    RESTORE_SCREEN,
    Terminal,
    Window,
    WindowSession,
    ready_wait_s,
    window_argv,
    window_refusal,
)
from moxi_turns.opencode_host import OpenCodeWindow


def test_window_attaches_to_the_hosts_socket_and_thread():
    assert window_argv("/bin/codex", "thread-1", "/run/app.sock") == [
        "/bin/codex", "-c", "check_for_update_on_startup=false", "resume",
        "thread-1", "--remote", "unix:///run/app.sock",
    ]


@pytest.mark.parametrize("system", ["windows", "posix"])
def test_the_window_passes_the_command_line_only_on_the_direct_spawn(monkeypatch, system):
    """On Linux and macOS the window is given the terminal the host found, and a window on
    another descriptor than 0 is started by an interpreter that opens it as stdin, so its
    command line is rebuilt there. On Windows it is given no handle, so it has the
    console's own, and the command line is passed whatever the descriptor."""
    monkeypatch.setattr(codex_window, "_windows", lambda: system == "windows")
    prepared = ["cmd.exe", "/d", "/s", "/c", '"inner"']
    monkeypatch.setattr(
        "moxi_turns.codex_window.window_argv",
        lambda binary, thread_id, socket_path: list(prepared),
    )
    seen = []

    handles = []

    def fake_spawn(argv, **kwargs):
        seen.append((list(argv), kwargs.get("windows_command")))
        handles.append((kwargs["stdout"], kwargs["stderr"]))
        return type("Proc", (), {"pid": 4})()

    monkeypatch.setattr("moxi_turns.codex_window.moxi_proc.spawn", fake_spawn)
    monkeypatch.setattr("moxi_turns.codex_window.Terminal.save", lambda self: None)
    if system == "windows":
        def refused(*args, **kwargs):
            raise AssertionError("not on Windows")

        monkeypatch.setattr("moxi_turns.codex_window.with_stdin", refused)
        monkeypatch.setattr("moxi_turns.codex_window.os.ttyname", refused, raising=False)
    else:
        monkeypatch.setattr("moxi_turns.codex_window.os.ttyname",
                            lambda fd: "/dev/pts/9", raising=False)
    monkeypatch.setattr(
        "moxi_turns.procs.shutil.which",
        lambda cmd, mode=os.F_OK, path=None: r"C:\Windows\System32\cmd.exe"
        if cmd == "cmd.exe" else None,
    )

    class Generation:
        thread_id = "thread-1"

    class Host:
        app_socket = "/run/app.sock"

    direct = WindowSession(Host(), binary="custom.cmd", cwd="/", env={}, fd=0)
    direct.spawn(Generation())
    assert seen[0] == (prepared, " ".join(prepared))

    other = WindowSession(Host(), binary="custom.cmd", cwd="/", env={}, fd=7)
    other.spawn(Generation())
    if system == "windows":
        assert seen[1] == (prepared, " ".join(prepared))
        assert handles == [(None, None), (None, None)]
        return
    assert seen[1][1] is None
    assert seen[1][0][-len(prepared):] == prepared
    assert handles == [(0, 0), (7, 7)]


def test_terminal_restore_leaves_the_alternate_screen_and_shows_the_cursor():
    assert RESTORE_SCREEN == b"\x1b[?1049h\x1b[?1049l\x1b[?25h"


def test_windows_terminal_saves_and_restores_both_console_modes(monkeypatch):
    events = []
    terminal = Terminal(0)
    terminal._console = (10, 11)

    monkeypatch.setattr("moxi_turns.codex_window.os.name", "nt")
    monkeypatch.setattr(
        "moxi_turns.codex_window._console_mode",
        lambda fd: events.append(("mode", fd)) or {10: 0x10, 11: 0x20}[fd],
    )
    monkeypatch.setattr(
        "moxi_turns.codex_window._set_console_mode",
        lambda fd, mode: events.append(("set", fd, mode)),
    )
    monkeypatch.setattr(
        "moxi_turns.codex_window.os.write",
        lambda fd, data: events.append(("write", fd, data)),
    )

    terminal.save()
    terminal.take_back()

    assert events == [
        ("mode", 10),
        ("mode", 11),
        ("set", 11, 0x20 | ENABLE_VIRTUAL_TERMINAL_PROCESSING),
        ("write", 11, RESTORE_SCREEN),
        ("set", 11, 0x20),
        ("set", 10, 0x10),
    ]


def test_opencode_stop_ends_the_window_before_restoring_the_terminal(monkeypatch):
    events = []

    class Stop:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, timeout):
            self.stopped = True

    class Harness:
        def window_closed(self, status):
            raise AssertionError("a stopped host is not an operator close")

    class SyntheticWindow:
        harness = Harness()
        _stop = Stop()

        @staticmethod
        def _wait_ready():
            return "http://127.0.0.1:4096"

        @staticmethod
        def _spawn(url):
            events.append(("spawn", url))
            return object()

        @staticmethod
        def _replaced(url):
            return False

        @staticmethod
        def _end(proc):
            events.append(("end", proc))

        @staticmethod
        def _take_back():
            events.append(("take-back",))

    monkeypatch.setattr("moxi_turns.opencode_host._exited", lambda proc: False)
    window = SyntheticWindow()
    OpenCodeWindow.run(window)

    assert [event[0] for event in events] == ["spawn", "end", "take-back"]


def _stopping_opencode_window(monkeypatch, *, thread_alive):
    from moxi import proc as moxi_proc
    from moxi_turns import opencode_host
    from moxi_turns import procs

    events = []

    class Proc:
        returncode = None

        def terminate(self):
            events.append("term")

    proc = Proc()

    class Lifeline:
        @staticmethod
        def close():
            events.append("lifeline")
            proc.returncode = 0

    proc.lifeline = Lifeline()

    class RunThread:
        def join(self, timeout=None):
            events.append(("join", timeout))

        @staticmethod
        def is_alive():
            return thread_alive

    class Terminal:
        @staticmethod
        def take_back():
            events.append("take-back")

    monkeypatch.setattr(opencode_host, "WINDOW_POLL", 0.25)
    monkeypatch.setattr(procs, "TERM_GRACE", 3.0)
    monkeypatch.setattr(moxi_proc, "KILL_GRACE", 4.0)
    monkeypatch.setattr(
        opencode_host,
        "_exited",
        lambda found: found.returncode is not None,
    )
    monkeypatch.setattr(
        opencode_host,
        "_wait_exit",
        lambda found, timeout_s: found.returncode is not None,
    )
    window = OpenCodeWindow(object(), fd=0)
    window.proc = proc
    window.terminal = Terminal()
    window._thread = RunThread()
    return window, proc, events


def test_opencode_stop_ends_a_window_whose_run_thread_outlasts_shutdown(monkeypatch):
    window, proc, events = _stopping_opencode_window(monkeypatch, thread_alive=True)

    window.stop()
    window._take_back()

    assert proc.returncode == 0
    assert events == [("join", 10.25), "term", "lifeline", "take-back"]


def test_opencode_stop_ends_a_window_after_its_run_thread_died(monkeypatch):
    window, proc, events = _stopping_opencode_window(monkeypatch, thread_alive=False)

    window.stop()
    window._take_back()

    assert proc.returncode == 0
    assert events == [("join", 10.25), "term", "lifeline", "take-back"]


def test_ready_wait_prints_once_and_gives_up_with_current_reason():
    class Host:
        generation = None

        @staticmethod
        def give_up_reason():
            return "resume settings differ"

        def window_failed(self, reason):
            self.failed = reason

    host = Host()
    said = []
    window = WindowSession(host, binary="codex", cwd="/", env={}, ready_wait=0.01,
                           fd=99, say=said.append)
    assert window._wait_ready() is None
    assert len(said) == 1 and "waiting for the Codex thread" in said[0]
    assert host.failed == "resume settings differ"


def test_exited_window_checks_generation_before_calling_it_operator_close():
    class Generation:
        ready = threading.Event()
        ended = threading.Event()
        thread_id = "thread-1"

    Generation.ready.set()

    class Host:
        generation = Generation()

        def generation_answers(self, generation, timeout):
            self.checked = (generation, timeout)
            return False

        def drop_generation(self, generation):
            self.dropped = generation
            session._stop.set()

        def window_closed(self, status):
            raise AssertionError("a lost generation is not an operator close")

    class SyntheticWindowSession(WindowSession):
        def spawn(self, generation):
            return type("Window", (), {"exit_code": 0})()

        def poll(self, window):
            return True

        def reap(self, window):
            pass

        def end(self, window):
            pass

    host = Host()
    session = SyntheticWindowSession(host, binary="codex", cwd="/", env={}, fd=99)
    session.run()
    assert host.checked[0] is host.generation
    assert host.dropped is host.generation


class _NeverReady:
    generation = None

    @staticmethod
    def give_up_reason():
        return "the thread never loaded"

    def window_failed(self, reason):
        self.failed = reason


def _waited(said) -> float:
    window = WindowSession(_NeverReady(), binary="codex", cwd="/", env=None, fd=99,
                           say=said.append)
    started = time.monotonic()
    assert window._wait_ready() is None
    assert window.host.failed == "the thread never loaded"
    return time.monotonic() - started


@pytest.mark.parametrize("written", [1, 0])
def test_codex_ready_wait_s_bounds_the_wait_and_the_line_names_it(turns_env, written):
    write_config(turns_env, f"[codex]\nready_wait_s = {written}\n")
    said: list[str] = []
    took = _waited(said)
    assert 0.9 <= took < 3
    assert said == ["waiting for the Codex thread to be ready (up to 1s, "
                    "codex.ready_wait_s; Ctrl-C stops)"]
    assert ready_wait_s() == (1, None if written == 1 else 0)
    rows = [r for r in doctor.check() if r.name == "codex.ready_wait_s"]
    if written == 1:
        assert rows == []
    else:
        (row,) = rows
        assert row.state == "warn"
        assert row.detail == "codex.ready_wait_s is written as 0 and read as 1"


def test_codex_ready_wait_s_defaults_to_180(turns_env):
    assert ready_wait_s() == (180, None)


# -- the window on each system ----------------------------------------------------------

def _as(monkeypatch, system: str) -> None:
    monkeypatch.setattr(codex_window, "_windows", lambda: system == "windows")


def _no_posix_calls(monkeypatch) -> None:
    """Make each POSIX-only call the window could make fail the test."""
    def refused(*args, **kwargs):
        raise AssertionError("a POSIX call on Windows")

    monkeypatch.setattr(codex_window.os, "waitpid", refused, raising=False)
    monkeypatch.setattr(codex_window.os, "kill", refused)
    monkeypatch.delattr(codex_window.signal, "SIGCONT", raising=False)


class _Proc:
    """A window process as Windows' `Popen` shows it: `poll()` gives its exit code once
    it has ended; `terminate()` and its job's `close()` end it."""

    def __init__(self, events, name, *, code=None, outlives_terminate=False):
        self.events = events
        self.name = name
        self.code = code
        self.pid = 4000 + len(events)
        self.outlives_terminate = outlives_terminate
        proc = self

        class Job:
            @staticmethod
            def close():
                events.append(("job", name))
                if proc.code is None:
                    proc.code = 1

        self.lifeline = Job()

    def poll(self):
        return self.code

    def terminate(self):
        self.events.append(("terminate", self.name))
        if not self.outlives_terminate:
            self.code = 1


@pytest.mark.parametrize("code", [None, 0, 1, 3221225786])
def test_windows_poll_asks_popen_and_keeps_the_exit_code_as_it_is(monkeypatch, code):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    session = WindowSession(object(), binary="codex", cwd="/", env={}, fd=0)
    window = Window(_Proc([], "w", code=code), generation=None)
    assert session.poll(window) is (code is not None)
    assert window.exited is (code is not None)
    assert window.code == window.exit_code == code
    assert window.status is None


def test_windows_poll_keeps_the_first_code_it_read(monkeypatch):
    _as(monkeypatch, "windows")
    session = WindowSession(object(), binary="codex", cwd="/", env={}, fd=0)
    proc = _Proc([], "w", code=3221225786)
    window = Window(proc, generation=None)
    assert session.poll(window)
    proc.code = 1
    session.end(window)
    assert session.poll(window) and window.exit_code == 3221225786


def test_windows_end_terminates_then_closes_the_job(monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    events = []
    session = WindowSession(object(), binary="codex", cwd="/", env={}, fd=0)
    window = Window(_Proc(events, "w"), generation=None)
    session.end(window)
    assert events == [("terminate", "w"), ("job", "w")]
    assert window.exit_code == 1


def test_windows_end_of_a_window_already_ended_only_reaps_it(monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    events = []
    session = WindowSession(object(), binary="codex", cwd="/", env={}, fd=0)
    window = Window(_Proc(events, "w", code=0), generation=None)
    session.end(window)
    assert events == [("job", "w")]
    assert window.exit_code == 0


def test_windows_a_window_that_outlives_its_terminate_is_ended_by_its_job(monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    monkeypatch.setattr(codex_window, "TERM_GRACE", 0.05)
    events = []
    session = WindowSession(object(), binary="codex", cwd="/", env={}, fd=0)
    window = Window(_Proc(events, "w", outlives_terminate=True), generation=None)
    session.end(window)
    assert events == [("terminate", "w"), ("job", "w")]
    assert window.exited


def test_windows_end_from_two_threads_at_once_neither_raises_nor_changes_the_code(
        monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    session = WindowSession(object(), binary="codex", cwd="/", env={}, fd=0)
    window = Window(_Proc([], "w"), generation=None)
    failed = []

    def end():
        try:
            session.end(window)
        except BaseException as exc:  # noqa: BLE001 - the test reports it
            failed.append(exc)

    threads = [threading.Thread(target=end) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert failed == [] and window.exit_code == 1


class _Terminal:
    def __init__(self, events):
        self.events = events

    def save(self):
        self.events.append(("save",))

    def take_back(self):
        self.events.append(("take-back",))


class _Generation:
    def __init__(self, thread_id):
        self.ready = threading.Event()
        self.ended = threading.Event()
        self.thread_id = thread_id
        self.ready.set()


class _Host:
    app_socket = "/run/app.sock"

    def __init__(self, generation=None):
        self.generation = generation

    def generation_answers(self, generation, timeout):
        return True

    def window_closed(self, status):
        raise AssertionError("a stopped host is not an operator close")

    def window_failed(self, reason):
        raise AssertionError(reason)


def _session(monkeypatch, host, events, *, spawn=None):
    """A session whose windows are `_Proc`s named w1, w2, ... and whose terminal records
    its saves and take-backs in `events`."""
    session = WindowSession(host, binary="codex", cwd="/", env={}, ready_wait=60, fd=0,
                            say=lambda message: None)
    session.terminal = _Terminal(events)
    made = []

    def fake_spawn(argv, **kwargs):
        made.append(_Proc(events, f"w{len(made) + 1}"))
        events.append(("spawn", made[-1].name))
        if spawn is not None:
            spawn()
        return made[-1]

    monkeypatch.setattr(codex_window.moxi_proc, "spawn", fake_spawn)
    monkeypatch.setattr(codex_window, "window_argv", lambda *args: ["codex"])
    return session, made


def _until(read, timeout_s=10.0):
    deadline = time.monotonic() + timeout_s
    while not read():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def test_windows_stop_while_waiting_for_the_thread_takes_nothing_back(monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    events = []
    session, made = _session(monkeypatch, _Host(), events)
    session.start()
    time.sleep(0.15)
    session.stop()
    assert not session._thread.is_alive()
    assert events == [] and made == []


def test_windows_stop_in_the_polls_wait_ends_the_window_then_takes_back_once(monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    events = []
    session, made = _session(monkeypatch, _Host(_Generation("thread-1")), events)
    session.start()
    _until(lambda: made)
    time.sleep(0.15)                    # the thread is in the poll's wait
    session.stop()
    assert events == [("save",), ("spawn", "w1"), ("terminate", "w1"), ("job", "w1"),
                      ("take-back",)]


def test_windows_stop_inside_spawn_ends_the_window_it_opened(monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    events = []
    entered = threading.Event()
    holder = {}

    def inside():
        entered.set()
        holder["session"]._stop.wait(10)      # the window opens as stop() goes on

    session, made = _session(monkeypatch, _Host(_Generation("thread-1")), events,
                             spawn=inside)
    holder["session"] = session
    session.start()
    assert entered.wait(10)
    session.stop()
    assert events == [("save",), ("spawn", "w1"), ("terminate", "w1"), ("job", "w1"),
                      ("take-back",)]
    assert [window.exited for window in session.windows] == [True]


def test_windows_a_window_on_the_next_generation_is_saved_and_taken_back_again(
        monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    events = []
    first, second = _Generation("thread-1"), _Generation("thread-2")
    host = _Host(first)
    session, made = _session(monkeypatch, host, events)
    session.start()
    _until(lambda: made)
    host.generation = second
    first.ended.set()
    _until(lambda: len(made) == 2)
    time.sleep(0.15)
    session.stop()
    assert events == [("save",), ("spawn", "w1"), ("terminate", "w1"), ("job", "w1"),
                      ("take-back",),
                      ("save",), ("spawn", "w2"), ("terminate", "w2"), ("job", "w2"),
                      ("take-back",)]


@pytest.mark.parametrize("code", [0, 1, 3221225786])
def test_windows_window_closed_gets_the_code_as_it_is(monkeypatch, code):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    closed = []
    host = _Host(_Generation("thread-1"))
    host.window_closed = closed.append
    holder = {}
    session, made = _session(monkeypatch, host, [],
                             spawn=lambda: setattr(holder["made"][-1], "code", code))
    holder["made"] = made
    session.run()
    assert closed == [code]


def test_windows_a_window_that_closes_is_taken_back_once_however_stop_follows(
        monkeypatch):
    _as(monkeypatch, "windows")
    _no_posix_calls(monkeypatch)
    events = []
    closed = []
    host = _Host(_Generation("thread-1"))
    host.window_closed = closed.append
    session, made = _session(monkeypatch, host, events)
    session.start()
    _until(lambda: made)
    made[0].code = 0                    # the person closed it
    _until(lambda: closed)
    session.stop()
    assert events == [("save",), ("spawn", "w1"), ("job", "w1"), ("take-back",)]
    assert closed == [0]


def test_posix_stop_and_run_make_the_calls_they_make_today(monkeypatch):
    """SIGTERM and SIGCONT to the window from stop(), its lifeline closed, then the
    thread joined; the thread, stopped in its wait, takes nothing back: the window puts
    the terminal back itself."""
    _as(monkeypatch, "posix")
    events = []
    session, made = _session(monkeypatch, _Host(_Generation("thread-1")), events)
    monkeypatch.setattr(os, "WNOHANG", 1, raising=False)
    monkeypatch.setattr(os, "WUNTRACED", 2, raising=False)
    monkeypatch.setattr(os, "WIFSTOPPED", lambda status: False, raising=False)
    monkeypatch.setattr(signal, "SIGCONT", 18, raising=False)
    monkeypatch.setattr(os, "waitstatus_to_exitcode", lambda status: status >> 8)

    def waitpid(pid, options):
        assert options == os.WNOHANG | os.WUNTRACED
        proc = next(p for p in made if p.pid == pid)
        return (pid, 0) if proc.code is not None else (0, 0)

    def kill(pid, sig):
        proc = next(p for p in made if p.pid == pid)
        events.append(("kill", proc.name, sig))
        if sig == signal.SIGTERM:
            proc.code = 0

    monkeypatch.setattr(codex_window.os, "waitpid", waitpid, raising=False)
    monkeypatch.setattr(codex_window.os, "kill", kill)
    session.start()
    _until(lambda: made)
    time.sleep(0.15)
    session.stop()
    assert not session._thread.is_alive()
    assert events == [("save",), ("spawn", "w1"), ("kill", "w1", signal.SIGTERM),
                      ("kill", "w1", signal.SIGCONT), ("job", "w1")]
    assert session.windows[0].status == 0


def test_windows_terminal_fd_with_no_terminal_is_none_and_opens_nothing(monkeypatch):
    _as(monkeypatch, "windows")
    monkeypatch.setattr(codex_window.os, "isatty", lambda fd: False)

    def refused(*args, **kwargs):
        raise AssertionError("no /dev/tty on Windows")

    monkeypatch.setattr(codex_window.os, "open", refused)
    assert codex_window.terminal_fd() is None


def test_posix_terminal_fd_with_no_terminal_still_tries_dev_tty(monkeypatch):
    _as(monkeypatch, "posix")
    monkeypatch.setattr(codex_window.os, "isatty", lambda fd: False)
    monkeypatch.setattr(os, "O_NOCTTY", 0x100, raising=False)
    opened = []
    monkeypatch.setattr(codex_window.os, "open",
                        lambda path, flags: opened.append((path, flags)) or 42)
    assert codex_window.terminal_fd() == 42
    assert opened == [("/dev/tty", os.O_RDWR | os.O_NOCTTY)]


CONSOLE = 503
NOT_ONE = None       # what the console's mode reads for a file, a pipe, NUL or a closed fd


def _refusal(monkeypatch, system, modes) -> str | None:
    _as(monkeypatch, system)
    # isatty is true for NUL on Windows: the refusal must not ask it.
    monkeypatch.setattr(codex_window.os, "isatty", lambda fd: True)
    monkeypatch.setattr(codex_window, "_console_mode", lambda fd: modes[fd])
    return window_refusal()


@pytest.mark.parametrize("kind", ["a file", "a pipe", "NUL", "a closed descriptor"])
def test_windows_a_host_with_no_console_on_input_or_output_refuses_a_window(
        monkeypatch, kind):
    words = ("a Codex window needs a console, and standard {} is not one: run the host in "
             "a console window, or give --no-window")
    assert _refusal(monkeypatch, "windows", {0: NOT_ONE, 1: CONSOLE, 2: CONSOLE}) == \
        words.format("input")
    assert _refusal(monkeypatch, "windows", {0: CONSOLE, 1: NOT_ONE, 2: CONSOLE}) == \
        words.format("output")


def test_windows_a_console_on_input_and_output_opens_a_window_whatever_error_is(
        monkeypatch):
    assert _refusal(monkeypatch, "windows", {0: CONSOLE, 1: 7, 2: NOT_ONE}) is None


@pytest.mark.parametrize("modes", [{0: CONSOLE, 1: CONSOLE, 2: CONSOLE},
                                   {0: NOT_ONE, 1: NOT_ONE, 2: NOT_ONE}])
def test_posix_never_refuses_a_window_for_its_handles(monkeypatch, modes):
    def refused(fd):
        raise AssertionError("no console modes on Linux and macOS")

    _as(monkeypatch, "posix")
    monkeypatch.setattr(codex_window, "_console_mode", refused)
    assert window_refusal() is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' console modes")
def test_the_console_mode_is_none_for_a_file_a_pipe_nul_and_a_closed_descriptor(tmp_path):
    from moxi_turns.codex_window import _console_mode

    with open(tmp_path / "file.txt", "wb") as file_fh:
        assert _console_mode(file_fh.fileno()) is None
    read_end, write_end = os.pipe()
    try:
        assert _console_mode(read_end) is None
    finally:
        os.close(read_end)
        os.close(write_end)
    nul = os.open(os.devnull, os.O_RDWR)
    try:
        assert os.isatty(nul) and _console_mode(nul) is None
    finally:
        os.close(nul)
    assert _console_mode(nul) is None


def test_a_session_with_no_fd_given_raises_the_refusal(monkeypatch):
    _as(monkeypatch, "windows")
    monkeypatch.setattr(codex_window, "_console_mode",
                        lambda fd: {0: NOT_ONE, 1: CONSOLE}[fd])
    monkeypatch.setattr(codex_window, "terminal_fd",
                        lambda: pytest.fail("no terminal is looked for"))
    with pytest.raises(RuntimeError) as raised:
        WindowSession(object(), binary="codex", cwd="/", env={})
    assert str(raised.value) == ("a Codex window needs a console, and standard input is "
                                 "not one: run the host in a console window, or give "
                                 "--no-window")
