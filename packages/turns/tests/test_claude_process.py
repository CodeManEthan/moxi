"""`moxi-turns-endpoint` as a process: its first line, its caller socket once it has the
session id, and its life: it ends on its own SIGTERM, an EPIPE on its stdout
or a change of parent, never on anything the runner says, and a hangup or an interrupt
from a terminal does not end it. With `--headless` it is the same endpoint, its guards
run nobody watching, but in a host's run, where it serves the guards alone. On Windows,
which has neither signal, a test ends it by closing its stdout, and its blank lines are
read past."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import threading
import time

import pytest

from moxi import proc
from moxi_dev.testing import PROC_WAIT_S
import moxi_turns as turns
from claude_runner import post, python
from conftest import write_config
from moxi_turns import claude_leg as leg


ENDPOINT = python("from moxi_turns.claude_endpoint import main\n"
                  "raise SystemExit(main())\n")


def _until(predicate, timeout=PROC_WAIT_S):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


@pytest.fixture
def spawn(turns_env):
    procs = []

    def make(argv=ENDPOINT, env=None):
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=env)
        procs.append(p)
        return p

    yield make
    for p in procs:
        if p.poll() is None:
            p.kill()
        p.wait(timeout=PROC_WAIT_S)


_NO_SIGNALS = pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows has no SIGTERM or SIGHUP; there the endpoint ends with its Claude "
           "Code process or its reader, shown in test_claude_life.py")


def _line(stream):
    """The next line on `stream` that isn't blank, as JSON: on Windows the endpoint writes
    a blank line each second, and the runner reads past them."""
    while True:
        line = stream.readline()
        if not line or line.strip():
            return json.loads(line) if line else None


def _first(p) -> dict:
    first = _line(p.stdout)
    assert first is not None, p.stderr.read().decode()
    return first


def _end(p) -> None:
    """End endpoint `p` cleanly: by SIGTERM, or on Windows, which has none, by closing
    the pipe it writes to."""
    if sys.platform == "win32":
        p.stdout.close()
    else:
        p.send_signal(signal.SIGTERM)
    assert p.wait(timeout=PROC_WAIT_S) == 0


def test_first_line_then_hello_once_the_runner_sends_the_id(spawn):
    p = spawn()
    first = _first(p)
    assert first["op"] == "hello" and first["pid"] == p.pid
    assert turns.find(pid=os.getpid()) is None
    _, answer = post(first["mod_sock"], leg.PATH_REPORT,
                     {"seq": 1, "kind": "session", "session_id": "s-p", "mod_version": "9"})
    assert answer["ok"]
    assert _until(lambda: turns.find(session_id="s-p") is not None)
    s = turns.find(pid=os.getpid())               # its parent is the harness
    assert s.session_id == "s-p" and s.pid == os.getpid()


@_NO_SIGNALS
def test_sigterm_ends_it_with_lost_and_removes_its_dir(spawn):
    p = spawn()
    first = _first(p)
    sock = first["mod_sock"]
    post(sock, leg.PATH_REPORT, {"seq": 1, "kind": "session", "session_id": "s-t"})
    assert _until(lambda: turns.find(session_id="s-t") is not None)
    s = turns.find(session_id="s-t")
    d = s.deliver("x")
    assert _line(p.stdout)["op"] == "submit"
    post(sock, leg.PATH_REPORT, {"seq": 2, "kind": "turn.start", "turn_id": "T"})
    result = []
    t = threading.Thread(target=lambda: result.append(d.wait_ended(5)))
    t.start()
    time.sleep(0.2)
    p.send_signal(signal.SIGTERM)
    assert p.wait(timeout=PROC_WAIT_S) == 0
    t.join(5)
    assert isinstance(result[0], turns.Lost) and not result[0].untied
    assert not os.path.exists(os.path.dirname(sock))


@_NO_SIGNALS
def test_a_hangup_or_an_interrupt_does_not_end_it(spawn):
    p = spawn()
    _first(p)
    p.send_signal(signal.SIGHUP)
    p.send_signal(signal.SIGINT)
    time.sleep(0.3)
    assert p.poll() is None


def test_epipe_on_its_stdout_ends_it(spawn):
    p = spawn()
    first = _first(p)
    post(first["mod_sock"], leg.PATH_REPORT, {"seq": 1, "kind": "session",
                                              "session_id": "s-e"})
    assert _until(lambda: turns.find(session_id="s-e") is not None)
    p.stdout.close()                              # the runner is gone
    # A `live` line meets the closed pipe: the endpoint ends, and may close this call's
    # connection before it answers.
    with contextlib.suppress(turns.TurnsError):
        turns.find(session_id="s-e").facts()
    assert p.wait(timeout=PROC_WAIT_S) == 0
    assert not os.path.exists(os.path.dirname(first["mod_sock"]))


def test_a_change_of_parent_ends_it(spawn):
    # A parent that starts the endpoint and is then killed, as `kill -9` of claude does.
    script = ("import subprocess, sys\n"
              f"p = subprocess.Popen({ENDPOINT!r}, stdin=subprocess.DEVNULL)\n"
              "print(p.pid, flush=True)\n"
              "p.wait()\n")
    parent = spawn(python(script))
    # The endpoint's first line and the parent's pid line share stdout, in either order.
    lines = [_line(parent.stdout) for _ in range(2)]
    first = next(x for x in lines if isinstance(x, dict))
    endpoint_pid = next(x for x in lines if isinstance(x, int))
    assert first["pid"] == endpoint_pid
    endpoint = proc.identity(endpoint_pid)
    assert endpoint is not None
    parent.kill()
    parent.wait()
    assert _until(lambda: not proc.alive(endpoint), timeout=PROC_WAIT_S)
    assert not os.path.exists(os.path.dirname(first["mod_sock"]))


def test_a_broken_config_sends_one_failed_line(spawn, turns_env):
    write_config(turns_env, "[stop_handler]\nwait_ms = 'soon'\n")
    p = spawn()
    first = _first(p)
    assert first["op"] == "failed" and first["leg"] == leg.LEG and first["error"]
    assert p.wait(timeout=PROC_WAIT_S) == 2


@pytest.mark.parametrize("flag", ["--headless", "--guards-only"])
def test_headless_is_the_full_endpoint_with_its_guards_unwatched(spawn, turns_env, flag):
    from moxi_turns.guards import seen

    write_config(turns_env, "[guards]\nremoval = true\nquestion_mode = true\n")
    p = spawn([*ENDPOINT, flag])
    first = _first(p)
    assert first["op"] == "hello" and first["pid"] == p.pid
    assert "prompt_wait_ms" in first and "floors" in first
    # The child loads every installed module's guards; turns' are what this test sets.
    # Nobody is there to answer a question, so question mode is left out.
    assert [e["id"] for e in first["guards"] if e["id"].startswith("turns.")] == [
        "turns.removal", "turns.own-pane-keys"]
    assert first["guards_ok"] is True and first["stand_in"] == []
    assert seen.read_record()["removal"] is True
    post(first["mod_sock"], leg.PATH_REPORT, {"seq": 1, "kind": "session",
                                              "session_id": "s-g"})
    _, answer = post(first["mod_sock"], leg.PATH_GUARD, {
        "call": {"tool": "Bash", "input": {"command": "cd /tmp/x && rm -rf *"}},
        "guards": ["turns.removal"]})
    assert answer["ok"] and answer["deny"]
    # A caller finds it as any session.
    assert _until(lambda: turns.find(session_id="s-g") is not None)
    _end(p)
    assert not os.path.exists(os.path.dirname(first["mod_sock"]))


@pytest.mark.parametrize("flag", ["--headless", "--guards-only"])
def test_in_a_hosts_run_headless_serves_the_guards_alone(spawn, turns_env, flag):
    from moxi_turns.claude_host import CLAUDE_HOST_ENV

    write_config(turns_env, "[guards]\nremoval = true\nquestion_mode = true\n")
    # This process stands in for the run's Claude Code, so its parent is the host.
    p = spawn([*ENDPOINT, flag], env={**os.environ, CLAUDE_HOST_ENV: str(os.getppid())})
    first = _first(p)
    assert first["op"] == "hello" and first["pid"] == p.pid
    assert "prompt_wait_ms" not in first and "floors" not in first
    assert [e["id"] for e in first["guards"] if e["id"].startswith("turns.")] == [
        "turns.removal", "turns.own-pane-keys"]
    _, answer = post(first["mod_sock"], leg.PATH_REPORT, {"seq": 1, "kind": "session",
                                                          "session_id": "s-hosted"})
    assert answer["ok"]
    _, answer = post(first["mod_sock"], leg.PATH_GUARD, {
        "call": {"tool": "Bash", "input": {"command": "cd /tmp/x && rm -rf *"}},
        "guards": ["turns.removal"]})
    assert answer["ok"] and answer["deny"]
    _, answer = post(first["mod_sock"], leg.PATH_STOP, {"stop_hook_active": False})
    assert answer["ok"] and answer["reason"] is None
    # No caller finds it: the host's endpoint is the session's one endpoint.
    time.sleep(0.3)
    assert turns.find(session_id="s-hosted") is None
    _end(p)
    assert not os.path.exists(os.path.dirname(first["mod_sock"]))


def test_a_host_stamp_whose_pid_is_not_the_runs_parent_gets_the_full_endpoint(
        spawn, turns_env):
    from moxi_turns.claude_host import CLAUDE_HOST_ENV

    # A Claude Code a host's run starts in turn inherits the stamp; its parent is not
    # the host, so its endpoint is the full one.
    p = spawn([*ENDPOINT, "--headless"],
              env={**os.environ, CLAUDE_HOST_ENV: str(os.getpid())})
    first = _first(p)
    assert first["op"] == "hello" and "prompt_wait_ms" in first
    post(first["mod_sock"], leg.PATH_REPORT, {"seq": 1, "kind": "session",
                                              "session_id": "s-nested"})
    assert _until(lambda: turns.find(session_id="s-nested") is not None)
    _end(p)


def test_headless_with_a_broken_config_sends_one_failed_line(spawn, turns_env):
    write_config(turns_env, "[stop_handler]\nwait_ms = 'soon'\n")
    p = spawn([*ENDPOINT, "--headless"])
    first = _first(p)
    assert first["op"] == "failed" and first["leg"] == leg.LEG and first["error"]
    assert p.wait(timeout=PROC_WAIT_S) == 2
