"""`scripts/opencode-home-check.py`: it reads what an OpenCode session would load from a
HOME, and it must never remove a file of the person's own OpenCode. These pin its
cleanup and its refusal; the reads themselves need a real `opencode`."""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from moxi_dev.testing import PROC_WAIT_S
import psutil
import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "opencode-home-check.py"


@pytest.fixture(scope="module")
def check():
    spec = importlib.util.spec_from_file_location("opencode_home_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def touch(path: Path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class FakeLifeline:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


class FakeProcess:
    def __init__(self, output: bytes):
        self.lifeline = FakeLifeline()
        self.pid = 4102
        self.stdout = io.BytesIO(output)
        self.waits = []

    def poll(self):
        return None

    def wait(self, *, timeout):
        self.waits.append(timeout)
        return 0


def test_the_check_starts_and_stops_its_own_bare_server(check, monkeypatch, tmp_path):
    proc = FakeProcess(b"level=INFO opencode server listening on http://127.0.0.1:4102\n")
    tied = []
    groups = []

    def tie(argv, **kwargs):
        tied.append((argv, kwargs))
        return proc

    monkeypatch.setattr(check.moxi_proc, "tie", tie)
    monkeypatch.setattr(check.os, "killpg", lambda pid, sig: groups.append((pid, sig)),
                        raising=False)
    server = check.OpenCodeServer("opencode", env={"HOME": str(tmp_path)}, cwd=str(tmp_path))
    server.start()
    assert server.wait_listening(1.0) == "http://127.0.0.1:4102"
    argv, kwargs = tied.pop()
    assert argv == ["opencode", "serve", "--hostname", "127.0.0.1", "--port", "0",
                    "--print-logs", "--log-level", "INFO"]
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["stdout"] is subprocess.PIPE
    assert kwargs["stderr"] is subprocess.STDOUT
    if os.name == "posix":
        assert kwargs["start_new_session"] is True
        assert "creationflags" not in kwargs
    else:
        assert kwargs["creationflags"] == subprocess.CREATE_NEW_PROCESS_GROUP
        assert "start_new_session" not in kwargs
    server.stop(grace_s=0.1)
    assert proc.lifeline.closed
    assert proc.waits == ([0.1, 0.1] if os.name == "posix" else [0.1])
    assert groups == ([(proc.pid, check.signal.SIGTERM)] if os.name == "posix" else [])


def test_json_requests_use_opencodes_basic_auth(check, monkeypatch):
    calls = []

    class Response:
        status = 200

        @staticmethod
        def read():
            return b'{"answer": 42}'

    class Connection:
        def __init__(self, host, port, *, timeout):
            calls.append((host, port, timeout))

        def request(self, method, path, *, body, headers):
            calls.append((method, path, body, headers))

        @staticmethod
        def getresponse():
            return Response()

        @staticmethod
        def close():
            pass

    monkeypatch.setattr(check.http.client, "HTTPConnection", Connection)
    status, body = check.request_json(
        "http://127.0.0.1:4102", "secret", "POST", "/session", {"title": "check"},
        timeout_s=2.0)
    assert (status, body) == (200, {"answer": 42})
    assert calls[0] == ("127.0.0.1", 4102, 2.0)
    method, path, raw, headers = calls[1]
    assert (method, path, json.loads(raw)) == ("POST", "/session", {"title": "check"})
    token = base64.b64encode(b"opencode:secret").decode()
    assert headers["authorization"] == f"Basic {token}"


def test_only_new_state_of_opencodes_own_written_during_the_run_is_removed(check,
                                                                          tmp_path):
    home = tmp_path / "home"
    share = home / ".local/share/opencode"
    kept_db = touch(share / "storage" / "his-session.json", "his")
    early = touch(share / "log" / "early.log")         # new, but written before the run
    old_ns = time.time_ns() - 10_000_000_000
    os.utime(early, ns=(old_ns, old_ns))
    before = check.snapshot(check.opencode_dirs(home))
    before.pop(str(early))                               # it is new to the check...
    # The run starts by the files' own clock. A file's time is the kernel's coarse
    # clock, which can stand a tick behind `time.time_ns()`, so a file written right
    # after reading that could look older than the start.
    started = touch(tmp_path / "started").stat().st_mtime_ns
    touch(share / "opencode.db")
    touch(share / "opencode.db-wal")
    touch(share / "log" / "2026-10-04T000000.log")
    touch(home / ".local/state/opencode/locks/lock-1")
    touch(home / ".opencode/.gitignore")
    stranger = touch(share / "storage" / "new-of-his.json")    # new, not OpenCode's own
    kept_db.write_text("his, changed")
    after = check.snapshot(check.opencode_dirs(home))
    remove, new_left, changed = check.plan_cleanup(before, after, started, home)
    names = {Path(p).relative_to(home).as_posix() for p in remove}
    assert names == {".local/share/opencode/opencode.db",
                     ".local/share/opencode/opencode.db-wal",
                     ".local/share/opencode/log/2026-10-04T000000.log",
                     ".local/state/opencode/locks", ".local/state/opencode/locks/lock-1",
                     ".opencode/.gitignore"}
    assert str(stranger) in new_left
    assert str(early) in new_left, "...but it was written before the run, so it stays"
    assert changed == [str(kept_db)]
    removed = check.remove_paths(remove, after)
    assert set(removed) == set(remove)
    assert kept_db.exists() and stranger.exists() and early.exists()


def test_it_refuses_while_another_opencode_runs(check, tmp_path, capsys):
    fake = tmp_path / "opencode"
    # Python started under the name `opencode`: it waits on its stdin with no child
    # until the kill, and every system shows the name it was started under. It is the
    # interpreter binary this process runs as, not `sys.executable`: a macOS framework
    # build's `bin/python` (GitHub's hosted runner has one) re-executes the one in its
    # app bundle, and that start drops the name.
    proc = subprocess.Popen(["opencode", "-c", "import sys; sys.stdin.read()"],
                            executable=psutil.Process().exe(), stdin=subprocess.PIPE)
    try:
        time_limit = time.monotonic() + PROC_WAIT_S
        while time.monotonic() < time_limit and not any(
                pid == proc.pid for pid, _ in check.other_opencode()):
            time.sleep(0.05)
        assert any(pid == proc.pid for pid, _ in check.other_opencode())
        assert check.main(["--home", str(tmp_path / "home"), "--opencode", str(fake)]) == 2
        assert "another opencode process is running" in capsys.readouterr().out
    finally:
        proc.kill()
        proc.wait()
        proc.stdin.close()


def test_an_opencode_that_starts_during_the_check_means_nothing_is_removed(
        check, tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    touch(home / ".claude" / "CLAUDE.md", "a line of instructions long enough to find\n")
    calls = iter([[], [(4242, "opencode tui")]])
    monkeypatch.setattr(check, "other_opencode", lambda exclude=(): next(calls))

    def read_once(binary, env, work, capture):
        touch(home / ".local/share/opencode/opencode.db")
        return {"skills": [], "sent": ""}

    monkeypatch.setattr(check, "read_once", read_once)
    check.main(["--home", str(home), "--opencode", "/bin/true"])
    out = capsys.readouterr().out
    assert "nothing was removed" in out
    assert (home / ".local/share/opencode/opencode.db").exists()
