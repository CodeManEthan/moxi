"""The OpenCode host entry, `moxi-turns-opencode-host`: its flags, whether it can start,
its window, and the host as a process of its own over the stub `opencode` binary."""

from __future__ import annotations

import itertools
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import fake_opencode
from moxi import proc as moxi_proc
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns import client as turns_client
from moxi_turns import opencode, opencode_host
from moxi_turns.codex_host import UsageError
from moxi_turns.opencode_host import OpenCodeWindow, launch_args, main
from conftest import end_endpoint
from test_opencode_host import World

LINUX = pytest.mark.skipif(not sys.platform.startswith("linux"),
                           reason="the host's process tests read /proc and use a pty")
HOST = Path(sys.executable).parent / (
    "moxi-turns-opencode-host.exe" if os.name == "nt" else "moxi-turns-opencode-host")
#: How long a host gets to come up, or to end once asked.
WAIT = 30.0


# -- the flags ---------------------------------------------------------------------------

def _args(tmp_path, *flags) -> dict:
    return launch_args(["--cwd", str(tmp_path), *flags])


def test_the_flags_give_launchs_keywords(tmp_path):
    options = tmp_path / "config.json"
    options.write_text(json.dumps({"model": "p/file", "default_agent": "plan",
                                   "permission": {"bash": "ask"}}))
    words = tmp_path / "instructions.md"
    words.write_text("Answer in one line.")
    extra = [str(tmp_path / "one.md"), str(tmp_path / "two.md")]
    got = _args(tmp_path, "--options-file", str(options), "--model", "p/flag",
                "--instructions-file", str(words),
                "--instruction-file", extra[0], "--instruction-file", extra[1],
                "--resume", "ses_1")
    assert got == {"cwd": str(tmp_path), "instructions": "Answer in one line.",
                   "instruction_files": extra,
                   "options": {"model": "p/flag", "default_agent": "plan",
                               "permission": {"bash": "ask"}},
                   "resume": "ses_1", "fork": None, "window": True, "asks": None}
    assert _args(tmp_path, "--agent", "build", "--fork", "ses_2")["options"] == {
        "default_agent": "build"}
    assert _args(tmp_path, "--fork", "ses_2")["fork"] == "ses_2"
    assert opencode.launch_args is not launch_args
    assert opencode.launch_args(["--cwd", str(tmp_path)]) == _args(tmp_path)


@pytest.mark.parametrize("flags,window,asks", [
    ((), True, None),
    (("--auto-approve",), True, None),
    (("--no-window",), False, "reject"),
    (("--no-window", "--auto-approve"), False, "once"),
])
def test_a_host_with_no_window_answers_asks_and_one_with_a_window_leaves_them(
        tmp_path, flags, window, asks):
    got = _args(tmp_path, *flags)
    assert (got["window"], got["asks"]) == (window, asks)
    assert got["asks"] in (None, *opencode.ASK_ANSWERS)


def test_a_windowed_auto_approve_host_leaves_questions_to_the_person(tmp_path):
    got = _args(tmp_path, "--auto-approve")
    harness = opencode.OpenCodeHarness(tmp_path, binary="/x/opencode", asks=got["asks"])
    question = {"id": "que_1", "sessionID": "ses_1"}
    assert got["window"] is True
    assert harness._ask_of(opencode.QUESTION_ASKED, question, "ses_1") is None


@pytest.mark.parametrize("flags,words", [
    (("--resume", "a", "--fork", "b"), "not allowed with"),
    (("--resume", " "), "--resume names a session id"),
    (("--fork", ""), "--fork names a session id"),
    (("--window",), "unrecognized arguments"),
    (("--mod", "p/m"), "unrecognized arguments"),
])
def test_a_refused_flag_exits_2_before_anything_starts(tmp_path, capsys, flags, words):
    assert main(["--cwd", str(tmp_path), *flags]) == 2
    err = capsys.readouterr().err
    assert err.startswith("moxi-turns-opencode-host: ") and words in err


@pytest.mark.parametrize("options,words", [
    ({"instructions": ["x.md"]}, "keys turns owns: instructions"),
    (["model"], "not a JSON object"),
])
def test_an_options_file_the_host_refuses_exits_2(tmp_path, capsys, options, words):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(options))
    assert main(["--cwd", str(tmp_path), "--options-file", str(path)]) == 2
    assert words in capsys.readouterr().err


