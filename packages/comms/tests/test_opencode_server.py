"""The opencode roster, the server's argv and log format, the HTTP client's two kinds
of failure, and the server ending with the process that started it."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading

import psutil
import pytest
from moxi_dev.testing import PROC_WAIT_S, console_script
from conftest import wait_until, write_config

from moxi_comms.adapters import opencode_roster as roster
from moxi_comms.adapters.opencode_server import (Http, NoAnswer, Server, Unreachable,
                                                 parse_stream_line, serve_argv)
from moxi_comms.config import ConfigError

#: One request line exactly as OpenCode 1.18.34 wrote it with `--print-logs
#: --log-level INFO`. The line is a log format, not an API: a release that changes it
#: fails here before the model watch quietly stops seeing requests.
MEASURED = ("timestamp=2026-10-05T00:38:30.750Z level=INFO run=0a1b2c3d message=stream "
            "providerID=ollama modelID=qwen3.5-4b-b9-32k "
            "session.id=ses_0123456789abcdefABCDEFGHIJ small=true agent=title "
            "mode=primary\n")


def test_the_request_line_measured_on_1_18_34_parses():
    assert parse_stream_line(MEASURED) == {
        "provider": "ollama", "model": "qwen3.5-4b-b9-32k",
        "session": "ses_0123456789abcdefABCDEFGHIJ", "small": True, "agent": "title"}


@pytest.mark.parametrize("line", [
    "timestamp=x level=INFO message=\"opencode server listening on http://127.0.0.1:4096\"",
    "timestamp=x level=INFO message=streaming providerID=a modelID=b",
    "random text mentioning message=stream but no fields",
])
def test_other_lines_are_not_requests(line):
    assert parse_stream_line(line) is None


def test_the_server_listens_on_loopback_on_a_port_it_chooses_and_logs_requests():
    assert serve_argv("/x/opencode") == ["/x/opencode", "serve", "--hostname", "127.0.0.1",
                                         "--port", "0", "--print-logs", "--log-level",
                                         "INFO"]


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


#: A stand-in `opencode serve`: it starts a child of its own, writes both pids to
#: `$PIDS_FILE`, says where it listens, and waits to be ended.
SERVE_WITH_CHILD = (
    "import json, os, subprocess, sys, time\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
    "with open(os.environ['PIDS_FILE'] + '.tmp', 'w') as fh:\n"
    "    json.dump([os.getpid(), child.pid], fh)\n"
    "os.replace(os.environ['PIDS_FILE'] + '.tmp', os.environ['PIDS_FILE'])\n"
    "print('opencode server listening on http://127.0.0.1:1', flush=True)\n"
    "time.sleep(600)\n")

#: The wrapper's part, run as a process of its own: start the server and wait.
START_AND_WAIT = (
    "import os, sys, time\n"
    "from moxi_comms.adapters.opencode_server import Server\n"
    "server = Server(sys.argv[1], env=dict(os.environ), cwd=os.getcwd()).start()\n"
    "assert server.wait_listening(30), 'the stand-in never said where it listens'\n"
    "print('up', flush=True)\n"
    "time.sleep(600)\n")


def gone(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def stand_in(tmp_path):
    (tmp_path / "bin").mkdir()
    return console_script(tmp_path / "bin", "opencode", SERVE_WITH_CHILD)


def server_pids(pids_file) -> list:
    assert wait_until(pids_file.exists, PROC_WAIT_S), "the stand-in server never started"
    return json.loads(pids_file.read_text())


def test_the_server_and_what_it_started_end_when_the_wrapper_is_killed(tmp_path):
    binary = stand_in(tmp_path)
    pids_file = tmp_path / "pids.json"
    env = dict(os.environ, PIDS_FILE=str(pids_file))
    wrapper = subprocess.Popen([sys.executable, "-c", START_AND_WAIT, str(binary)], env=env,
                               cwd=tmp_path, stdout=subprocess.PIPE, text=True)
    try:
        assert wrapper.stdout.readline() == "up\n"
        pids = server_pids(pids_file)
        assert not any(gone(pid) for pid in pids)
        wrapper.kill()
        wrapper.wait(PROC_WAIT_S)
        assert wait_until(lambda: all(gone(pid) for pid in pids), PROC_WAIT_S), \
            f"still running after the wrapper was killed: {pids}"
    finally:
        if wrapper.poll() is None:
            wrapper.kill()
            wrapper.wait()


def test_stop_ends_the_server_and_what_it_started(tmp_path):
    binary = stand_in(tmp_path)
    pids_file = tmp_path / "pids.json"
    server = Server(str(binary), env=dict(os.environ, PIDS_FILE=str(pids_file)),
                    cwd=str(tmp_path)).start()
    try:
        assert server.wait_listening(PROC_WAIT_S) == "http://127.0.0.1:1"
        pids = server_pids(pids_file)
        server.stop(grace=PROC_WAIT_S)
        assert not server.alive
        assert wait_until(lambda: all(gone(pid) for pid in pids), PROC_WAIT_S), \
            f"still running after stop: {pids}"
    finally:
        server.stop(grace=1)


def write(tmp_path, text):
    """Write `text` as comms' config file, with each `[agents.` row under `[opencode]`.
    Returns None: `roster.load(None)` reads the file under this test's roots."""
    write_config(None, text.replace("[agents.", "[opencode.agents."))
    return None


