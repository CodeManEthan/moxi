"""Sending a check to a lane (`sending.send`), with no ssh: the lane's `ssh` words are a
stand-in that drops ssh's options and host and relays the session to a real `moxi
rounds serve` with a state and cache folder of its own, apart from this process's, so
the far side has its own check lock as another machine would. The stand-in notes the
words it was given and how many bytes it passed to the far side."""

from __future__ import annotations

import _thread
import hashlib
import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import modules, proc
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_rounds import check_line, checking, frames, paths, sending, serving
from moxi_rounds.errors import RoundsError

from lane_record import MachinesRecord, lane_of, machines_api

POSIX = pytest.mark.skipif(sys.platform == "win32",
                           reason="POSIX signals: Windows ends the run's job at once")
PY = sys.executable

#: `serve`, with `checking.GRACE_S` set first when the first argument is not `none`.
SERVE = textwrap.dedent("""
    import sys
    from moxi_rounds import checking, cli
    if sys.argv[1] != "none":
        checking.GRACE_S = float(sys.argv[1])
    sys.exit(cli.main(["serve"]))
    """)

#: The stand-in for ssh: its own arguments are the far home, the record file and the
#: grace; the rest are the session's words. It relays stdin to a `serve` whose rounds
#: folders are all under the far home, then notes the words and the bytes passed.
RELAY = textwrap.dedent("""
    import json, os, subprocess, sys
    far_home, record, grace = sys.argv[1:4]
    if sys.platform == "win32":
        import msvcrt
        msvcrt.setmode(0, os.O_BINARY)
    env = {key: value for key, value in os.environ.items() if key not in LOCATORS}
    env[HOME] = far_home
    child = subprocess.Popen([sys.executable, "-c", SERVE, grace], stdin=subprocess.PIPE,
                             env=env)
    count = 0
    while True:
        chunk = os.read(0, 65536)
        if not chunk:
            break
        count += len(chunk)
        try:
            child.stdin.write(chunk)
            child.stdin.flush()
        except OSError:
            pass
    try:
        child.stdin.close()
    except OSError:
        pass
    code = child.wait()
    with open(record, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"words": sys.argv[4:], "bytes": count}) + "\\n")
    sys.exit(code)
    """).replace("LOCATORS", repr(tuple(paths.LOCATOR_ENVS))).replace(
    "HOME]", f"{paths.HOME_ENV!r}]").replace("SERVE,", f"{SERVE!r},")

#: A check's command: prints, as its last line, what it finds in its tree.
FACTS = textwrap.dedent("""
    import json, os, subprocess, sys
    def git(*args):
        return subprocess.run(["git", *args], capture_output=True, text=True,
                              encoding="utf-8").stdout.strip()
    brought = os.path.join("conf", "secret.env")
    print("the check ran")
    print(json.dumps({
        "root": sys.argv[1], "head": git("rev-parse", "HEAD"),
        "main": git("rev-parse", "main"), "base": git("merge-base", "HEAD", "main"),
        "brought": open(brought).read() if os.path.exists(brought) else None,
        "mode": os.stat(brought).st_mode & 0o777 if os.path.exists(brought) else None,
        "untracked": os.path.exists("loose.txt")}))
    """)


class Lane:
    """A lane through the stand-in, its far side's folders under `home`: the machine
    `name` of the test's machines record, whose `ssh` words are the stand-in's (or what
    a test puts in `ssh`), recorded when `table` is read."""

    def __init__(self, tmp_path: Path, grace_s: float | None = None, name: str = "far",
                 host: str = "far-test"):
        self.home = tmp_path / "far"
        self.record = tmp_path / "relay.jsonl"
        env = {key: value for key, value in os.environ.items()
               if key not in paths.LOCATOR_ENVS}
        env[paths.HOME_ENV] = str(self.home)
        self.env = env
        self.lock = checking.lock_file(env)
        self.trees = serving.trees_dir(env)
        self.name, self.host = name, host
        self.ssh = [PY, "-c", RELAY, str(self.home), str(self.record),
                    "none" if grace_s is None else str(grace_s)]

    @property
    def table(self) -> dict:
        """The lane as rounds' settings give it, its machine recorded now."""
        return lane_of(MachinesRecord().add(self.name, host=self.host, ssh=self.ssh))

    def relayed(self) -> list[dict]:
        if not self.record.exists():
            return []
        return [json.loads(line) for line in self.record.read_text().splitlines()]

    def tree_dirs(self) -> list[Path]:
        return [one for one in self.trees.iterdir() if one.is_dir()] \
            if self.trees.is_dir() else []