def test_missing_files_and_dirs_are_usage_errors(tmp_path):
    for flags in (["--cwd", str(tmp_path / "none")],
                  ["--cwd", str(tmp_path), "--options-file", str(tmp_path / "none")],
                  ["--cwd", str(tmp_path), "--instructions-file", str(tmp_path / "none")]):
        with pytest.raises(UsageError):
            launch_args(flags)
    with pytest.raises(TypeError):
        launch_args(f"--cwd {tmp_path}")


# -- whether it can start ------------------------------------------------------------------

def test_the_entry_is_declared_and_needs_no_extra():
    from importlib.metadata import entry_points

    from moxi_turns import module

    found = {e.name: e.value for e in entry_points(group="console_scripts")}
    assert found["moxi-turns-opencode-host"] == "moxi_turns.opencode_host:main"
    assert "moxi-turns-opencode-host" not in module.GATED
    assert HOST.exists()


@pytest.mark.parametrize("binary,unix,available", [
    ("/x/opencode", True, True),
    (None, True, False),
    ("/x/opencode", False, True),
    (None, False, False),
])
def test_the_host_is_available_by_the_binary_alone(monkeypatch, binary, unix,
                                                               available):
    import moxi_turns

    monkeypatch.setattr(opencode, "resolve_binary", lambda path=None: binary)
    if unix:
        monkeypatch.setattr(socket, "AF_UNIX", object(), raising=False)
    else:
        # A Windows Python without Unix sockets gives the same answer.
        monkeypatch.delattr(socket, "AF_UNIX", raising=False)
    assert moxi_turns.opencode_host_available is opencode_host.opencode_host_available
    assert moxi_turns.opencode_host_available() is available
    assert "opencode_host_available" in moxi_turns.__all__


def test_no_opencode_host_module_names_a_raw_socket():
    import moxi_turns.guards_ping as guards_ping
    import moxi_turns.opencode as _opencode
    import moxi_turns.opencode_host as _opencode_host
    import moxi_turns.opencode_plugin as _opencode_plugin
    import moxi_turns.opencode_server as _opencode_server

    for module in (_opencode, _opencode_host, _opencode_server, _opencode_plugin,
                   guards_ping):
        source = Path(module.__file__).read_text(encoding="utf-8")
        for name in ("AF_UNIX", "protocol.connect", "protocol.probe", "LineConn"):
            assert name not in source, (module.__name__, name)


def test_opencode_launch_config_is_public():
    from pathlib import Path as _Path

    assert {"config_content", "launch_config"} <= set(opencode.__all__)
    assert opencode.launch_config({"model": "p/m"}, None) == {"model": "p/m"}
    given = _Path("/x/instructions.md")
    assert opencode.launch_config({}, given) == {"instructions": [str(given)]}
    assert opencode.launch_config({}, given, ["/x/one.md", "/x/two.md"]) == {
        "instructions": [str(given), "/x/one.md", "/x/two.md"]}
    assert opencode.launch_config(
        {"mcp": {"moxi": {"type": "local"}}}, None,
        base={"mcp": {"mine": {"type": "remote"}}, "theme": "mine"}) == {
            "mcp": {"mine": {"type": "remote"}, "moxi": {"type": "local"}},
            "theme": "mine"}


# -- the window, in process ------------------------------------------------------------------

@pytest.fixture
def windowed(turns_env, tmp_path, monkeypatch):
    """A host on in-process fake servers, and a factory for its window on a pty, with
    the stub `opencode` as the window's binary."""
    records = tmp_path / "records"
    records.mkdir()
    monkeypatch.setenv("FAKE_OPENCODE_DIR", str(records))
    binary = fake_opencode.install(tmp_path / "bin")
    master, slave = os.openpty()
    threading.Thread(target=_drain, args=(master,), daemon=True).start()
    world = World(tmp_path)
    made = []

    def make():
        h = opencode.OpenCodeHarness(tmp_path, binary=str(binary),
                                     server_factory=world.factory,
                                     backoff_factory=lambda: itertools.repeat(0.05))
        opencode._run(h, window=OpenCodeWindow(h, fd=slave, binary=str(binary)))
        made.append(h)
        return h, world, records

    yield make
    for h in made:
        end_endpoint(h.endpoint)
    os.close(slave)
    os.close(master)


def _drain(fd):
    while True:
        try:
            if not os.read(fd, 4096):
                return
        except OSError:
            return


def _windows(records):
    return [e for e in fake_opencode.events(records) if e["event"] == "window"]


