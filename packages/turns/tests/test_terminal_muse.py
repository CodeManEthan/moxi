"""The terminal host with Muse: the two calls and the record they rest on, the send's
answers, the turns, which session and its files, `/clear` and `/resume`, how many
sessions, the person's own hooks, the say-so line, the cut, the send's environment, the
refusals, and nothing left behind.

Muse's window is played by `FAKE_MUSE`, a stand-in `muse` first on PATH that writes its
session file (with its own pid) and its record into the test's data folder, and takes
the person's side from the test through a control folder of its own. The send is played
by `FAKE_SEND`, which the window's program file (`muse.window_program`) is set to: it logs
what it got and gives the answer the test chose. The host runs in the test's process
(`host.launch`). Nothing here depends on the system: the systems Muse was tried on are
set to this one, and a test that opens a window skips Windows, where the host refuses
Muse.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import console_script

from moxi import proc
from moxi_turns import client as turns_client
from moxi_turns.acp import muse as acp_muse
from moxi_turns.hooks.wire import envelope
from moxi_turns.results import PutIn, Shown
from moxi_turns.terminal import host, muse

#: How long a test waits for the fake or the host to reach a state, in seconds.
WAIT_S = 30.0

posix = pytest.mark.skipif(sys.platform == "win32",
                           reason="the host refuses Muse on Windows")

#: The stand-in `muse`: `--version`, or the window, which writes its session file and
#: record and then does what the test writes into its control folder.
FAKE_MUSE = r'''
import json, os, sys, time, uuid
state = os.environ["FAKE_MUSE_DIR"]


def log(name, row):
    with open(os.path.join(state, name), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")


log("argv.jsonl", {"argv": sys.argv[1:], "pid": os.getpid()})
if sys.argv[1:] == ["--version"]:
    print(os.environ.get("FAKE_MUSE_VERSION", "muse 1.5.4"))
    sys.exit(int(os.environ.get("FAKE_MUSE_VERSION_EXIT", "0")))
case = {}
if os.path.exists(os.path.join(state, "case.json")):
    with open(os.path.join(state, "case.json"), encoding="utf-8") as fh:
        case = json.load(fh)
data = os.path.join(os.environ["XDG_DATA_HOME"], "muse")
registry = os.path.join(data, "runtime", "muse", "sessions")
sessions = os.environ.get("MUSE_SESSIONS_DIR") or os.path.join(data, "sessions")
mine = os.path.join(state, "w%d" % os.getpid())
control = os.path.join(mine, "control")
acks = os.path.join(mine, "acks")
os.makedirs(control)
os.makedirs(acks)
records = {}


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = os.path.join(os.path.dirname(path), "." + os.path.basename(path) + ".part")
    with open(part, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(part, path)


def register(sid):
    put(os.path.join(registry, sid + ".json"), json.dumps({
        "schema_version": 1, "session_id": sid, "session_name": None,
        "endpoint_hint": "ms-%s.sock" % sid[:8], "workspace_label": "work",
        "target_eligibility": "message_capable",
        "process_generation_hint": "pid=%d" % os.getpid()}) + "\n")


def unregister(sid):
    try:
        os.unlink(os.path.join(registry, sid + ".json"))
    except FileNotFoundError:
        pass


def record_of(sid):
    if sid not in records:
        records[sid] = os.path.join(sessions, time.strftime("%Y/%m/%d"), sid,
                                    "session.jsonl")
    return records[sid]


def write_lines(sid, lines):
    path = record_of(sid)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        for line in lines:
            fh.write(line + "\n")


def new_session(*, record=True):
    sid = str(uuid.uuid4())
    if record:
        write_lines(sid, [json.dumps({"payload_type": "session.meta",
                                      "payload": {"session_id": sid}})])
    register(sid)
    return sid


current = new_session(record=case.get("record", True))
log("windows.jsonl", {"pid": os.getpid(), "argv": sys.argv[1:], "session": current,
                      "env": sorted(os.environ)})
done = set()
deadline = time.monotonic() + 600
while time.monotonic() < deadline:
    for name in sorted(os.listdir(control)):
        if not name.endswith(".json") or name in done:
            continue
        done.add(name)
        with open(os.path.join(control, name), encoding="utf-8") as fh:
            ask = json.load(fh)
        answer = {}
        if ask["do"] == "lines":
            write_lines(ask.get("session") or current, ask["lines"])
        elif ask["do"] == "clear":
            unregister(current)
            current = new_session()
            answer["session"] = current
        elif ask["do"] == "resume":
            unregister(current)
            current = ask["session"]
            register(current)
        elif ask["do"] == "unregister":
            unregister(current)
        elif ask["do"] == "register_also":
            answer["session"] = new_session()
        elif ask["do"] == "exit":
            sys.exit(ask.get("code", 0))
        put(os.path.join(acks, name), json.dumps(answer))
    time.sleep(0.02)
'''

#: The stand-in for Muse's program file in a send: it logs what it got and gives the
#: answer in `answer.json`, else Muse's `accepted` with a message id of its own.
FAKE_SEND = r'''
import json, os, sys, uuid
state = os.environ["FAKE_MUSE_DIR"]
raw = sys.stdin.buffer.read()
args = sys.argv[1:]
target = args[args.index("--target") + 1] if "--target" in args else None
try:
    text, utf8 = raw.decode("utf-8"), True
except UnicodeDecodeError:
    text, utf8 = raw.decode("utf-8", "replace"), False
mid = "msg-" + uuid.uuid4().hex
answer = {"stdout": json.dumps({
    "status": "accepted", "target_session_id": target, "message_id": mid,
    "target_verification": "verified_linux_registered_process", "receipts": []}),
    "stderr": "", "code": 0}
if os.path.exists(os.path.join(state, "answer.json")):
    with open(os.path.join(state, "answer.json"), encoding="utf-8") as fh:
        answer = json.load(fh)
        mid = None
with open(os.path.join(state, "sends.jsonl"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"program": sys.argv[0], "argv": args, "target": target,
                         "text": text, "bytes": len(raw), "utf8": utf8,
                         "env": sorted(os.environ), "message_id": mid}) + "\n")
sys.stdout.write(answer["stdout"] + "\n")
sys.stderr.write(answer["stderr"])
sys.exit(answer["code"])
'''


def until(check, *, timeout_s: float = WAIT_S, what: str = "the state"):
    """Poll `check` until it gives a true value, which is returned."""
    deadline = time.monotonic() + timeout_s
    while True:
        found = check()
        if found:
            return found
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out waiting for {what}")
        time.sleep(0.02)


def rows_of(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return [json.loads(line) for line in text.splitlines() if line.strip()]


class Fake:
    """The fake Muse of one test: its folders, its logs and its answers."""

    def __init__(self, root: Path):
        self.root = root
        self.bin_dir = root / "bin"
        self.state = root / "state"
        self.cwd = root / "work"
        self.data = root / "data"
        self.config = root / "config"
        self.sender = root / "fake_send.py"
        #: The pids `muse.window_program` was asked for.
        self.programs_for: list[int] = []

    def argv_log(self) -> list[list[str]]:
        """Every start of `muse`, `--version` among them."""
        return [row["argv"] for row in rows_of(self.state / "argv.jsonl")]

    def windows(self) -> list[dict]:
        return rows_of(self.state / "windows.jsonl")

    def sends(self) -> list[dict]:
        return rows_of(self.state / "sends.jsonl")

    def case(self, **given) -> None:
        (self.state / "case.json").write_text(json.dumps(given), encoding="utf-8")

    def answer(self, stdout: str, stderr: str = "", code: int = 0) -> None:
        """The answer every send gives from now on."""
        (self.state / "answer.json").write_text(json.dumps(
            {"stdout": stdout, "stderr": stderr, "code": code}), encoding="utf-8")


class Window:
    """One fake Muse window, by its pid: the person's side of it."""

    def __init__(self, fake: Fake, row: dict):
        self.fake = fake
        self.pid = row["pid"]
        self.argv = row["argv"]
        self.env = row["env"]
        #: The session it opened with.
        self.session = row["session"]
        self._asked = 0

    def ask(self, do: str, **given) -> dict:
        """Have the window do `do` and wait until it has; its answer."""
        self._asked += 1
        name = f"{self._asked:04d}.json"
        mine = self.fake.state / f"w{self.pid}"
        part = mine / "control" / f".{name}.part"
        part.write_text(json.dumps({"do": do, **given}), encoding="utf-8")
        os.replace(part, mine / "control" / name)
        ack = mine / "acks" / name
        until(ack.exists, what=f"the window to {do}")
        return json.loads(ack.read_text(encoding="utf-8"))

    def lines(self, *lines: str, session: str | None = None) -> None:
        self.ask("lines", lines=list(lines), session=session)