def test_a_row_loads_with_the_default_model_and_its_session_file(tmp_path):
    path = write(tmp_path, '[agents."coder@proj-a"]\ncwd = "/w"\n'
                           'directors = ["main"]\n')
    agent = roster.load(path).require("coder@proj-a")
    assert (agent.cwd, agent.models) == ("/w", list(roster.DEFAULT_MODELS))
    assert agent.session_file == roster.session_path("coder@proj-a")
    assert agent.directors == ["main", "fleet-lead"], "a bare director is the global identity"
    env = agent.env({"MOXI_COMMS_DIRECTORS": "boss@x", "PATH": "/bin"})
    assert (env["MOXI_COMMS_NAME"], env["MOXI_COMMS_SCOPE"]) == ("coder", "proj-a")
    assert "MOXI_COMMS_SLOT" not in env
    assert env["MOXI_COMMS_DIRECTORS"] == "main,fleet-lead", \
        "the wrapper's own grant never leaks"


def test_a_model_list_names_the_default_and_then_its_fallbacks(tmp_path):
    path = write(tmp_path, '[agents."coder@proj-a"]\ncwd = "/w"\n'
                           'model = ["opencode/a", "opencode/b"]\n')
    assert roster.load(path).require("coder@proj-a").models == ["opencode/a", "opencode/b"]


@pytest.mark.parametrize("row,why", [
    ('slot = 6\ncwd = "/w"\n', "remove it: comms has no slots"),
    ('model = "nope"\n', "no cwd"),
    ('cwd = "/w"\nmodel = "nope"\n', "provider/model"),
    ('cwd = "/w"\nport = 4096\n', "unknown key"),
    # A made-up key, joined at run time so no file in the tree holds it whole.
    ('cwd = "/w"\napi_key = "' + "".join(("s", "k-"))
     + 'abcdefghijklmnopqrstuvwxyz0123456789"\n', ""),
])
def test_a_bad_row_is_refused(tmp_path, row, why):
    path = write(tmp_path, f'[agents."coder@proj-a"]\n{row}')
    with pytest.raises(ConfigError) as caught:
        roster.load(path)
    assert why in str(caught.value)


def test_an_identity_the_roster_does_not_name_starts_nothing(tmp_path):
    with pytest.raises(ConfigError) as caught:
        roster.load(write(tmp_path, "")).require("ghost@proj-a")
    assert "registering an identity never starts one" in str(caught.value)


def test_a_row_takes_the_default_model_it_does_not_name(tmp_path):
    write(tmp_path, '[opencode.defaults]\nmodel = "opencode/d"\n'
                    '[agents."coder@proj-a"]\ncwd = "/w"\n'
                    '[agents."reviewer@proj-a"]\ncwd = "/w"\nmodel = "opencode/o"\n')
    loaded = roster.load()
    assert loaded.require("coder@proj-a").models == ["opencode/d"]
    assert loaded.require("reviewer@proj-a").models == ["opencode/o"]


@pytest.mark.parametrize("row,why", [
    ("slot = 6\n", "remove it: comms has no slots"),
    ('session_file = "/tmp/s.json"\n', "one identity's own"),
    ("port = 4096\n", "unknown key"),
    # The defaults hold the model alone.
    ('directors = ["main"]\n', "one identity's own"),
    ('cwd = "/w"\n', "one identity's own"),
    ('binary = "/bin/oc"\n', "one identity's own"),
    ('model = "no-slash"\n', "provider/model"),
])
def test_defaults_refuse_a_key_of_one_identity_or_an_unknown_one(tmp_path, row, why):
    write(tmp_path, f"[opencode.defaults]\n{row}")
    with pytest.raises(ConfigError) as caught:
        roster.load()
    assert why in str(caught.value) and "[opencode.defaults]" in str(caught.value)


def test_the_binary_is_the_rows_then_path_then_the_installers_dir(tmp_path,
                                                                        monkeypatch):
    own = tmp_path / "own" / "opencode"
    own.parent.mkdir()
    own.write_text("#!/bin/sh\n")
    own.chmod(0o755)
    assert roster.resolve_binary(str(own)) == str(own)
    (tmp_path / "bin").mkdir()
    on_path = console_script(tmp_path / "bin", "opencode")
    # A PATH lookup on Windows spells the suffix as PATHEXT does; the case doesn't matter.
    found = roster.resolve_binary(None, path=str(on_path.parent))
    assert os.path.normcase(found) == os.path.normcase(on_path)
    installed = tmp_path / "home" / ".opencode" / "bin" / "opencode"
    installed.parent.mkdir(parents=True)
    installed.write_text("#!/bin/sh\n")
    installed.chmod(0o755)
    monkeypatch.setattr(roster, "INSTALL_DIR", installed.parent)
    assert roster.resolve_binary(None, path=str(tmp_path / "empty")) == str(installed)
