"""The OpenCode server's argv, its listening line, the HTTP client's two kinds of
failure, and the server's tie to its host: it never outlives the host, by any death."""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
import threading
import time

import pytest

from moxi import proc as moxi_proc
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import opencode_server
from moxi_turns.opencode_server import LISTENING, Http, NoAnswer, Unreachable, serve_argv

#: How long a killed host's server may live on.
GONE_WITHIN = 10.0

# A stand-in `opencode serve`: it listens, says where and under which pid, and with
# `shell` starts a long shell of its own first.
SERVER = """
import os, socket, subprocess, sys, time
if "shell" in sys.argv[1:]:
    shell = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    print(f"shell pid {shell.pid}", flush=True)
s = socket.socket()
s.bind(("127.0.0.1", 0))
s.listen(8)
print(f"server pid {os.getpid()}", flush=True)
print(f"opencode server listening on http://127.0.0.1:{s.getsockname()[1]}", flush=True)
time.sleep(600)
"""
# A wrapper, as npm's `opencode` is: it starts the server and waits for it.
WRAPPER = """
import subprocess, sys
sys.exit(subprocess.call(sys.argv[1:]))
"""
# A stand-in host: it starts the server tied to itself and prints every line it says.
HOST = """
import json, sys, time
from moxi_turns.opencode_server import Server
argv = json.loads(sys.argv[1])
server = Server("opencode", env=dict(__import__("os").environ), cwd=".", argv=argv,
                on_line=lambda line: print(line, end="", flush=True)).start()
print(f"tied {server.process.pid}", flush=True)
time.sleep(600)
"""


def _server_argv(*, wrapped=False, shell=False) -> list:
    argv = [sys.executable, "-c", SERVER, *(["shell"] if shell else [])]
    return [sys.executable, "-c", WRAPPER, *argv] if wrapped else argv


def _pid_alive(pid: int) -> bool:
    found = moxi_proc.identity(pid)
    return found is not None and moxi_proc.alive(found)


def _port_open(url: str) -> bool:
    port = int(url.rsplit(":", 1)[1])
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
    except OSError:
        return False
    return True