@pytest.fixture
def lane(fenced, tmp_path):
    return Lane(tmp_path)


@pytest.fixture
def work(git_repo):
    """The test's repo with a branch `work` one commit past `main`, a file not tracked
    in its worktree, and a brought private file."""
    git_repo.switch("work", new_from="main")
    git_repo.commit("src.txt", "the build's work")
    (git_repo.root / "loose.txt").write_text("not committed\n", encoding="utf-8")
    (git_repo.root / "conf").mkdir()
    (git_repo.root / "conf" / "secret.env").write_text("TOKEN=1\n", encoding="utf-8")
    return git_repo


BROUGHT = [{"path": "conf/secret.env", "from": "~/elsewhere/secret.env",
            "sha256": "recorded at commission"}]


def request(repo, argv, **over) -> dict:
    return {**sending.request_of(
        name="proj-a/lane", stage="B1", step="check", repo="proj-a", branch="work",
        tip=repo.rev("work"), into="main", into_head=repo.rev("main"), argv=argv,
        timeout_s=60, memory_mib=None, preflight=[], wait=True, shared_lock=None),
        **over}


def run(lane, repo, argv, tmp_path, name: str = "check-1.log", say=None, **over):
    return sending.send("far", lane.table, request(repo, argv, **over),
                        worktree=repo.root, output=tmp_path / name, brought=BROUGHT,
                        say=say)


# -- the session's words -----------------------------------------------------------------

def test_the_session_is_machines_words_with_the_two_server_alive_settings(fenced):
    machine = MachinesRecord().add(
        "far", host="far", os="windows", shell="powershell", moxi="C:\\Moxi\\moxi.exe",
        connect_timeout_s=2.5, ssh=["C:\\Windows\\System32\\OpenSSH\\ssh.exe"])
    words = sending.session_argv(lane_of(machine))
    assert words[0] == "C:\\Windows\\System32\\OpenSSH\\ssh.exe"
    assert words[1] == "-T"
    options = [words[i + 1] for i, one in enumerate(words) if one == "-o"]
    assert options == ["BatchMode=yes", "ConnectTimeout=3", "ControlMaster=no",
                       "ControlPath=none", "ServerAliveInterval=15", "ServerAliveCountMax=4"]
    assert words[-2:] == ["far", "C:\\Moxi\\moxi.exe rounds serve"]
    assert words == machines_api().ssh_argv(machine, "C:\\Moxi\\moxi.exe rounds serve",
                                            options=sending.SESSION_OPTIONS)
    assert sending.probe_argv(lane_of(machine))[-1] == (
        "C:\\Moxi\\moxi.exe rounds serve --probe")


def test_a_brought_file_the_worktree_no_longer_holds_is_not_sent(work):
    (work.root / "conf" / "secret.env").unlink()
    assert sending.brought_files(work.root, BROUGHT) == []
    (work.root / "conf" / "secret.env").write_bytes(b"X\n")
    [(meta, data)] = sending.brought_files(work.root, BROUGHT)
    assert meta == {"path": "conf/secret.env", "sha256": hashlib.sha256(b"X\n").hexdigest()}
    assert data == b"X\n"


# -- what the run is ---------------------------------------------------------------------

