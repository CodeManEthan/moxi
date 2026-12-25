"""Claude's interactive endpoint (`moxi-turns-endpoint` with no `--harness`) at its start,
as a process: on every system it prints its hello and answers on `mod.sock`, and where it
can't start it ends with the leg's `failed` first line saying why and a non-zero exit,
never a traceback. On Windows `mod.sock` past 107 bytes moves to its short path, the
access lists of its folders and socket name this user alone, and a link or a junction at
version 2's root or at the short path's folder is refused with nothing made in its
target."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from moxi_dev.testing import PROC_WAIT_S, short_root
from claude_runner import post
from conftest import write_config
from moxi import files
from moxi_turns import claude_leg as leg
from moxi_turns import client, protocol

windows_only = pytest.mark.skipif(sys.platform != "win32",
                                  reason="Windows: its folders, short path and junctions")

#: Claude's endpoint started as the runner starts it: no arguments, nothing on stdin.
ENDPOINT = ("from moxi_turns.claude_endpoint import main\n"
            "raise SystemExit(main())\n")

#: The same, on a signal module with no SIGHUP, as Windows' has none.
NO_SIGHUP_ENDPOINT = ("import signal\n"
                      "vars(signal).pop('SIGHUP', None)\n" + ENDPOINT)


def started(source: str) -> subprocess.CompletedProcess[str]:
    """Run `source` in a child Python with stdin empty, under the test's environment
    (`turns_env`'s config and runtime roots), and wait for it to end by itself. The
    endpoint redirects fd 1 and ignores SIGINT, so it never runs in pytest's own process."""
    return subprocess.run([sys.executable, "-c", source], stdin=subprocess.DEVNULL,
                          capture_output=True, encoding="utf-8", timeout=PROC_WAIT_S)


def failed_line(done: subprocess.CompletedProcess[str]) -> dict:
    """The leg's first line of an endpoint that ended at start, checked to be `failed`
    with a reason, after a non-zero exit with no traceback."""
    assert done.returncode != 0, done.stderr
    assert "Traceback" not in done.stderr, done.stderr
    lines = done.stdout.splitlines()
    assert lines, done.stderr
    first = json.loads(lines[0])
    assert (first["op"], first["leg"]) == (leg.LINE_FAILED, leg.LEG), first
    assert first["error"], first
    return first


class Serving:
    """A started endpoint whose lines are read as they come, ended at the test's end."""

    def __init__(self) -> None:
        self.process = subprocess.Popen([sys.executable, "-c", ENDPOINT],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
        self.lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            if line.strip():                # on Windows a blank line comes each second
                self.lines.put(json.loads(line))
        self.lines.put(None)

    def first(self) -> dict:
        line = self.lines.get(timeout=PROC_WAIT_S)
        assert line is not None, self.process.stderr.read().decode()
        return line

    def end(self) -> None:
        self.process.terminate()
        self.process.wait(PROC_WAIT_S)
        self.process.stderr.close()


@pytest.fixture
def serving():
    made = []

    def start() -> Serving:
        made.append(Serving())
        return made[-1]

    yield start
    for one in made:
        one.end()


def v2() -> Path:
    """Version 2's root in the test's runtime directory, its parents made."""
    root = protocol.v2_root(client.runtime_dir())
    root.parent.mkdir(parents=True, exist_ok=True)
    return root


@pytest.fixture
def short_local(monkeypatch):
    """A short local application data folder, so the short path fits whatever the test
    home's length."""
    local = Path(short_root()) / "L"
    monkeypatch.setenv("WIN_PD_OVERRIDE_LOCAL_APPDATA", str(local))
    return local


def junction(at: Path, tmp_path: Path) -> Path:
    import _winapi

    target = tmp_path / "target"
    target.mkdir()
    at.parent.mkdir(parents=True, exist_ok=True)
    _winapi.CreateJunction(str(target), str(at))
    return target


def test_the_endpoint_prints_its_hello_and_answers_on_mod_sock(turns_env, serving):
    endpoint = serving()
    hello = endpoint.first()
    assert (hello["op"], hello["leg"]) == (leg.LINE_HELLO, leg.LEG), hello
    sock = Path(hello["mod_sock"])
    assert sock.name == protocol.MOD_SOCK and sock.parent.parent == v2()
    status, answer = post(str(sock), leg.PATH_CONTEXT, {
        "event": "ready", "source": "startup", "session_id": "s-1"})
    assert status == 200 and "context" in answer, answer
    assert files.is_private(v2()) and files.is_private(sock.parent)
    if sys.platform == "win32":
        assert files.is_private(sock)


@windows_only
def test_a_long_mod_sock_path_is_served_at_its_short_path(turns_env, short_local,
                                                          monkeypatch, serving):
    runtime = turns_env / ("r" * 80)
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(runtime))
    hello = serving().first()
    assert hello["op"] == leg.LINE_HELLO, hello
    sock = Path(hello["mod_sock"])
    assert sock.parent == short_local / protocol.SHORT_DIR
    assert len(os.fsencode(str(sock))) < 108
    status, answer = post(str(sock), leg.PATH_CONTEXT, {
        "event": "ready", "source": "startup", "session_id": "s-1"})
    assert status == 200 and "context" in answer, answer
    assert files.is_private(sock.parent) and files.is_private(sock)


@windows_only
def test_a_short_path_too_long_as_well_is_refused_naming_both(turns_env, tmp_path,
                                                              monkeypatch):
    monkeypatch.setenv("WIN_PD_OVERRIDE_LOCAL_APPDATA", str(turns_env / ("l" * 90)))
    long_path = turns_env / ("d" * 110) / protocol.MOD_SOCK
    with pytest.raises(OSError) as caught:
        protocol.endpoint_socket(long_path.parent, protocol.MOD_SOCK)
    assert str(caught.value).count("' is ") == 2, caught.value
    assert protocol.CLAUDE_SOCKET in str(caught.value)
    assert "too long as well" in str(caught.value)
    assert "MOXI_HOME or MOXI_TURNS_RUNTIME_DIR" in str(caught.value)
    # Codex's sockets keep their long path, and their own refusal at the listen.
    assert protocol.endpoint_socket(long_path.parent, protocol.CODEX_APP_SOCK) == str(
        long_path.parent / protocol.CODEX_APP_SOCK)


@windows_only
def test_a_junction_at_version_twos_root_is_refused_with_nothing_made_in_it(turns_env,
                                                                           tmp_path):
    target = junction(v2(), tmp_path)
    first = failed_line(started(ENDPOINT))
    assert first["error"].startswith("the endpoint's directory: "), first
    assert "link or a junction" in first["error"], first
    assert os.listdir(target) == []


@windows_only
def test_a_junction_at_moxi_s_is_refused_with_nothing_made_in_it(
        turns_env, tmp_path, short_local, monkeypatch):
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(turns_env / ("r" * 80)))
    target = junction(short_local / protocol.SHORT_DIR, tmp_path)
    first = failed_line(started(ENDPOINT))
    assert first["error"].startswith("mod.sock: "), first
    assert "link or a junction" in first["error"], first
    assert os.listdir(target) == []


@windows_only
def test_a_socket_whose_list_names_others_is_refused_and_its_server_closed(turns_env):
    patched = ("from moxi import files\nfiles.is_private = lambda path: False\n"
               + ENDPOINT)
    first = failed_line(started(patched))
    assert first["error"].startswith("mod.sock: "), first
    assert "grants access to others" in first["error"], first
    assert [p for p in v2().iterdir() if p.is_dir()] == []      # closed and removed


def test_a_v2_root_that_cannot_be_made_ends_in_a_failed_line(turns_env):
    v2().write_text("not a directory")
    first = failed_line(started(ENDPOINT))
    assert first["error"].startswith("the endpoint's directory: "), first


def test_a_system_with_no_sighup_gets_past_the_signals_to_the_failed_line(turns_env):
    # A renamed key makes the config unreadable, so the endpoint ends at its first
    # failed branch on every system, past the lines that set its signals.
    write_config(turns_env, '[guards]\non = ["turns.removal"]\n')
    done = started(NO_SIGHUP_ENDPOINT)
    first = failed_line(done)
    assert done.returncode == 2, done.stderr
    assert "guards.on" in first["error"], first
