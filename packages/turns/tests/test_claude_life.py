"""The Claude endpoint's life and what it leaves in turns' runtime directory.

On Windows, where its parent never changes and no signal comes, the endpoint ends when
the Claude Code process `--claude-pid` names ends (its parent, when no process has that
pid) and when nobody reads its leg any more, and clears up after itself. On every system a killed endpoint's files, another harness's
included, go at the next look, while a live and a starting endpoint's stay; on Windows a
lone life lock file goes once it is a minute old. A session-end report settles a held
report and ends nothing."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from moxi import proc
from moxi_dev.testing import PROC_WAIT_S
from claude_runner import post, python
from moxi_turns import claude_endpoint as ce
from moxi_turns import claude_leg as leg
from moxi_turns import client, protocol

windows_only = pytest.mark.skipif(sys.platform != "win32",
                                  reason="Windows: the process watch and blank lines")

ENDPOINT = ("from moxi_turns.claude_endpoint import main\n"
            "raise SystemExit(main())\n")
#: A stand-in for Claude Code: a process that lives until it is killed.
STAND_IN = "import time\ntime.sleep(120)\n"
#: Another harness's endpoint, opened, printing its directory and waiting on stdin.
OTHER = ("import sys\nsys.path.insert(0, sys.argv[1])\n"
         "from fake_harness import FakeHarness\n"
         "from moxi_turns import listeners\n"
         "from moxi_turns.endpoint import Endpoint\n"
         "ep = Endpoint(FakeHarness(), registry=listeners.Registry()).open()\n"
         "print(ep.dir, flush=True)\nsys.stdin.read()\nep.stop('its stdin closed')\n")
#: A parent that starts the helper with `--claude-pid` 999999999, a pid no process has,
#: prints the helper's pid and waits.
PARENT = ("import subprocess\n"
          f"p = subprocess.Popen({python(ENDPOINT)!r} + ['--claude-pid', '999999999'],"
          " stdin=subprocess.DEVNULL)\n"
          "print(p.pid, flush=True)\np.wait()\n")
#: An endpoint that has made its directory and never opens.
STARTING = OTHER.replace(".open()", ".prepare()")


class Helper:
    """A started Claude endpoint whose lines are read as they come."""

    def __init__(self, *args: str, threaded: bool = True) -> None:
        self.process = subprocess.Popen([sys.executable, "-c", ENDPOINT, *args],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
        self.lines: queue.Queue | None = None
        if threaded:
            self.lines = queue.Queue()
            threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.process.stdout:
            if line.strip():
                self.lines.put(json.loads(line))
        self.lines.put(None)

    def _next(self) -> dict | None:
        """The next line that isn't blank: from the reading thread, or, for a helper
        read on the test's own thread (so that it can close the pipe), read here."""
        if self.lines is not None:
            return self.lines.get(timeout=PROC_WAIT_S)
        for line in self.process.stdout:
            if line.strip():
                return json.loads(line)
        return None

    def first(self) -> dict:
        line = self._next()
        assert line is not None, self.process.stderr.read().decode()
        assert line["op"] == leg.LINE_HELLO, line
        return line

    def open(self) -> Path:
        """Give it its session id, and wait for its `hello.json`: its directory."""
        sock = self.first()["mod_sock"]
        status, _ = post(sock, leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                                  "session_id": "s-life"})
        assert status == 200
        endpoint_dir = Path(sock).parent
        until(lambda: (endpoint_dir / protocol.HELLO).exists())
        return endpoint_dir

    def end(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(PROC_WAIT_S)
        self.process.stderr.close()


@pytest.fixture
def helpers():
    made: list = []

    def start(*args: str) -> Helper:
        made.append(Helper(*args))
        return made[-1]

    yield start
    for one in made:
        one.end()


@pytest.fixture
def child():
    """`child(source, *args)`: a Python child with a pipe on stdin, killed at the end."""
    made: list = []

    def start(source: str, *args: str) -> subprocess.Popen:
        made.append(subprocess.Popen([*python(source), *args],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True))
        return made[-1]

    yield start
    for one in made:
        if one.poll() is None:
            one.kill()
        one.wait(PROC_WAIT_S)
        for pipe in (one.stdin, one.stdout):
            pipe.close()


def until(test, timeout_s: float = PROC_WAIT_S) -> None:
    deadline = time.monotonic() + timeout_s
    while not test():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def runtime() -> Path:
    return Path(client.runtime_dir())


def files_under(root: Path) -> list[str]:
    """Every file under `root`, directories left out, as paths relative to it."""
    return sorted(str(Path(d, name).relative_to(root))
                  for d, _, names in os.walk(root) for name in names)


def look() -> None:
    for found in client.sessions():
        found.close()


def kill(process: subprocess.Popen) -> None:
    """Kill `process` and wait until it is gone, and what it started too: a venv's python.exe
    on Windows starts the real Python as a child of its own, which ends a moment later and
    holds the life lock until then."""
    started = psutil.Process(process.pid).children(recursive=True)
    process.kill()
    process.wait(PROC_WAIT_S)
    _, alive = psutil.wait_procs(started, PROC_WAIT_S)
    assert alive == []


# -- what ends it on Windows --------------------------------------------------------------

@windows_only
def test_the_helper_ends_and_clears_up_when_its_claude_process_ends(turns_env, helpers,
                                                                    child):
    claude = child(STAND_IN)
    helper = helpers("--claude-pid", str(claude.pid))
    helper.open()
    claude.kill()
    assert helper.process.wait(PROC_WAIT_S) == 0
    assert files_under(runtime()) == []


@windows_only
def test_the_helper_ends_and_clears_up_when_nobody_reads_its_leg(turns_env, helpers,
                                                                 child):
    claude = child(STAND_IN)
    helper = Helper("--claude-pid", str(claude.pid), threaded=False)
    try:
        helper.open()
        helper.process.stdout.close()      # its reader goes away
        assert helper.process.wait(PROC_WAIT_S) == 0
    finally:
        helper.end()
    assert files_under(runtime()) == []


@windows_only
def test_a_claude_pid_that_names_no_process_leaves_the_parent_standing_in(turns_env,
                                                                         child):
    # The parent starts the helper with a pid no process has, then is killed; the
    # helper and the parent's pid line share stdout, in either order.
    parent = child(PARENT)
    lines = []
    while len(lines) < 2:
        line = parent.stdout.readline()
        assert line, "the parent's stdout closed"
        if line.strip():
            lines.append(json.loads(line))
    first = next(x for x in lines if isinstance(x, dict))
    helper = proc.identity(next(x for x in lines if isinstance(x, int)))
    assert first["op"] == leg.LINE_HELLO and helper is not None
    time.sleep(0.5)
    assert proc.alive(helper)
    parent.kill()
    parent.wait(PROC_WAIT_S)
    until(lambda: not proc.alive(helper))
    until(lambda: files_under(runtime()) == [])


# -- what a kill and a look leave ---------------------------------------------------------

def test_a_killed_helper_leaves_nothing_after_one_look(turns_env, helpers, child):
    live = helpers()
    live_dir = live.open()
    starting = child(STARTING, str(Path(__file__).parent))
    starting_dir = Path(starting.stdout.readline().strip())
    killed = helpers()
    killed_dir = killed.open()
    keep = set(files_under(runtime()))
    kill(killed.process)
    look()
    left = files_under(runtime())
    assert not killed_dir.exists()
    assert [f for f in left if killed_dir.name in f] == []
    assert live_dir.is_dir() and starting_dir.is_dir()
    assert set(left) == {f for f in keep if killed_dir.name not in f}


def test_a_helper_killed_before_it_opened_leaves_nothing_after_one_look(turns_env,
                                                                       helpers):
    killed = helpers()
    killed_dir = Path(killed.first()["mod_sock"]).parent
    kill(killed.process)
    look()
    assert not killed_dir.exists()
    assert files_under(runtime()) == []


def test_another_harnesses_killed_endpoint_leaves_nothing_after_one_look(turns_env,
                                                                         child):
    other = child(OTHER, str(Path(__file__).parent))
    other_dir = Path(other.stdout.readline().strip())
    assert protocol.read_hello(other_dir) is not None
    kill(other)
    look()
    assert not other_dir.exists()
    assert files_under(runtime()) == []


def test_a_clean_end_leaves_nothing(turns_env, child):
    other = child(OTHER, str(Path(__file__).parent))
    other_dir = Path(other.stdout.readline().strip())
    other.stdin.close()                    # its endpoint ends at the process's end
    assert other.wait(PROC_WAIT_S) == 0
    assert not other_dir.exists()
    assert files_under(runtime()) == []


@windows_only
def test_a_helper_sweeps_a_dead_ones_files_once_it_starts(turns_env, helpers):
    killed = helpers()
    killed_dir = killed.open()
    kill(killed.process)
    assert killed_dir.exists()
    helpers().first()
    until(lambda: not killed_dir.exists())
    until(lambda: [f for f in files_under(runtime()) if killed_dir.name in f] == [])


# -- a life lock file with no directory ---------------------------------------------------

@windows_only
def test_a_lone_life_lock_goes_once_it_is_free_and_a_minute_old(turns_env):
    root = protocol.v2_root(runtime())
    root.mkdir(parents=True, exist_ok=True)
    old, young = root / "claude-0ld.lock", root / "claude-y0ung.lock"
    for lock in (old, young):
        lock.write_text("")
    aged = time.time() - protocol.LONE_LOCK_AGE_S - 5
    os.utime(old, (aged, aged))
    look()
    assert not old.exists() and young.exists()


@windows_only
def test_a_held_lone_life_lock_stays(turns_env, child):
    root = protocol.v2_root(runtime())
    root.mkdir(parents=True, exist_ok=True)
    lock = root / "claude-he1d.lock"
    holder = child("import sys\nfrom moxi import files\n"
                   "with files.lock(sys.argv[1], timeout_s=5):\n"
                   "    print('held', flush=True)\n    sys.stdin.read()\n", str(lock))
    assert holder.stdout.readline().strip() == "held"
    aged = time.time() - protocol.LONE_LOCK_AGE_S - 5
    os.utime(lock, (aged, aged))
    look()
    assert lock.exists()


# -- the short path's socket --------------------------------------------------------------

@windows_only
def test_a_dead_ones_moved_socket_goes_and_a_plain_file_there_stays(turns_env,
                                                                   monkeypatch, tmp_path):
    from moxi_dev.testing import short_root

    from moxi_turns import unix_link

    local = Path(short_root()) / "L"
    monkeypatch.setenv("WIN_PD_OVERRIDE_LOCAL_APPDATA", str(local))
    # Past a socket path's 107 bytes, inside Windows' 260 for a file path.
    monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(tmp_path / ("r" * 60)))
    for name in ("claude-dead1", "claude-dead2"):
        endpoint_dir = protocol.v2_root(runtime()) / name
        assert protocol.remove_moved_sockets(endpoint_dir) is None
        assert not (local / protocol.SHORT_DIR).exists()        # a look makes nothing
    first, second = (protocol.v2_root(runtime()) / n for n in ("claude-dead1",
                                                                "claude-dead2"))
    for endpoint_dir in (first, second):
        endpoint_dir.mkdir(parents=True)
        protocol.life_lock(endpoint_dir).write_text("")
    sock = protocol.endpoint_socket(first, protocol.MOD_SOCK)
    assert Path(sock).parent == local / protocol.SHORT_DIR
    unix_link.listen(sock).close()
    plain = protocol.endpoint_socket(second, protocol.MOD_SOCK)
    Path(plain).write_text("not a socket")
    assert protocol.sweep_unopened(first) == protocol.SWEPT_REMOVED
    assert protocol.sweep_unopened(second) == protocol.SWEPT_REMOVED
    assert not os.path.lexists(sock) and Path(plain).read_text() == "not a socket"
    assert files_under(runtime()) == []