def plain_request(**over) -> dict:
    return sending.request_of(
        name="proj-a/lane", stage="B1", step="check", repo="proj-a", branch="work",
        tip="a" * 40, into="main", into_head=None, argv=["run"], timeout_s=60,
        memory_mib=None, preflight=[], wait=True, shared_lock=None, **over)


def test_the_request_carries_the_runs_pick_and_its_workers(fenced):
    sent = plain_request(pick=("a", "b"), pick_dir="packages/{name}", workers=2)
    assert (sent["pick"], sent["pick_folder"], sent["workers"]) == (
        ["a", "b"], "packages/{name}", 2)
    read = serving.read_request(sent)
    assert (read.pick, read.pick_dir, read.workers) == (
        ("a", "b"), "packages/{name}", 2)
    assert read.fields() == {"pick": ["a", "b"], "pick_folder": "packages/{name}"}

    # A run with no pick sends none, and no folder either.
    sent = plain_request(pick_dir="packages/{name}")
    assert (sent["pick"], sent["pick_folder"], sent["workers"]) == (None, None, None)
    read = serving.read_request(sent)
    assert (read.pick, read.pick_dir, read.workers, read.fields()) == (
        None, None, None, {})

    # A near side of older Moxi names none of the three: read as a run with no pick.
    older = {key: value for key, value in plain_request().items()
             if key not in ("pick", "pick_folder", "workers")}
    read = serving.read_request(older)
    assert (read.pick, read.pick_dir, read.workers, read.fields()) == (
        None, None, None, {})


@pytest.mark.parametrize(("key", "value", "words"), [
    ("pick", "a", "its pick is 'a', not a list of names"),
    ("pick", ["a", ""], "its pick is ['a', ''], not a list of names"),
    ("pick", [1], "its pick is [1], not a list of names"),
    ("pick_folder", "", "its pick_folder is '', not text"),
    ("pick_folder", 3, "its pick_folder is 3, not text"),
    ("workers", 0, "its workers is 0, not a whole number of at least 1"),
    ("workers", True, "its workers is True, not a whole number of at least 1"),
    ("workers", 1.5, "its workers is 1.5, not a whole number of at least 1"),
])
def test_a_pick_or_workers_that_does_not_read_is_refused_naming_it(fenced, key, value,
                                                                     words):
    with pytest.raises(serving.Unreadable) as raised:
        serving.read_request({**plain_request(pick=["a"], workers=2), key: value})
    assert raised.value.words == words


# -- a run -------------------------------------------------------------------------------

def test_a_run_sends_the_commit_and_brought_file_and_writes_its_output(
        lane, work, tmp_path):
    done = run(lane, work, [PY, "-c", FACTS, "{root}"], tmp_path)

    assert (done.exit_code, done.host, done.check_lock) == (0, serving.host_name(), 1)
    text = done.output.read_text()
    assert "the check ran" in text
    found = json.loads(text.strip().splitlines()[-1])
    assert Path(found["root"]).parent == lane.trees
    assert found["head"] == work.rev("work") and found["main"] == work.rev("main")
    assert found["base"] == work.rev("main")
    assert found["brought"] == "TOKEN=1\n" and not found["untracked"]
    if sys.platform != "win32":
        assert found["mode"] == 0o600
    [relayed] = lane.relayed()
    assert "ControlMaster=no" in relayed["words"] and "ControlPath=none" in relayed["words"]
    assert relayed["words"][-2:] == ["far-test", "moxi rounds serve"]
    assert lane.tree_dirs() == [] and check_line.holder(lane.lock) is None
    bare = serving.repo_dir(serving.host_name(), "proj-a", lane.env)
    assert not list(bare.rglob("secret.env"))


def test_a_second_send_carries_only_the_new_commits(lane, work, tmp_path):
    run(lane, work, [PY, "-c", FACTS, "{root}"], tmp_path)
    work.commit("more.txt", "more work")
    done = run(lane, work, [PY, "-c", FACTS, "{root}"], tmp_path, name="check-2.log")

    assert done.exit_code == 0
    first, second = lane.relayed()
    assert second["bytes"] < first["bytes"]
    found = json.loads(done.output.read_text().strip().splitlines()[-1])
    assert found["head"] == work.rev("work")