@pytest.fixture
def fake(tmp_path, monkeypatch, turns_env):
    """The fake `muse` first on PATH, its state, Muse's data and config folders in the
    test's folder, the send's stand-in as the window's program, and this system among
    those Muse was tried on."""
    made = Fake(tmp_path)
    for made_dir in (made.bin_dir, made.state, made.cwd, made.data, made.config):
        made_dir.mkdir()
    console_script(made.bin_dir, "muse", FAKE_MUSE)
    made.sender.write_text(FAKE_SEND, encoding="utf-8")
    monkeypatch.setenv("PATH", f"{made.bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_MUSE_DIR", str(made.state))
    monkeypatch.setenv("XDG_DATA_HOME", str(made.data))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(made.config))
    monkeypatch.delenv("MUSE_SESSIONS_DIR", raising=False)
    monkeypatch.delenv(acp_muse.OWN_PATH_ENV, raising=False)
    monkeypatch.setattr(muse, "SEEN_ON", (sys.platform,))

    def program(pid: int) -> list[str]:
        made.programs_for.append(pid)
        return [sys.executable, str(made.sender)]

    monkeypatch.setattr(muse, "window_program", program)
    return made


@pytest.fixture
def start(fake):
    """`start(*words, instructions=None)`: a running launch of the fake Muse, ended with
    the test."""
    launches = []

    def make(*words: str, instructions: str | None = None) -> host.Launch:
        running = host.launch("muse", ["muse", *words], cwd=str(fake.cwd),
                              instructions=instructions)
        launches.append(running)
        return running

    yield make
    for running in launches:
        running.end("the test ended")