@LINUX
def test_the_window_attaches_to_the_session_and_its_close_ends_the_session(windowed):
    h, world, records = windowed()
    assert _until(lambda: _windows(records))
    [window] = _windows(records)
    assert window["session"] == h.session_id and window["url"] == world.fake.url
    assert window["password"] is True and window["stdin_tty"] is True
    (records / "quit-window").touch()
    assert h.endpoint.wait_closed(WAIT)
    assert h.endpoint.gone_reason == "the OpenCode window closed with status 0"


@LINUX
def test_a_window_whose_server_was_replaced_opens_again_on_the_new_one(windowed):
    h, world, records = windowed()
    assert _until(lambda: _windows(records))
    first = world.fake.url
    world.servers[-1].kill()
    assert _until(lambda: len(_windows(records)) == 2)
    second = _windows(records)[1]
    assert second["url"] == world.fake.url != first
    assert second["session"] == h.session_id
    assert not h.endpoint.is_gone
    (records / "quit-window").touch()
    assert h.endpoint.wait_closed(WAIT)


def test_a_window_needs_a_terminal(tmp_path, monkeypatch):
    from moxi_turns import codex_window

    monkeypatch.setattr(codex_window, "terminal_fd", lambda: None)
    with pytest.raises(RuntimeError, match="controlling terminal"):
        OpenCodeWindow(opencode.OpenCodeHarness(tmp_path))
    assert opencode_host.window_argv("/b/opencode", "http://h:1", "ses_1") == [
        "/b/opencode", "attach", "http://h:1", "--session", "ses_1"]


# -- the host as a process ---------------------------------------------------------------