def test_a_failed_command_and_one_past_its_limit_give_their_results(lane, work, tmp_path):
    failed = run(lane, work, [PY, "-c", "raise SystemExit(3)"], tmp_path)
    assert failed.exit_code == 3

    late = run(lane, work, [PY, "-c", "import time; time.sleep(60)"], tmp_path,
               name="check-2.log", timeout_s=1)
    assert late.exit_code is None and late.duration_s < 40


def test_output_before_a_quiet_stretch_reaches_the_file_while_the_run_is_quiet(
        lane, work, tmp_path):
    output = tmp_path / "check-1.log"
    release = tmp_path / "release"
    command = textwrap.dedent(f"""
        import os, time
        print("before the quiet stretch", flush=True)
        end = time.monotonic() + 60
        while not os.path.exists({str(release)!r}) and time.monotonic() < end:
            time.sleep(0.05)
        print("after it", flush=True)
        """)
    seen: list[str] = []

    def watch() -> None:
        def written() -> bool:
            text = output.read_text() if output.exists() else ""
            return "before the quiet stretch" in text and "after it" not in text
        try:
            wait_for(written, timeout=sending.LOG_EVERY_S + 8)
            seen.append("written while quiet")
        except AssertionError:
            pass
        release.write_text("go", encoding="utf-8")

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    done = run(lane, work, [PY, "-c", command], tmp_path)
    watcher.join(timeout=PROC_WAIT_S)

    assert seen == ["written while quiet"]
    assert done.exit_code == 0 and "after it" in output.read_text()


# -- the far lock's answer ---------------------------------------------------------------

def test_no_wait_with_the_far_lock_held_is_busy_and_sends_no_bundle(
        lane, work, tmp_path, holder):
    lane.lock.parent.mkdir(parents=True, exist_ok=True)
    holder(lane.lock)

    with pytest.raises(sending.Busy) as caught:
        run(lane, work, [PY, "-c", "pass"], tmp_path, wait=False)

    assert "lane far (far-test) is busy" in caught.value.reason
    [relayed] = lane.relayed()
    asked = len(frames.REQUEST) + 1 + len(json.dumps(request(work, [PY, "-c", "pass"],
                                                             wait=False)))
    assert relayed["bytes"] < asked + 16
    assert lane.tree_dirs() == []


def test_a_waiting_run_relays_the_far_lines_and_runs_once_placed(
        lane, work, tmp_path, holder):
    lane.lock.parent.mkdir(parents=True, exist_ok=True)
    held = holder(lane.lock)
    lines: list[str] = []

    def say(line: str) -> None:
        lines.append(line)
        if held.stdin and not held.stdin.closed:
            held.stdin.close()

    done = run(lane, work, [PY, "-c", "print('ran')"], tmp_path, say=say)

    assert done.exit_code == 0 and "ran" in done.output.read_text()
    assert lines and all(line.startswith("lane far: ") for line in lines)


def test_a_held_shared_lock_makes_a_no_wait_run_busy(lane, work, tmp_path, holder):
    shared = tmp_path / "scheduled.lock"
    holder(shared)

    with pytest.raises(sending.Busy) as caught:
        run(lane, work, [PY, "-c", "pass"], tmp_path, wait=False,
            shared_lock=str(shared))

    assert "shared lock" in caught.value.reason
    assert check_line.holder(lane.lock) is None


# -- a lane that can't be reached --------------------------------------------------------