def window(fake: Fake, running: host.Launch) -> Window:
    """The launch's window once it has written its session file."""
    pid = running.window.pid
    row = until(lambda: next((r for r in fake.windows() if r["pid"] == pid), None),
                what="the window's session file")
    return Window(fake, row)


def put(running: host.Launch, text: str | None = None, ref: str | None = None,
        sender: str | None = None) -> PutIn:
    return running.host.put_in(text, ref, sender)


def ready(running: host.Launch) -> None:
    until(lambda: put(running).state == "can", what="a text could go in")


def wait_shown(running: host.Launch, ref: str, state: str = "shown") -> Shown:
    return until(lambda: (lambda s: s if s.state == state else None)(
        running.host.shown(ref)), what=f"{ref} to read {state}")


def accepted(running: host.Launch, ref: str) -> str:
    """Wait for Muse's `accepted` of the ref's send; the message id."""
    return until(lambda: (lambda s: s is not None and s.message_id)(
        running.host.way.sent(ref)), what=f"Muse's answer for {ref}")


def answered(running: host.Launch, ref: str) -> None:
    until(lambda: (lambda s: s is not None and s.answered)(running.host.way.sent(ref)),
          what=f"the send of {ref} answered")


def read_through(running: host.Launch, sid: str) -> None:
    """Wait until the host has read the whole of the session's record."""
    way = running.host.way
    path = muse.record_path(os.environ, sid)

    def done():
        with way._lock:
            record = way._records.get(sid)
            return record is not None and record.offset == path.stat().st_size
    until(done, what=f"the record of {sid} read")


def run_line(run_id: str, kind: str, **event) -> str:
    return json.dumps({"payload_type": "runtime.session", "payload": {
        "kind": "run", "run_id": run_id, "event": {"kind": kind, **event}}})


def drained_line(run_id: str, mid: str, body: str) -> str:
    return run_line(run_id, "inbox_item_drained", delivery_snapshot={
        "source": {"message_id": mid, "sender": "moxi"}, "body": body})


def admission_line(mid: str, body: str) -> str:
    return json.dumps({"payload_type": "peer_message.admission.settled", "payload": {
        "message_id": mid, "body": body, "outcome": "admitted"}})


def turn_of(run_id: str, mid: str, body: str) -> list[str]:
    """One whole turn that reads the message."""
    return [run_line(run_id, "started"), drained_line(run_id, mid, body),
            run_line(run_id, "terminal", terminal="completed")]


GONE_OUT = '{"status":"target_gone","error_code":"target_not_found","receipts":[]}'
GONE_ERR = "session-message target is unavailable"


# -- the two calls ---------------------------------------------------------------------------

@posix
def test_a_text_is_taken_and_shown_once_the_record_drains_it(start, fake):
    running = start()
    win = window(fake, running)
    ready(running)
    assert put(running, "hello from comms", "r1", "comms") == PutIn("taken")
    mid = accepted(running, "r1")
    [send] = fake.sends()
    assert send["argv"] == ["session-message", "send", "--target", win.session, "--json"]
    assert send["text"] == "hello from comms" and send["message_id"] == mid
    assert running.host.shown("r1") == Shown("not-yet")
    win.lines(*turn_of("run-1", mid, "hello from comms"))
    assert wait_shown(running, "r1") == Shown("shown")
    ready(running)