# -- the session's end --------------------------------------------------------------------

class _Endpoint:
    def __init__(self) -> None:
        self.asked: list = []

    def refresh_code(self) -> None:
        pass

    def settle_report(self, reason: str, *, timeout_s: float) -> bool:
        self.asked.append((reason, timeout_s))
        return True


def test_a_session_end_settles_the_report_and_ends_nothing(tmp_path):
    with open(os.devnull, "wb") as out_fh:
        harness = ce.ClaudeHarness(out_fh)
        harness.endpoint = _Endpoint()
        assert harness.handle(leg.PATH_SESSION_END, {"reason": "prompt_input_exit"}) == {
            "settled": True}
    assert harness.endpoint.asked == [("Claude Code's session ended (prompt_input_exit)",
                                       ce.SESSION_END_WAIT_S)]
    assert not harness._closing.is_set()


def test_a_guards_only_endpoint_answers_a_session_end_at_once(tmp_path):
    with open(os.devnull, "wb") as out_fh:
        only = ce.GuardsOnly(out_fh, env={}, seen_path=tmp_path / "seen.json")
        try:
            assert only.handle(leg.PATH_SESSION_END, {"reason": "other"}) == {
                "settled": True}
        finally:
            only.close()


def test_an_endpoint_with_no_report_owed_answers_a_session_end_settled(make_endpoint):
    ep, _ = make_endpoint()
    assert ep.settle_report("the session ended", timeout_s=1.0) is True
    assert not ep.is_gone