def test_an_unreachable_poll_waits_for_the_exit_reached_after_input_closes(lane):
    class Popen:
        def __init__(self):
            self.waited = []

        def wait(self, timeout):
            self.waited.append(timeout)
            return sending.SSH_FAILED if timeout >= sending._EXIT_WAIT_S else None

    class Session:
        def __init__(self):
            self.popen = Popen()
            self.input_shut = False
            self.stderr_waits = []

        def close_stdin(self):
            self.input_shut = True

        def stderr_words(self, wait_s=0.0):
            self.stderr_waits.append(wait_s)
            return "no route to host"

    session = Session()

    found = sending._unreachable(session, "far", lane.table, "no answer", wait_s=0)

    assert session.input_shut and session.popen.waited == [sending._EXIT_WAIT_S]
    assert session.stderr_waits == [sending._EXIT_WAIT_S]
    assert "ssh could not reach far-test" in found.reason


#: The two places that tell how a session ended with ssh's own words.
TELLERS = [
    pytest.param(lambda session, lane: sending._unreachable(
        session, "far", lane.table, "no answer", wait_s=0).reason, id="unreachable"),
    pytest.param(lambda session, lane: sending._Exchange(
        session, "far", lane.table, {}, None, print).ended_words(), id="ended")]


@pytest.mark.parametrize("tell", TELLERS)
def test_a_held_stderr_reader_is_waited_for(lane, monkeypatch, tell):
    gate = threading.Event()
    read_err = sending._Session._read_err

    def read_once_let(session):
        gate.wait()
        read_err(session)

    class Reader:
        """The stderr thread, let to read only once something joins it."""

        def __init__(self, thread):
            self.thread = thread
            self.asked = []

        def join(self, timeout=None):
            self.asked.append(timeout)
            gate.set()
            self.thread.join(PROC_WAIT_S)

    monkeypatch.setattr(sending._Session, "_read_err", read_once_let)
    session = sending._Session([PY, "-c", "import sys; "
                                "sys.stderr.write('no route to host\\n'); sys.exit(255)"])
    reader = session.threads[1] = Reader(session.threads[1])
    try:
        assert session.popen.wait(timeout=PROC_WAIT_S) == sending.SSH_FAILED
        told = tell(session, lane)
        asked = list(reader.asked)
    finally:
        gate.set()
        session.end(PROC_WAIT_S)

    assert "no route to host" in told
    assert asked == [sending._EXIT_WAIT_S]


@pytest.mark.parametrize("tell", TELLERS)
def test_the_stderr_of_a_session_still_running_is_not_waited_for(lane, tell):
    class Popen:
        def wait(self, timeout):
            raise subprocess.TimeoutExpired("ssh", timeout)

    class Session:
        def __init__(self):
            self.popen = Popen()
            self.stderr_waits = []

        def close_stdin(self):
            pass

        def stderr_words(self, wait_s=0.0):
            self.stderr_waits.append(wait_s)
            return "still connecting"

    session = Session()

    assert "still connecting" in tell(session, lane)
    assert session.stderr_waits == [0.0]


@pytest.mark.parametrize("code, err, words", [
    (255, "ssh: connect to host far-test port 22: Connection refused",
     "ssh could not reach far-test"),
    (127, "bash: line 1: moxi: command not found", "moxi rounds serve is missing"),
    (1, "ModuleNotFoundError: No module named 'moxi_rounds'", "failed to start")])
def test_an_unreachable_lane_says_what_failed(lane, work, tmp_path, code, err, words):
    lane.ssh = [PY, "-c", f"import sys; sys.stderr.write({err!r} + '\\n'); "
                f"sys.exit({code})"]

    with pytest.raises(sending.Unreachable) as caught:
        run(lane, work, [PY, "-c", "pass"], tmp_path)

    assert caught.value.reason.startswith("lane far: ")
    assert words in caught.value.reason and err in caught.value.reason
    if code == 255:
        found = machines_api().unreached(lane.table["machine"], stderr=err)
        assert caught.value.reason == f"lane far: {found.reason}"
        assert caught.value.fix == found.fix
    elif code == 127:
        assert caught.value.fix == ("install Moxi on far-test, or moxi machines set far "
                                    "--moxi <the command that runs it there>")
    else:
        assert caught.value.fix == serving.fix_line("far-test")