@posix
@pytest.mark.parametrize("how", ["other-id", "other-body", "admission"])
def test_only_its_own_message_with_its_own_body_drained_is_shown(start, fake, how):
    running = start()
    win = window(fake, running)
    ready(running)
    assert put(running, "the very words", "r1") == PutIn("taken")
    mid = accepted(running, "r1")
    line = {"other-id": drained_line("run-1", "msg-another", "the very words"),
            "other-body": drained_line("run-1", mid, "the very words, altered"),
            "admission": admission_line(mid, "the very words")}[how]
    win.lines(run_line("run-1", "started"), line,
              run_line("run-1", "terminal", terminal="completed"))
    read_through(running, win.session)
    assert running.host.way.sent("r1").shown is False
    assert running.host.shown("r1") == Shown("not-yet")
    win.lines(*turn_of("run-2", mid, "the very words"))
    assert wait_shown(running, "r1") == Shown("shown")


@posix
@pytest.mark.parametrize("stdout, stderr, words", [
    (GONE_OUT, GONE_ERR, f"{GONE_ERR} (target_gone, target_not_found)"),
    ('{"status":"rejected","error_code":"session_messages_disabled","receipts":[]}',
     "session messages are disabled",
     "session messages are disabled (rejected, session_messages_disabled). "
     f"{muse.SWITCHED_OFF}"),
    ("", "no such session", "no such session"),
])
def test_a_send_muse_refuses_is_refused_in_its_own_words(start, fake, stdout, stderr,
                                                         words):
    running = start()
    ready(running)
    fake.answer(stdout, stderr, code=1)
    answer = put(running, "not wanted", "r1")
    assert answer in (PutIn("taken"), PutIn("refused", "tool-refused", words))
    assert wait_shown(running, "r1", "refused") == Shown("refused", "tool-refused", words)
    assert put(running, "not wanted", "r1").code == "ref-ended"
    assert len(fake.sends()) == 1
    ready(running)


@posix
@pytest.mark.parametrize("stdout", ["", "not json at all",
                                    '{"status":"accepted","receipts":[]}'])
def test_a_send_that_answers_nothing_readable_is_not_yet(start, fake, stdout):
    running = start()
    ready(running)
    fake.answer(stdout)
    assert put(running, "into the dark", "r1") == PutIn("taken")
    answered(running, "r1")
    assert running.host.shown("r1") == Shown("not-yet")
    assert running.host.way.sent("r1").refused is False


# -- the turns -----------------------------------------------------------------------------

@posix
def test_a_turn_runs_from_started_to_terminal(start, fake):
    running = start()
    win = window(fake, running)
    ready(running)
    win.lines(run_line("run-1", "started"))
    answer = put(running)
    assert (answer.state, answer.code, answer.sessions) == ("refused", "turn-runs", "one")
    refused = put(running, "while it runs", "r1")
    assert (refused.state, refused.code) == ("refused", "turn-runs")
    win.lines(run_line("run-1", "terminal", terminal="completed"))
    until(lambda: put(running) == PutIn("can", sessions="one"), what="the turn's end told")
    assert fake.sends() == []


@posix
def test_an_earlier_text_accepted_and_not_drained_holds_the_next(start, fake):
    running = start()
    win = window(fake, running)
    ready(running)
    assert put(running, "first", "r1") == PutIn("taken")
    mid = accepted(running, "r1")
    answer = put(running)
    assert (answer.state, answer.code) == ("refused", "turn-runs")
    assert "earlier text" in answer.reason
    assert put(running, "second", "r2").code == "turn-runs"
    win.lines(*turn_of("run-1", mid, "first"))
    ready(running)
    assert [send["text"] for send in fake.sends()] == ["first"]


@posix
def test_a_watcher_hears_the_turns_the_record_tells(start, fake):
    running = start()
    win = window(fake, running)
    ready(running)
    found = until(lambda: turns_client.find(harness_pid=os.getpid()), what="the endpoint")
    heard: list = []
    watch = found.watch()
    threading.Thread(target=lambda: heard.extend(watch), daemon=True).start()
    try:
        win.lines(run_line("run-1", "started"))
        until(lambda: any(type(e).__name__ == "TurnStarted" for e in heard),
              what="the turn's start")
        win.lines(run_line("run-1", "terminal", terminal="completed"))
        until(lambda: any(type(e).__name__ == "TurnEnded" for e in heard),
              what="the turn's end")
    finally:
        watch.close()
        found.close()
    [ended] = [e for e in heard if type(e).__name__ == "TurnEnded"]
    assert ended.session_id == win.session and ended.outcome == "answer"