def _until(check, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


def _said(lines, what: str) -> int:
    return next(int(line.split()[-1]) for line in lines if line.startswith(what))


def _gone(pids, url: str, timeout: float = GONE_WITHIN) -> bool:
    return _until(lambda: not any(map(_pid_alive, pids)) and not _port_open(url), timeout)


@pytest.mark.parametrize("wrapped,shell", [(False, False), (True, False), (False, True)],
                         ids=["server", "wrapper", "shell"])
def test_a_killed_host_leaves_no_server_and_no_port(tmp_path, wrapped, shell):
    host = subprocess.Popen([sys.executable, "-c", HOST,
                             json.dumps(_server_argv(wrapped=wrapped, shell=shell))],
                            cwd=tmp_path, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            text=True)
    lines: list[str] = []
    try:
        deadline = time.monotonic() + PROC_WAIT_S
        while not any("listening on" in line for line in lines):
            assert time.monotonic() < deadline, lines
            line = host.stdout.readline()
            assert line, lines
            lines.append(line.strip())
        url = LISTENING.search(lines[-1]).group(1)
        pids = [_said(lines, "server pid"), *([_said(lines, "shell pid")] if shell else [])]
        assert _port_open(url) and all(map(_pid_alive, pids))
        time.sleep(1.5)      # the watchdog's scan has seen what the wrapper started
        host.kill()          # SIGKILL; TerminateProcess on Windows
        host.wait()
        assert _gone(pids, url), "the server outlived its host"
    finally:
        if host.poll() is None:
            host.kill()
            host.wait()
        host.stdout.close()


def _started(tmp_path, **kind) -> opencode_server.Server:
    server = opencode_server.Server("opencode", env=dict(os.environ), cwd=str(tmp_path),
                                    argv=_server_argv(**kind)).start()
    assert server.wait_listening(PROC_WAIT_S)
    assert _until(lambda: any(line.startswith("server pid") for line in server.last_lines),
                  PROC_WAIT_S)
    return server


def test_a_wrapper_killed_alone_leaves_a_server_its_stop_still_ends(tmp_path):
    server = _started(tmp_path, wrapped=True)
    pid = _said(server.last_lines, "server pid")
    try:
        time.sleep(1.5)
        server.process.kill()
        assert _until(lambda: not server.alive, PROC_WAIT_S)
        assert _pid_alive(pid) and _port_open(server.url)
        server.stop(grace=1.0, wait=True)       # what a restart does first
        assert not _pid_alive(pid) and not _port_open(server.url)
    finally:
        server.stop(grace=0.1)


class _HeldEnd:
    """A lifeline whose end is held back, as on a busy machine: `close()` and
    `terminate()` act only `HOLD_S` later, on a thread of their own. Everything else is
    the lifeline's own."""

    HOLD_S = 1.0

    def __init__(self, lifeline):
        self._lifeline = lifeline
        self.threads: list[threading.Thread] = []

    def __getattr__(self, name):
        return getattr(self._lifeline, name)

    def _later(self, act) -> None:
        def run():
            time.sleep(self.HOLD_S)
            act()

        thread = threading.Thread(target=run, daemon=True)
        self.threads.append(thread)
        thread.start()

    def close(self) -> None:
        self._later(self._lifeline.close)

    def terminate(self, *args) -> None:
        self._later(lambda: self._lifeline.terminate(*args))


def test_a_stop_that_waits_returns_once_a_slow_end_is_done(tmp_path):
    server = _started(tmp_path, wrapped=True)
    pid = _said(server.last_lines, "server pid")
    held = server.process.lifeline = _HeldEnd(server.process.lifeline)
    try:
        time.sleep(1.5)      # the watchdog's scan has seen what the wrapper started
        server.process.kill()
        assert _until(lambda: not server.alive, PROC_WAIT_S)
        server.stop(grace=1.0, wait=True)
        assert not _pid_alive(pid) and not _port_open(server.url)
    finally:
        server.stop(grace=0.1)
        for thread in held.threads:
            thread.join(PROC_WAIT_S)
        held._lifeline.close()


class _Job:
    """A stand-in Windows job, which every act is written down by, and whose `running()`
    reads what `runs` gives."""

    def __init__(self, runs):
        self.runs = runs
        self.acts: list[str] = []

    def terminate(self, *args) -> None:
        self.acts.append("terminate")

    def running(self) -> int:
        self.acts.append("running")
        return self.runs()

    def close(self) -> None:
        self.acts.append("close")


class _Ended:
    """A first process that has exited, started in `job`."""

    pid = 4321

    def __init__(self, job):
        self.lifeline = job

    def wait(self, timeout=None) -> int:
        return 0


def _tied_to(job) -> opencode_server.Server:
    server = opencode_server.Server("opencode", env={}, cwd=".", argv=["opencode"])
    server._tied = _Ended(job)  # noqa: SLF001 -- the job a start would have made
    return server


def _unreadable() -> int:
    raise OSError("the job's accounting can't be read")


def test_a_job_that_never_empties_ends_the_wait_at_the_bound_and_is_closed(monkeypatch,
                                                                            caplog):
    monkeypatch.setattr(opencode_server, "GONE_WAIT", 0.3)
    job = _Job(lambda: 1)
    started = time.monotonic()
    with caplog.at_level(logging.WARNING, logger=opencode_server.log.name):
        _tied_to(job).stop(wait=True)
    assert 0.3 <= time.monotonic() - started < PROC_WAIT_S
    assert "(pid 4321) or what it started was not gone within 0.3s" in caplog.text
    assert job.acts[0] == "terminate" and job.acts.count("running") > 1
    assert job.acts[-1] == "close" and job.acts.count("close") == 1


def test_a_job_that_cant_be_asked_is_closed_all_the_same(caplog):
    job = _Job(_unreadable)
    with caplog.at_level(logging.WARNING, logger=opencode_server.log.name):
        _tied_to(job).stop(wait=True)
    assert job.acts == ["terminate", "running", "close"]
    assert "can't be read" in caplog.text and "was not gone" not in caplog.text


def test_an_ordinary_stop_leaves_neither_a_server_nor_a_watchdog(tmp_path):
    server = _started(tmp_path)
    pid = _said(server.last_lines, "server pid")
    first = server.process
    watchdog = getattr(first, "watchdog", None)
    assert (watchdog is not None) == (os.name != "nt")
    server.stop(wait=True)
    assert not _pid_alive(pid) and not _port_open(server.url)
    assert first.poll() is not None
    if watchdog is not None:
        assert watchdog.poll() is not None


def test_a_server_that_cant_be_tied_is_not_started(tmp_path, monkeypatch):
    started = []

    def refuse(args, /, **options):
        started.append(args)
        raise OSError("the watchdog did not start")

    monkeypatch.setattr(moxi_proc, "tie", refuse)
    server = opencode_server.Server("opencode", env=dict(os.environ), cwd=str(tmp_path),
                                    argv=_server_argv())
    with pytest.raises(OSError, match="watchdog"):
        server.start()
    assert started and server.process is None and not server.alive


def test_an_ended_servers_last_lines_are_read_to_the_end_of_its_pipe(tmp_path, monkeypatch):
    # The reading thread is slow: the line that says why must still be among them.
    script = "print('first'); print('Error: the port is taken', flush=True)"
    slow = opencode_server.Server._drain

    def drain(self, proc):
        time.sleep(0.5)
        slow(self, proc)

    monkeypatch.setattr(opencode_server.Server, "_drain", drain)
    server = opencode_server.Server("opencode", env=dict(os.environ), cwd=str(tmp_path),
                                    argv=[sys.executable, "-c", script]).start()
    try:
        assert server.wait_listening(PROC_WAIT_S) is None
        assert server.last_lines == ["first", "Error: the port is taken"]
    finally:
        server.stop(grace=0.1)


def test_the_server_listens_on_loopback_on_a_port_it_chooses_and_logs():
    assert serve_argv("/x/opencode") == ["/x/opencode", "serve", "--hostname", "127.0.0.1",
                                         "--port", "0", "--print-logs", "--log-level",
                                         "INFO"]


def test_the_listening_line_names_the_address():
    line = 'timestamp=x level=INFO message="opencode server listening on http://127.0.0.1:4096"'
    assert LISTENING.search(line).group(1) == "http://127.0.0.1:4096"


def test_a_refused_connection_is_unreachable_and_a_dropped_answer_is_no_answer():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(Unreachable):
        Http(f"http://127.0.0.1:{port}", "pw", timeout=1).request("GET", "/x")

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def swallow():
        conn, _ = listener.accept()
        conn.recv(65536)
        conn.close()                    # read the request, answer nothing

    threading.Thread(target=swallow, daemon=True).start()
    with pytest.raises(NoAnswer):
        Http(f"http://127.0.0.1:{listener.getsockname()[1]}", "pw", timeout=2).request(
            "POST", "/session/ses_x/prompt_async", {"messageID": "msg_x"})
    listener.close()


def test_requests_carry_the_password_as_basic_auth():
    assert Http("http://127.0.0.1:1", "pw").headers()["authorization"] == \
        "Basic b3BlbmNvZGU6cHc="


def test_a_select_session_ask_names_the_session_in_its_body():
    from fake_opencode import FakeOpenCode

    fake = FakeOpenCode(password="pw").start()
    try:
        http = Http(fake.url, "pw")
        assert http.request("POST", "/tui/select-session", {"sessionID": "ses_x"})[0] == 200
        assert fake.selected == ["ses_x"]
        fake.select_answers.append((400, {"name": "BadRequest"}))
        assert http.request("POST", "/tui/select-session", {"sessionID": "ses_y"})[0] == 400
        assert fake.selected == ["ses_x"]
    finally:
        fake.stop()