def test_no_ssh_client_here_is_unreachable(lane, work, tmp_path):
    lane.ssh = [str(tmp_path / "no-such-ssh")]

    with pytest.raises(sending.Unreachable) as caught:
        run(lane, work, [PY, "-c", "pass"], tmp_path)

    assert caught.value.reason.startswith("lane far: no ssh client here: ")
    assert caught.value.fix.endswith("or moxi machines set far --ssh <the client's path>")


def test_a_far_side_of_another_version_is_unreachable_with_the_fix(lane, work, tmp_path):
    with pytest.raises(sending.Unreachable) as caught:
        run(lane, work, [PY, "-c", "pass"], tmp_path, version=frames.VERSION + 1)

    assert f"speaks version {frames.VERSION}" in caught.value.reason
    assert caught.value.fix == serving.fix_line(serving.host_name())


# -- not ready and lost ------------------------------------------------------------------

def test_a_failed_preflight_is_not_ready_and_frees_the_far_place(lane, work, tmp_path):
    with pytest.raises(sending.NotReady) as caught:
        run(lane, work, [PY, "-c", "pass"], tmp_path,
            preflight=[f"{Path(PY).as_posix()} -c \"print('no node'); raise SystemExit(2)\""])

    assert "exited 2" in caught.value.reason and "no node" in caught.value.reason
    assert check_line.holder(lane.lock) is None and lane.tree_dirs() == []


def test_a_run_that_starts_keeps_its_preflight_pass_and_one_not_ready_forgets_it(
        lane, work, tmp_path):
    from moxi_rounds import preflight_passes

    fine = f"{Path(PY).as_posix()} -c pass"
    run(lane, work, [PY, "-c", "raise SystemExit(4)"], tmp_path, preflight=[fine])
    assert preflight_passes.stands("far", "far-test", "proj-a", [fine]) is not None

    with pytest.raises(sending.NotReady):
        run(lane, work, [PY, "-c", "pass"], tmp_path,
            preflight=[f"{Path(PY).as_posix()} -c \"raise SystemExit(2)\""])
    assert not preflight_passes.path("far", "far-test", "proj-a").exists()

    run(lane, work, [PY, "-c", "pass"], tmp_path)
    assert not preflight_passes.path("far", "far-test", "proj-a").exists()


#: A far side that takes a place, then ends with no result.
GONE = textwrap.dedent("""
    import json, sys
    out = sys.stdout.buffer
    line = sys.stdin.buffer.readline()
    sys.stdin.buffer.read(int(line.split()[1]))
    body = json.dumps({"check_lock": 1}).encode()
    out.write(b"placed %d\\n" % len(body) + body)
    out.flush()
    """)


def test_a_session_that_ends_with_no_result_after_its_place_is_lost(lane, work, tmp_path):
    lane.ssh = [PY, "-c", GONE]

    with pytest.raises(sending.Lost) as caught:
        run(lane, work, [PY, "-c", "pass"], tmp_path)

    assert "was lost mid-run" in caught.value.reason


# -- how a session's ssh is stopped ------------------------------------------------------

#: A stand-in for ssh that ends on SIGTERM, as ssh does, and not when its stdin closes.
ENDS_ON_TERM = ("import sys, time; sys.stderr.write('ready\\n'); sys.stderr.flush(); "
                "time.sleep(60)")
#: A stand-in for ssh that ignores SIGTERM and its stdin's end.
IGNORES_TERM = ("import signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
                "sys.stderr.write('ready\\n'); sys.stderr.flush(); time.sleep(60)")
#: The grace the tests give ssh to end after SIGTERM, in seconds.
TEST_GRACE_S = 0.5