# -- which session -----------------------------------------------------------------------------

@posix
def test_two_windows_in_one_work_dir_each_get_their_own_texts(start, fake):
    first = start()
    one = window(fake, first)
    second = start()
    two = window(fake, second)
    assert one.pid != two.pid and one.session != two.session
    ready(first)
    ready(second)
    assert put(first) == PutIn("can", sessions="one")
    assert put(second) == PutIn("can", sessions="one")
    assert put(first, "to the first", "r1") == PutIn("taken")
    assert put(second, "to the second", "r1") == PutIn("taken")
    accepted(first, "r1")
    accepted(second, "r1")
    assert {send["text"]: send["target"] for send in fake.sends()} == {
        "to the first": one.session, "to the second": two.session}


def _junk(text: str) -> None:
    (muse.registry_dir(os.environ) / "junk.json").write_text(text, encoding="utf-8")


@posix
@pytest.mark.parametrize("how, code", [
    ("missing", "no-session"),
    ("unreadable", "which-session"),
    ("no-pid", "which-session"),
    ("no-id", "which-session"),
    ("two", "which-session"),
    ("no-record", "no-session"),
    ("bad-line", "no-answer"),
])
def test_session_files_the_host_cannot_be_sure_of_send_nothing(start, fake, how, code):
    if how == "no-record":
        fake.case(record=False)
    running = start()
    win = window(fake, running)
    if how != "no-record":
        ready(running)
    else:
        until(lambda: put(running).code == "no-session", what="the way in reading")
    if how == "missing":
        win.ask("unregister")
    elif how == "unreadable":
        win.ask("unregister")
        _junk("{not json")
    elif how == "no-id":
        _junk(json.dumps({"process_generation_hint": f"pid={win.pid}"}))
    elif how == "no-pid":
        win.ask("unregister")
        _junk(json.dumps({"session_id": "s-junk", "process_generation_hint":
                                     "generation=4"}))
    elif how == "two":
        win.ask("register_also")
    elif how == "bad-line":
        win.lines("{not a line of json")
    answer = put(running, "nowhere to go", "r1")
    assert (answer.state, answer.code) == ("refused", code)
    assert answer.sessions is None
    asked = put(running)
    assert (asked.state, asked.code, asked.sessions) == ("refused", code, "unknown")
    assert running.host.shown("r1") == Shown("refused", code, answer.reason)
    time.sleep(2 * muse.POLL_S)
    assert fake.sends() == []
    assert fake.programs_for == []


@posix
@pytest.mark.parametrize("text", [
    "{not json",
    json.dumps({"session_id": "s-junk", "process_generation_hint": "generation=4"}),
    json.dumps({"process_generation_hint": "pid=1"}),
], ids=["unreadable", "no-pid", "another-process-no-id"])
def test_another_window_s_file_that_does_not_read_stops_nothing(start, fake, text):
    running = start()
    win = window(fake, running)
    ready(running)
    _junk(text)
    assert put(running) == PutIn("can", sessions="one")
    assert put(running, "past the junk", "r1") == PutIn("taken")
    accepted(running, "r1")
    assert [send["target"] for send in fake.sends()] == [win.session]


@posix
def test_after_clear_and_resume_the_text_goes_to_the_session_shown(start, fake):
    running = start()
    win = window(fake, running)
    first = win.session
    ready(running)
    cleared = win.ask("clear")["session"]
    assert sorted(p.stem for p in muse.registry_dir(os.environ).glob("*.json")) == [cleared]
    until(lambda: put(running).state == "can" and running.host.way.current == cleared,
          what="the cleared session followed")
    assert put(running, "to the new one", "r1") == PutIn("taken")
    mid = accepted(running, "r1")
    win.lines(*turn_of("run-1", mid, "to the new one"))
    wait_shown(running, "r1")
    until(lambda: _endpoint_session_id() == cleared, what="the endpoint's new session id")
    win.ask("resume", session=first)
    until(lambda: put(running).state == "can" and running.host.way.current == first,
          what="the resumed session followed")
    assert put(running, "back to the first", "r2") == PutIn("taken")
    mid = accepted(running, "r2")
    win.lines(*turn_of("run-2", mid, "back to the first"))
    wait_shown(running, "r2")
    assert [(s["text"], s["target"]) for s in fake.sends()] == [
        ("to the new one", cleared), ("back to the first", first)]
    until(lambda: _endpoint_session_id() == first, what="the endpoint's session id")


def _endpoint_session_id() -> str | None:
    found = turns_client.find(harness_pid=os.getpid())
    if found is None:
        return None
    with found:
        return found.session_id