# -- /previous's ask ----------------------------------------------------------------------

@pytest.mark.parametrize("installed", [
    {"launcher", "memory", "sessions"}, {"sessions"}, {"launcher", "memory"}, set()])
def test_the_previous_ask_names_the_moxi_command_only_with_sessions(monkeypatch, installed):
    from moxi import modules, paths

    monkeypatch.setattr(modules, "present", lambda name: name in installed)
    monkeypatch.setattr(paths, "script", lambda name: Path("/opt/env/bin") / name)
    with open(os.devnull, "wb") as out_fh:
        harness = ce.ClaudeHarness(out_fh)
        harness.endpoint = _Endpoint()
        answer = harness.handle(leg.PATH_PREVIOUS, {})
    assert answer == {"launcher": "launcher" in installed, "memory": "memory" in installed,
                      "sessions": "sessions" in installed,
                      "moxi_command": (str(Path("/opt/env/bin") / "moxi")
                                       if "sessions" in installed else None)}
    assert leg.PATH_PREVIOUS == "/ask/previous" and leg.PATH_PREVIOUS in leg.PATHS


def test_the_previous_ask_names_no_command_where_no_moxi_script_is_installed(monkeypatch):
    from moxi import modules, paths

    def missing(name):
        raise FileNotFoundError(name)

    monkeypatch.setattr(modules, "present", lambda name: True)
    monkeypatch.setattr(paths, "script", missing)
    assert ce.previous_programs() == {"launcher": True, "memory": True, "sessions": True,
                                      "moxi_command": None}