def stopping_session(monkeypatch, script: str):
    """A session of `script` once it is ready, with the grace set to `TEST_GRACE_S`, and
    the list its `terminate` and `kill` calls are noted in, each with its
    `time.monotonic` time."""
    monkeypatch.setattr(sending, "_end_grace_s", lambda: TEST_GRACE_S)
    session = sending._Session([PY, "-c", script])
    calls: list = []
    for name in ("terminate", "kill"):
        real = getattr(session.popen, name)

        def noted(real=real, name=name):
            calls.append((name, time.monotonic()))
            real()

        setattr(session.popen, name, noted)
    wait_for(lambda: "ready" in session.err, timeout=PROC_WAIT_S, what="the child's start")
    return session, calls


def interrupt_in_the_wait(session) -> None:
    """Interrupt the main thread once it waits for `session`'s ssh to end by itself."""
    entered = threading.Event()
    wait = session.popen.wait

    def noted_wait(timeout=None):
        if timeout is not None and timeout > TEST_GRACE_S:
            entered.set()
        return wait(timeout=timeout)

    session.popen.wait = noted_wait

    def interrupt() -> None:
        if entered.wait(PROC_WAIT_S):
            _thread.interrupt_main()

    threading.Thread(target=interrupt, daemon=True).start()


@pytest.mark.parametrize("interfaces, grace_s", [
    (frozenset({1, 2}), 7.0), (frozenset({1}), sending.END_GRACE_S)])
def test_the_grace_is_machines_own_where_its_interface_names_it(monkeypatch, interfaces,
                                                                 grace_s):
    found = SimpleNamespace(ok=True, interfaces=interfaces,
                            api=SimpleNamespace(SSH_END_GRACE_S=7))
    asked = []

    def load(name, *, interface=None):
        asked.append((name, interface))
        return found

    monkeypatch.setattr(modules, "load", load)

    assert sending._end_grace_s() == grace_s
    assert asked == [("machines", 1)]


def test_an_ssh_that_ends_on_sigterm_is_never_killed(monkeypatch):
    session, calls = stopping_session(monkeypatch, ENDS_ON_TERM)

    code = session.end(0)

    assert [name for name, _at in calls] == ["terminate"]
    if sys.platform != "win32":
        assert code == -signal.SIGTERM


@POSIX
def test_an_ssh_that_ignores_sigterm_is_killed_only_after_the_grace(monkeypatch):
    session, calls = stopping_session(monkeypatch, IGNORES_TERM)

    code = session.end(0)

    assert [name for name, _at in calls] == ["terminate", "kill"]
    assert calls[1][1] - calls[0][1] >= TEST_GRACE_S
    assert code == -signal.SIGKILL


def test_an_interrupt_in_the_wait_asks_ssh_to_end_and_raises(monkeypatch):
    session, calls = stopping_session(monkeypatch, ENDS_ON_TERM)
    interrupt_in_the_wait(session)

    with pytest.raises(KeyboardInterrupt):
        session.end(PROC_WAIT_S)

    assert [name for name, _at in calls] == ["terminate"]
    assert session.popen.poll() is not None


@POSIX
def test_an_interrupt_in_the_wait_kills_an_ssh_that_ignores_sigterm_after_the_grace(
        monkeypatch):
    session, calls = stopping_session(monkeypatch, IGNORES_TERM)
    interrupt_in_the_wait(session)

    with pytest.raises(KeyboardInterrupt):
        session.end(PROC_WAIT_S)

    assert [name for name, _at in calls] == ["terminate", "kill"]
    assert calls[1][1] - calls[0][1] >= TEST_GRACE_S
    assert session.popen.poll() == -signal.SIGKILL


# -- an interrupt ------------------------------------------------------------------------