# -- how many sessions -------------------------------------------------------------------------

@posix
def test_sessions_is_one_only_for_one_file_and_a_record_that_reads(start, fake):
    running = start()
    win = window(fake, running)
    ready(running)
    assert put(running) == PutIn("can", sessions="one")
    win.lines(run_line("run-1", "started"))
    asked = put(running)
    assert (asked.state, asked.code, asked.sessions) == ("refused", "turn-runs", "one")
    win.lines(run_line("run-1", "terminal", terminal="completed"))
    until(lambda: put(running) == PutIn("can", sessions="one"), what="the turn's end told")
    assert put(running, "with a text", "r1") == PutIn("taken")
    win.ask("register_also")
    assert put(running).sessions == "unknown"
    seen = set()
    for _ in range(5):
        seen.add(put(running).sessions)
    assert "several" not in seen


# -- the person's own hooks, and the say-so line --------------------------------------------

@posix
def test_the_person_s_hooks_are_kept_and_the_start_hook_prints_the_start_text(
        start, fake):
    theirs_pre = {"hooks": [{"type": "command", "command": "their-pre-tool"}]}
    theirs_start = {"hooks": [{"type": "command", "command": "their-start"}]}
    own = fake.root / "own-hooks.json"
    own.write_text(json.dumps({"hooks": {"PreToolUse": [theirs_pre],
                                         "SessionStart": [theirs_start]}}),
                   encoding="utf-8")
    settings = acp_muse.settings_path(os.environ)
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"managed_hooks_path": str(own),
                                    "managed_hooks_env_vars": ["THEIRS"]}),
                        encoding="utf-8")
    running = start("--model", "m", instructions="Moxi's instructions")
    win = window(fake, running)
    hook_file = Path(running.endpoint.dir) / acp_muse.HOOKS_FILE
    assert win.argv[:2] == ["-c", f"managed_hooks_path={json.dumps(str(hook_file))}"]
    assert win.argv[2] == "-c" and win.argv[3].startswith("managed_hooks_env_vars=")
    assert json.loads(win.argv[3].partition("=")[2])[0] == "THEIRS"
    assert win.argv[4:] == ["--model", "m"]
    table = json.loads(hook_file.read_text(encoding="utf-8"))["hooks"]
    assert table["PreToolUse"] == [theirs_pre]
    assert table["SessionStart"][0] == theirs_start
    [ours] = table["SessionStart"][1:]
    [hook] = ours["hooks"]
    done = subprocess.run(["/bin/sh", "-c", hook["command"]], capture_output=True,
                          text=True, timeout=WAIT_S, check=False)
    assert done.returncode == 0
    line = done.stdout.rstrip("\n")
    context = json.loads(line)["hookSpecificOutput"]["additionalContext"]
    assert line == envelope("SessionStart", context)
    assert context.startswith("Moxi's instructions")
    assert json.loads(own.read_text(encoding="utf-8"))["hooks"]["PreToolUse"] == [theirs_pre]


@posix
def test_the_say_so_line_is_printed_first_and_goes_nowhere_else(start, fake, capsys,
                                                                monkeypatch):
    said_at_spawn = []
    real_spawn = host.Launch._spawn

    def spawn(self, argv):
        said_at_spawn.append(capsys.readouterr().err)
        return real_spawn(self, argv)

    monkeypatch.setattr(host.Launch, "_spawn", spawn)
    running = start(instructions="Moxi's instructions")
    win = window(fake, running)
    [said] = said_at_spawn
    assert said.splitlines().count(muse.SAY_FIRST) == 1
    assert muse.say_first() == muse.SAY_FIRST
    ready(running)
    assert put(running, "an agent's text", "r1") == PutIn("taken")
    accepted(running, "r1")
    hooks_dir = Path(running.endpoint.dir)
    places = [" ".join(win.argv),
              (hooks_dir / acp_muse.HOOKS_FILE).read_text(encoding="utf-8"),
              (hooks_dir / muse.START_FILE).read_text(encoding="utf-8"),
              *(send["text"] for send in fake.sends())]
    part = "only once you have told it to"
    for place in places:
        assert part not in place and json.dumps(muse.SAY_FIRST)[1:-1] not in place
    assert muse.SAY_FIRST not in capsys.readouterr().err


# -- the cut, and the send's environment ---------------------------------------------------