class Rig:
    def __init__(self, tmp_path: Path):
        self.records = tmp_path / "records"
        self.records.mkdir()
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.logs = tmp_path / "logs"
        self.logs.mkdir()
        binary = fake_opencode.install(tmp_path / "bin")
        self.env = dict(os.environ)
        # A lifeline is the test's to give: none inherited from whatever runs the tests.
        self.env.pop(moxi_proc.LIFELINE_ENV, None)
        self.env.update({"PATH": f"{binary.parent}{os.pathsep}{self.env.get('PATH', '')}",
                         "FAKE_OPENCODE_DIR": str(self.records)})
        self.procs: list[subprocess.Popen] = []
        self.started = 0

    def argv(self, *flags) -> list[str]:
        return [str(HOST), "--cwd", str(self.work), *flags]

    def spawn(self, *flags, lifeline=None, **kwargs) -> subprocess.Popen:
        self.started += 1
        path = self.logs / f"host-{self.started}.log"
        out = path.open("wb")
        if lifeline is not None:
            proc = moxi_proc.spawn(self.argv(*flags), lifeline=lifeline, env=self.env,
                                   stdout=out, stderr=out)
        else:
            proc = subprocess.Popen(self.argv(*flags), env=self.env, stdout=out,
                                    stderr=out, **kwargs)
        out.close()
        proc.out = path
        self.procs.append(proc)
        return proc

    def serves(self) -> list:
        return [e for e in fake_opencode.events(self.records) if e["event"] == "serve"]

    def close(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
                try:
                    proc.wait(timeout=WAIT)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        for found in fake_opencode.events(self.records):
            if found["event"] in ("serve", "window") and not _gone(found["pid"]):
                os.kill(found["pid"], signal.SIGKILL)


@pytest.fixture
def rig(turns_env, tmp_path):
    made = Rig(tmp_path)
    yield made
    made.close()


def _until(read, timeout: float = WAIT):
    deadline = time.monotonic() + timeout
    while True:
        value = read()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(0.05)


def _gone(pid: int) -> bool:
    """Whether `pid` has ended (an ended child not yet reaped counts)."""
    found = moxi_proc.identity(pid)
    return found is None or not moxi_proc.alive(found)


def _exit(proc, timeout: float = WAIT) -> int:
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        pytest.fail(f"the host did not end: {proc.out.read_text()}")


@LINUX
@pytest.mark.parametrize("flags,answer", [((), "reject"), (("--auto-approve",), "once")])
def test_a_host_with_no_window_answers_an_ask_and_ends_with_its_lifeline(rig, flags,
                                                                         answer):
    words = rig.work.parent / "instructions.md"
    words.write_text("Answer in one line.")
    host = rig.spawn("--no-window", "--model", "p/m", "--agent", "build",
                     "--instructions-file", str(words), *flags, lifeline="fd")
    session = turns_client.wait_ready(harness_pid=host.pid, timeout_s=WAIT)
    try:
        assert session.pid == session.endpoint_pid == host.pid
        assert session.harness == "opencode" and session.session_id.startswith("ses_")
        [serve] = rig.serves()
        assert serve["config"]["model"] == "p/m"
        assert serve["config"]["default_agent"] == "build"
        assert Path(serve["config"]["instructions"][0]).read_text() == (
            "Answer in one line.")
        asked = fake_opencode.control(serve["url"], "ask", session=session.session_id)
        answers = _until(lambda: fake_opencode.control(serve["url"], "answers")["answers"])
        assert answers == [[asked["id"], answer]]
    finally:
        session.close()
    host.lifeline.close()
    assert _exit(host) == 0
    log = host.out.read_text()
    assert f"answered the ask {asked['id']} of session {session.session_id}" in log
    assert "the OpenCode host was stopped (its lifeline closed)" in log
    assert _until(lambda: _gone(serve["pid"]), PROC_WAIT_S)
    assert turns_client.find(pid=host.pid) is None


@LINUX
def test_a_host_forks_a_session_and_a_later_host_resumes_it(rig):
    first = rig.spawn("--no-window", lifeline="stdin")
    session = turns_client.wait_ready(harness_pid=first.pid, timeout_s=WAIT)
    source = session.session_id
    assert session.deliver("hello", only_if_idle=True).wait_ended(WAIT).outcome == "answer"
    session.close()
    first.lifeline.close()
    assert _exit(first) == 0

    forked = rig.spawn("--no-window", "--fork", source, lifeline="stdin")
    copy = turns_client.wait_ready(harness_pid=forked.pid, timeout_s=WAIT)
    url = rig.serves()[-1]["url"]
    sessions = fake_opencode.control(url, "sessions")["sessions"]
    assert copy.session_id != source
    assert sessions[copy.session_id]["forked_from"] == source
    assert len(sessions[copy.session_id]["messages"]) == 2
    copy.close()
    forked.lifeline.close()
    assert _exit(forked) == 0
    assert f"forked OpenCode session {source} into {copy.session_id}" in (
        forked.out.read_text())

    resumed = rig.spawn("--no-window", "--resume", source, lifeline="stdin")
    again = turns_client.wait_ready(harness_pid=resumed.pid, timeout_s=WAIT)
    assert again.session_id == source
    again.close()
    resumed.lifeline.close()
    assert _exit(resumed) == 0


@LINUX
def test_a_launch_that_fails_exits_1_with_the_reason_on_stderr(rig):
    host = rig.spawn("--no-window", "--resume", "ses_missing", stdin=subprocess.DEVNULL)
    assert _exit(host) == 1
    err = host.out.read_text()
    assert "moxi-turns-opencode-host: the OpenCode launch failed: " in err
    assert "loading session ses_missing: the server has no such session" in err
    [serve] = rig.serves()
    assert _until(lambda: _gone(serve["pid"]), PROC_WAIT_S)


@LINUX
def test_the_window_shares_the_hosts_terminal_and_its_close_ends_the_host(rig):
    import fcntl
    import termios

    master, slave = os.openpty()
    threading.Thread(target=_drain, args=(master,), daemon=True).start()
    host = subprocess.Popen(rig.argv(), env=rig.env, stdin=slave, stdout=slave,
                            stderr=slave, start_new_session=True,
                            preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    host.out = rig.logs / "unused"
    rig.procs.append(host)
    os.close(slave)
    try:
        window = _until(lambda: [e for e in fake_opencode.events(rig.records)
                                 if e["event"] == "window"])
        assert window
        window = window[0]
        # The window stays in the host's group and session, with the terminal as the
        # host has it, and the foreground is not moved.
        assert (window["ppid"], window["pgid"], window["sid"]) == (
            host.pid, host.pid, host.pid)
        assert window["foreground"] is True and window["stdin_tty"] is True
        session = turns_client.find(harness_pid=host.pid)
        assert session is not None and window["session"] == session.session_id
        # A window leaves the asks to the person in it.
        asked = fake_opencode.control(window["url"], "ask", session=session.session_id)
        session.close()
        (rig.records / "quit-window").touch()
        assert _exit(host) == 0
        log = _host_log()
        assert asked["id"] not in log
        assert "the session ended: the OpenCode window closed with status 0" in log
        [serve] = rig.serves()
        assert _until(lambda: _gone(serve["pid"]), PROC_WAIT_S)
        assert turns_client.find(pid=host.pid) is None
    finally:
        os.close(master)


def _host_log() -> str:
    """The windowed host's log, in turns' state folder."""
    from moxi.paths import Layout

    from moxi_turns.doctor import MODULE

    path = Layout(MODULE).state_dir() / opencode_host.LOG_FILE
    return path.read_text() if path.exists() else ""