@POSIX
def test_an_interrupt_of_the_near_side_ends_the_far_run_and_frees_its_place(
        fenced, work, tmp_path):
    lane = Lane(tmp_path, grace_s=8)
    caught_file = tmp_path / "caught"
    command = textwrap.dedent(f"""
        import signal, sys, time
        def stop(signum, frame):
            open({str(caught_file)!r}, "w").write("SIGINT")
            sys.exit(3)
        signal.signal(signal.SIGINT, stop)
        print("started", flush=True)
        open({str(tmp_path / "ready")!r}, "w").write("ready")
        time.sleep(60)
        """)

    def interrupt() -> None:
        wait_for((tmp_path / "ready").exists, timeout=PROC_WAIT_S)
        _thread.interrupt_main()

    threading.Thread(target=interrupt, daemon=True).start()
    with pytest.raises(KeyboardInterrupt):
        run(lane, work, [PY, "-c", command], tmp_path)

    wait_for(lambda: lane.relayed(), timeout=PROC_WAIT_S)
    assert caught_file.read_text() == "SIGINT"
    assert check_line.holder(lane.lock) is None and lane.tree_dirs() == []
    assert "started" in (tmp_path / "check-1.log").read_text()


@POSIX
def test_an_interrupt_during_the_preflight_frees_the_far_place_and_removes_the_tree(
        lane, work, tmp_path):
    ready = tmp_path / "ready"
    line = tmp_path / "preflight.py"
    line.write_text(textwrap.dedent(f"""
        import os, time
        open({str(ready)!r}, "w").write(str(os.getpid()))
        time.sleep(60)
        """), encoding="utf-8")
    seen: dict = {}

    def interrupt() -> None:
        wait_for(lambda: ready.exists() and ready.read_text(), timeout=PROC_WAIT_S)
        seen["held"] = check_line.holder(lane.lock) is not None
        seen["trees"] = len(lane.tree_dirs())
        _thread.interrupt_main()

    threading.Thread(target=interrupt, daemon=True).start()
    with pytest.raises(KeyboardInterrupt):
        run(lane, work, [PY, "-c", "print('never runs')"], tmp_path,
            preflight=[f"{Path(PY).as_posix()} {line.as_posix()}"])

    wait_for(lambda: lane.relayed(), timeout=PROC_WAIT_S)
    assert seen == {"held": True, "trees": 1}
    assert check_line.holder(lane.lock) is None and lane.tree_dirs() == []
    started = proc.identity(int(ready.read_text()))
    assert started is None or not proc.alive(started)
    assert "never runs" not in (tmp_path / "check-1.log").read_text()


def test_the_bundle_of_a_build_with_nothing_missing_is_empty(work):
    held = [work.rev("work"), work.rev("main")]
    assert sending.bundle_of(work.root, "work", "main", held) == b""
    assert sending.bundle_of(work.root, "work", "main", []).startswith(b"# v")
    with pytest.raises(RoundsError):
        sending.bundle_of(work.root, "no-such-branch", None, [])


#: A stand-in git that makes no bundle and says so in German; `rev-list` prints NAMED.
MAKES_NO_BUNDLE = """
import sys
if "bundle" in sys.argv:
    print("fatal: Erstellung eines leeren Bundles verweigert.", file=sys.stderr)
    sys.exit(128)
print(NAMED, end="")
"""


def test_an_empty_bundle_is_known_by_its_commits_and_not_by_git_s_words(only_git, tmp_path):
    only_git("NAMED = ''\n" + MAKES_NO_BUNDLE)
    assert sending.bundle_of(tmp_path, "work", "main", []) == b""
    only_git(f"NAMED = {'1' * 40!r}\n" + MAKES_NO_BUNDLE)
    with pytest.raises(RoundsError, match="fatal: Erstellung eines leeren"):
        sending.bundle_of(tmp_path, "work", "main", [])


def test_a_bundle_git_gives_no_answer_for_is_not_empty(work, monkeypatch):
    held = [work.rev("work"), work.rev("main")]
    monkeypatch.setattr(sending, "BUNDLE_TIMEOUT_S", 0)
    with pytest.raises(RoundsError, match="could not be made: git gave no answer"):
        sending.bundle_of(work.root, "work", "main", held)