@posix
@pytest.mark.parametrize("text", [
    "a" * 10_000,
    "é" * 6_000,
    "a" + "😀" * 3_000,
    "ab" + "€" * 4_000,
])
def test_a_text_over_muse_s_limit_is_cut_with_the_cut_line_last(start, fake, text):
    running = start()
    win = window(fake, running)
    ready(running)
    assert put(running, text, "r1") == PutIn("taken")
    mid = accepted(running, "r1")
    [send] = fake.sends()
    assert send["utf8"] and send["bytes"] <= muse.MESSAGE_LIMIT
    assert send["bytes"] == len(send["text"].encode("utf-8"))
    assert send["text"].endswith(muse.CUT_LINE)
    head = send["text"][:-len(muse.CUT_LINE)].rstrip("\n")
    assert text.startswith(head) and len(head) < len(text)
    win.lines(*turn_of("run-1", mid, send["text"]))
    assert wait_shown(running, "r1") == Shown("shown")


@posix
def test_a_text_at_muse_s_limit_goes_whole(start, fake):
    running = start()
    ready(running)
    text = "x" * (muse.MESSAGE_LIMIT - 2) + "é"
    assert put(running, text, "r1") == PutIn("taken")
    accepted(running, "r1")
    [send] = fake.sends()
    assert send["text"] == text and send["bytes"] == muse.MESSAGE_LIMIT


@posix
def test_the_send_runs_the_window_s_program_without_the_api_key(start, fake, monkeypatch):
    monkeypatch.setenv(muse.API_KEY, "a-key-of-the-person-s")
    running = start()
    win = window(fake, running)
    ready(running)
    assert put(running, "keyless", "r1") == PutIn("taken")
    accepted(running, "r1")
    [send] = fake.sends()
    assert muse.API_KEY in win.env
    assert muse.API_KEY not in send["env"]
    assert send["program"] == str(fake.sender)
    assert fake.programs_for == [running.window.pid]


@posix
def test_the_send_runs_muse_s_own_program_behind_a_wrapper_that_stays(start, fake):
    real = fake.bin_dir / "muse"
    moved = fake.bin_dir / "muse-itself"
    real.rename(moved)
    real.write_text(f'#!/bin/sh\n"{moved}" "$@"\ncode=$?\nexit $code\n', encoding="utf-8")
    real.chmod(0o755)
    running = start()
    [row] = until(fake.windows, what="the window's session file")
    assert row["pid"] != running.window.pid
    ready(running)
    assert put(running, "past the wrapper", "r1") == PutIn("taken")
    accepted(running, "r1")
    assert [send["target"] for send in fake.sends()] == [row["session"]]
    assert fake.programs_for == [row["pid"]]


# -- refused before anything starts -----------------------------------------------------------

def test_windows_is_refused_before_anything_starts(fake, monkeypatch):
    monkeypatch.setattr(muse, "sys", SimpleNamespace(platform="win32"))
    with pytest.raises(host.Refused) as caught:
        host.launch("muse", ["muse"], cwd=str(fake.cwd))
    assert str(caught.value) == muse.REFUSE_WINDOWS and not caught.value.flags
    assert fake.argv_log() == []


@posix
def test_a_system_muse_was_not_tried_on_is_refused(fake, monkeypatch):
    monkeypatch.setattr(muse, "SEEN_ON", ())
    with pytest.raises(host.Refused) as caught:
        host.launch("muse", ["muse"], cwd=str(fake.cwd))
    name = muse.SYSTEM_NAMES.get(sys.platform, sys.platform)
    assert str(caught.value) == (f"A named Muse session in its own terminal hasn't been "
                                 f"tried on {name}, so Moxi doesn't start one there. "
                                 "To use Muse without agents' messages, run `muse` by "
                                 "itself.")
    assert fake.argv_log() == []


def test_the_exact_words_of_the_refusals():
    assert muse.REFUSE_WINDOWS == (
        "Muse has no session messages on Windows, so a named Muse session can't run in its "
        "own terminal there. To use Muse without agents' messages, run `muse` by itself.")
    assert muse.REFUSE_OLD.format(version="1.5.0") == (
        "Muse 1.5.0 can't take agents' messages in its terminal: 1.5.1 or newer is needed. "
        "Update Muse. To use Muse without agents' messages, run `muse` by itself.")
    assert muse.REFUSE_NO_VERSION.format(why="no number") == (
        "Muse's version can't be read (no number), so Moxi can't tell whether its terminal "
        "takes agents' messages: 1.5.1 or newer is needed. Update Muse. To use Muse without "
        "agents' messages, run `muse` by itself.")
    assert muse.REFUSE_SYSTEM.format(system="macOS") == (
        "A named Muse session in its own terminal hasn't been tried on macOS, so Moxi "
        "doesn't start one there. To use Muse without agents' messages, run `muse` by "
        "itself.")


@posix
@pytest.mark.parametrize("version, code, message", [
    ("muse 1.5.0", 0, muse.REFUSE_OLD.format(version="1.5.0")),
    ("muse 1.4.9", 0, muse.REFUSE_OLD.format(version="1.4.9")),
    ("muse dev build", 0, None),
    ("muse 1.5.4", 2, None),
])
def test_a_muse_too_old_or_unread_is_refused(fake, monkeypatch, version, code, message):
    monkeypatch.setenv("FAKE_MUSE_VERSION", version)
    monkeypatch.setenv("FAKE_MUSE_VERSION_EXIT", str(code))
    with pytest.raises(host.Refused) as caught:
        host.launch("muse", ["muse"], cwd=str(fake.cwd))
    assert not caught.value.flags
    if message is None:
        assert str(caught.value).startswith("Muse's version can't be read (")
        assert str(caught.value).endswith("1.5.1 or newer is needed. Update Muse. To use "
                                          "Muse without agents' messages, run `muse` by "
                                          "itself.")
    else:
        assert str(caught.value) == message
    assert fake.argv_log() == [["--version"]]
    assert fake.windows() == []
    assert not any(host.records_dir().glob("*.json"))


@posix
def test_a_muse_new_enough_starts(fake, monkeypatch, start):
    monkeypatch.setenv("FAKE_MUSE_VERSION", "muse 1.5.1")
    running = start()
    window(fake, running)
    ready(running)


@posix
@pytest.mark.parametrize("words, message", [
    (["-c", "managed_hooks_path=/x.json"],
     muse.REFUSE_HOST_SETTING.format(key="managed_hooks_path")),
    (["--config", "managed_hooks_env_vars=[]"],
     muse.REFUSE_HOST_SETTING.format(key="managed_hooks_env_vars")),
    (["--config=managed_hooks_path=/x.json"],
     muse.REFUSE_HOST_SETTING.format(key="managed_hooks_path")),
    (["-cmanaged_hooks_env_vars=[]"],
     muse.REFUSE_HOST_SETTING.format(key="managed_hooks_env_vars")),
    (["--model", "m", "--no-session-log"],
     muse.REFUSE_FIGHTING_FLAG.format(flag="--no-session-log")),
    (["sessions", "list"], muse.REFUSE_SUBCOMMAND.format(word="sessions")),
    (["session-message", "send"], muse.REFUSE_SUBCOMMAND.format(word="session-message")),
])
def test_a_flag_the_host_sets_or_that_fights_it_is_refused_by_name(fake, words, message):
    with pytest.raises(host.Refused) as caught:
        host.launch("muse", ["muse", *words], cwd=str(fake.cwd))
    assert caught.value.flags and str(caught.value) == message
    assert fake.argv_log() == []


def test_the_flags_the_host_reads_and_those_it_leaves():
    assert muse.flag_refusal(["muse", "-c", "model=x", "--", "--no-session-log"]) is None
    assert muse.flag_refusal(["muse", "a first prompt -c managed_hooks_path=x"]) is None
    assert muse.flag_refusal(["muse", "-c", " managed_hooks_path = x"]).message == \
        muse.REFUSE_HOST_SETTING.format(key="managed_hooks_path")
    assert muse.flag_refusal(["muse", "--no-session-log=1"]).message == \
        muse.REFUSE_FIGHTING_FLAG.format(flag="--no-session-log")
    for word in muse.SUBCOMMANDS:
        assert muse.flag_refusal(["muse", word]).message == \
            muse.REFUSE_SUBCOMMAND.format(word=word)


# -- nothing left behind -------------------------------------------------------------------

@posix
def test_after_the_launch_ends_nothing_of_the_host_is_left(start, fake):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    records = host.records_dir()
    records.mkdir(parents=True, exist_ok=True)
    stale = records / "muse-leader-0000000000a1.json"
    stale.write_text(json.dumps({"pid": gone.pid, "started": time.time() - 7200,
                                 "harness": "muse", "name": "muse-leader-0000000000a1"}),
                     encoding="utf-8")
    assert host.left_behind() == []
    running = start()
    win = window(fake, running)
    ready(running)
    assert not stale.exists()
    assert put(running, "a whole session", "r1") == PutIn("taken")
    mid = accepted(running, "r1")
    win.lines(*turn_of("run-1", mid, "a whole session"))
    wait_shown(running, "r1")
    running.end("the test ends it")
    assert running.window_exited()
    found = proc.identity(win.pid)
    assert found is None or not proc.alive(found)
    assert not any(host.records_dir(os.environ).glob("*.json"))
    assert [left for left in host.left_behind() if left.record.harness == "muse"] == []
