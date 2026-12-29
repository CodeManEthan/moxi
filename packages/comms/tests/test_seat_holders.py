"""A bind names the launch its session belongs to.

Each adapter reads the launcher's request id from its own environment once, at its first
bind, and sends it as `launch` on every bind after: "" when no launch stamped the
session, and nothing at all when the launcher's API can't be loaded.
"""

from __future__ import annotations

import contextlib
import dataclasses
import itertools
import json
import logging
import os
import uuid
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
from conftest import write_config
from conftest import LIVE_S, clock_reads_warm, wait_until
from fake_turns import FakeSession, fake_find
from opencode_host_kit import hosted_adapter

from moxi import modules
from moxi_comms import client as client_mod
from moxi_comms import api, checks, codex_threads, name_holders, pagehandlers, paths, \
    roster_view, wire
from moxi_comms.adapters import respawn
from moxi_comms.adapters.acp import AcpAdapter, AcpAgent
from moxi_comms.adapters.codex import CodexAdapter
from moxi_comms.adapters.codex_roster import CodexAgent
from moxi_comms.adapters.pi_adapter import PiAdapter, PiAgent
from moxi_comms.adapters.terminal_session import TerminalAdapter
from moxi_comms.claimhold import CLAIM_SOCKET_ENV, ClaimServer
from moxi_comms.client import DaemonClient, DaemonError, LauncherRequest
from moxi_comms.constants import NAME_ENV
from moxi_comms.daemon import Daemon
from moxi_comms.membership import DEFAULT_PROC, TREE
from moxi_comms.paths import daemon_socket

#: The launcher's stamp, as a launch writes it into the session's environment.
REQUEST_ENV = "MOXI_LAUNCHER_REQUEST"
FAST = 0.05


@pytest.fixture(autouse=True)
def _warm(monkeypatch):
    clock_reads_warm(monkeypatch, "codex", "opencode", "pi", "muse")


@pytest.fixture
def binds(monkeypatch) -> list:
    """The params of every `bind` a client sends, in order."""
    seen: list = []
    real = DaemonClient.call

    def call(self, method, params=None, **kw):
        if method == "bind":
            seen.append(dict(params or {}))
        return real(self, method, params, **kw)

    monkeypatch.setattr(DaemonClient, "call", call)
    return seen


@pytest.fixture
def loads(monkeypatch) -> list:
    """Every `moxi.modules.load` of the launcher, by interface."""
    seen: list = []
    real = modules.load

    def load(name, *args, **kwargs):
        if name == "launcher":
            seen.append(kwargs.get("interface"))
        return real(name, *args, **kwargs)

    monkeypatch.setattr(modules, "load", load)
    return seen


def launcher_absent(monkeypatch) -> None:
    real = modules.load

    def load(name, *args, **kwargs):
        if name == "launcher":
            return SimpleNamespace(state=modules.ABSENT, api=None)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(modules, "load", load)


# ------------------------------------------------------------------ the adapters

def codex(rig, tmp_path):
    agent = CodexAgent(qualified="planner@proj-a", name="planner", scope="proj-a",
                       cwd=str(tmp_path), thread_file=codex_threads.path("planner@proj-a"),
                       directors=[])
    return CodexAdapter(agent, find=fake_find(FakeSession()), autoreconnect=False,
                        clock=rig.clock)


def opencode(rig, tmp_path):
    adapter, _session = hosted_adapter(rig, tmp_path, autoreconnect=False)
    return adapter


def pi(rig, tmp_path):
    session = FakeSession("pi-ses-1")
    session.harness = "pi"
    agent = PiAgent(qualified="worker@proj-a", name="worker", scope="proj-a",
                    cwd=str(tmp_path), session_id="pi-ses-1", env={})
    return PiAdapter(agent, find=fake_find(session), harness_pid=os.getpid(),
                     autoreconnect=False, clock=rig.clock)


def acp(rig, tmp_path):
    session = FakeSession("acp-ses-1", capabilities={
        "agents", "deliver", "environ", "exit", "interactions", "keep", "only-if-idle",
        "stop-handler"})
    session.harness = "muse"
    agent = AcpAgent(qualified="worker@proj-a", name="worker", scope="proj-a",
                     cwd=str(tmp_path), harness="muse", directors=[])
    return AcpAdapter(agent, find=fake_find(session), harness_pid=os.getpid(),
                      autoreconnect=False, clock=rig.clock)


def terminal(rig, tmp_path):
    session = FakeSession("grok-ses-1", capabilities={"put-in"})
    session.harness = "grok"
    agent = AcpAgent(qualified="worker@proj-a", name="worker", scope="proj-a",
                     cwd=str(tmp_path), harness="grok", directors=[])
    return TerminalAdapter(agent, find=fake_find(session), harness_pid=os.getpid(),
                           autoreconnect=False, clock=rig.clock)


HARNESSES = {"codex": codex, "opencode": opencode, "pi": pi, "acp": acp,
             "terminal": terminal}


def start_harness(rig, tmp_path, kind):
    adapter = HARNESSES[kind](rig, tmp_path)
    adapter.start()
    assert wait_until(lambda: adapter.agent.qualified in rig.daemon.bindings,
                      timeout=LIVE_S), kind
    return adapter


def test_the_claude_adapter_sends_its_launch(rig, binds, monkeypatch):
    monkeypatch.setenv(REQUEST_ENV, "req-claude")
    rig.shim(name="planner", scope="proj-a")
    assert [b.get("launch") for b in binds] == ["req-claude"]


def test_a_session_no_launch_stamped_sends_an_empty_launch(rig, binds, monkeypatch):
    monkeypatch.delenv(REQUEST_ENV, raising=False)
    rig.shim(name="planner", scope="proj-a")
    assert binds[0]["launch"] == ""


@pytest.mark.parametrize("kind", sorted(HARNESSES))
def test_each_harness_adapter_sends_its_launch(rig, binds, monkeypatch, tmp_path, kind):
    monkeypatch.setenv(REQUEST_ENV, f"req-{kind}")
    adapter = start_harness(rig, tmp_path, kind)
    try:
        assert binds and {b.get("launch") for b in binds} == {f"req-{kind}"}
    finally:
        adapter.stop()


def test_a_module_process_holding_a_name_sends_its_launch(rig, binds, monkeypatch):
    monkeypatch.setenv(REQUEST_ENV, "req-server")
    srv = ClaimServer("relay", "proj-a", kind="claude-shim", arm=True,
                      backoff=itertools.repeat(FAST))
    srv.start()
    try:
        assert wait_until(lambda: "relay@proj-a" in rig.daemon.bindings, timeout=LIVE_S)
        assert binds[0]["launch"] == "req-server"
    finally:
        srv.stop()


def test_an_adapter_that_cant_load_the_launcher_sends_no_launch(rig, binds, monkeypatch,
                                                                tmp_path):
    monkeypatch.setenv(REQUEST_ENV, "req-x")
    launcher_absent(monkeypatch)
    rig.shim(name="reviewer", scope="proj-a")
    adapter = start_harness(rig, tmp_path, "codex")
    adapter.stop()
    assert len(binds) == 2 and all("launch" not in b for b in binds)


def test_a_reconnect_loads_nothing_and_sends_the_same_launch(rig, binds, loads,
                                                            monkeypatch):
    # The daemon runs in this process: its own seat question is left out of the count.
    monkeypatch.setattr(name_holders, "seat_answer", lambda *a, **k: name_holders.PLAIN)
    monkeypatch.setenv(REQUEST_ENV, "req-again")
    s = rig.shim(name="planner", scope="proj-a", start=False)
    assert s._connect_once()
    first = s._client
    monkeypatch.setenv(REQUEST_ENV, "req-changed")
    first.close()
    assert wait_until(lambda: "planner@proj-a" not in rig.daemon.bindings)
    assert s._connect_once() and s._client is not first
    assert [b["launch"] for b in binds] == ["req-again", "req-again"]
    assert loads == [10]


def test_the_stamp_is_read_from_the_mapping_given():
    assert LauncherRequest({REQUEST_ENV: " req-1 "}).value() == "req-1"
    assert LauncherRequest({}).value() == ""
    assert client_mod.launcher_request({"OTHER": "x"}) == ""


def test_a_bind_with_no_launch_says_nothing_of_one():
    sent = {}

    class Recording(DaemonClient):
        def call(self, method, params=None, **kw):
            sent.update(params)
            return {}

    Recording().bind(name="planner", launch=None)
    assert "launch" not in sent
    Recording().bind(name="planner", launch="")
    assert sent["launch"] == ""


# ------------------------------------------------------------------ a replaced adapter

@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: the session's wrapper replaces its adapter, and no "
                           "process's environment is read there")
def test_a_replaced_claude_adapter_reads_the_sessions_own_launch(tmp_path):
    """The new adapter starts with the environment of the session's own `claude`
    (`respawn.session_env`), so its stamp is the session's."""
    key = "a" * 32
    sock = str(paths.claim_socket(key))
    env = {"PATH": os.environ.get("PATH", ""), NAME_ENV: "planner",
           CLAIM_SOCKET_ENV: sock, REQUEST_ENV: "req-session"}
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; print('running', flush=True); time.sleep(30)"],
        env=env, stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline() == "running\n"
        record = {"kind": respawn.CLAUDE_KIND, "socket": sock,
                  "claim": {"qualified": "planner", "name": "planner"}, "state": "bound",
                  "roots": [{"pid": proc.pid, "start": DEFAULT_PROC.start_time(proc.pid),
                             "reach": TREE}]}
        got = respawn.session_env(record)
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()
    assert LauncherRequest(got).value() == "req-session"


# ------------------------------------------------------------------ the daemon's decision

SEAT = "planner"


class Launcher:
    """A stand-in for the launcher's API at interface 10: `seat_name` answers `answer`
    (a `SeatName`-shaped value, None, or an exception to raise) and keeps each question."""

    REQUEST_ENV = REQUEST_ENV

    def __init__(self, answer=None, *, unlaunched=None):
        self.answer, self.unlaunched, self.asked = answer, unlaunched, []

    def seat_name(self, name, scope=None, request_id=None, *, timeout_s=1.0):
        self.asked.append((name, scope, request_id))
        answer = self.unlaunched if request_id is None and self.unlaunched else self.answer
        if isinstance(answer, BaseException):
            raise answer
        return answer


def seat(launched_as, launched_name=None, seats=(SEAT,)):
    return SimpleNamespace(seats=tuple(seats), launched_as=launched_as,
                           launched_name=launched_name)


def launcher_answers(monkeypatch, stand_in, *, state=modules.PRESENT) -> Launcher:
    real = modules.load

    def load(name, *args, **kwargs):
        if name == "launcher" and kwargs.get("interface") == name_holders.LAUNCHER_INTERFACE:
            return SimpleNamespace(state=state, api=stand_in if state == modules.PRESENT
                                   else None)
        return real(name, *args, **kwargs)

    monkeypatch.setattr(modules, "load", load)
    return stand_in


def held_names() -> set:
    """The qualified names the daemon binds now, by its own `agents` answer."""
    c = DaemonClient(daemon_socket()).connect()
    try:
        return {b["qualified"] for b in c.call("agents")["bindings"]}
    finally:
        c.close()


@contextlib.contextmanager
def bound(**kw):
    """One bind on its own connection, held open while the block runs: its answer.

    Leaving closes the connection and waits until the daemon no longer holds the name.
    The daemon drops a binding when its own reader sees the close, which can come after
    the caller's next bind of the same name."""
    c = DaemonClient(daemon_socket()).connect()
    try:
        answer = c.bind(**kw)
    except BaseException:
        c.close()
        raise
    try:
        yield answer
    finally:
        c.close()
    q = answer["identity"]["qualified"]
    assert wait_until(lambda: q not in held_names()), f"the daemon still holds {q}"


def refused(**kw) -> DaemonError:
    with pytest.raises(DaemonError) as caught, bound(**kw):
        pass
    return caught.value


def mark_of(rig, q):
    return rig.daemon.bindings[q].mark


#: how long the daemon's drop of an ended binding is held back in the test of `bound`
LATE_DROP_S = 0.3


def test_a_bind_after_bound_waits_for_the_daemon_to_let_go(rig, monkeypatch):
    """The daemon drops a closed connection's binding on a thread of its own: `bound`
    leaves only once it has, so the same name binds again at once."""
    drop = rig.daemon.host._on_closed

    def late(conn):
        time.sleep(LATE_DROP_S)
        drop(conn)

    monkeypatch.setattr(rig.daemon.host, "_on_closed", late)
    launcher_answers(monkeypatch, Launcher(None))
    with bound(name="helper", scope="proj-a", launch=""):
        pass
    with bound(name="helper", scope="proj-a", launch=""):
        assert "helper@proj-a" in rig.daemon.bindings


def test_a_name_no_seat_takes_binds_as_before(rig, monkeypatch):
    stand_in = launcher_answers(monkeypatch, Launcher(None))
    with bound(name="helper", scope="proj-a", launch="req-1"):
        assert mark_of(rig, "helper@proj-a") is None
    assert stand_in.asked == [("helper", "proj-a", "req-1")]


def test_the_seats_own_launch_binds_with_no_mark(rig, monkeypatch):
    launcher_answers(monkeypatch, Launcher(seat("same", SEAT)))
    with bound(name=SEAT, launch="req-seat") as answer:
        assert answer["identity"]["qualified"] == SEAT
        assert mark_of(rig, SEAT) is None


@pytest.mark.parametrize(("launched", "words"), [
    ("builder", "was launched as builder"),
    (None, "was launched with no comms name"),
])
def test_a_launch_under_another_name_is_refused(rig, monkeypatch, launched, words):
    launcher_answers(monkeypatch, Launcher(seat("other", launched, seats=(SEAT, "zeta"))))
    exc = refused(name=SEAT, launch="req-other")
    assert exc.code == wire.NAME_RESERVED
    assert str(exc) == (f"{SEAT} is the name of seat {SEAT}, and this session {words}. "
                        f"Start the seat with: moxi launcher run --seat {SEAT}")
    assert SEAT not in rig.daemon.bindings


def test_the_refusal_names_the_qualified_name(rig, monkeypatch):
    launcher_answers(monkeypatch, Launcher(seat("other", "builder@team")))
    exc = refused(name=SEAT, scope="team", launch="req-other")
    assert str(exc).startswith(f"{SEAT}@team is the name of seat {SEAT}, and this session "
                               "was launched as builder@team.")


@pytest.mark.parametrize(("answer", "launch", "reason"), [
    (seat("unlaunched"), "", name_holders.BY_HAND),
    (seat("unknown"), "req-gone", name_holders.NOT_LOGGED),
    (seat("unlaunched"), None, name_holders.NO_LAUNCH),
])
def test_a_seats_name_with_no_proof_binds_with_a_mark(rig, monkeypatch, answer, launch,
                                                      reason):
    launcher_answers(monkeypatch, Launcher(answer))
    with bound(name=SEAT, launch=launch):
        mark = mark_of(rig, SEAT)
    assert mark == name_holders.SeatMark(SEAT, reason)
    assert mark.text == f"not launched as seat {SEAT}: {reason}"


def test_the_marks_reasons_are_the_agent_lists_words():
    assert name_holders.BY_HAND == "started outside the launcher"
    assert name_holders.NO_LAUNCH == "its wrapper sent no launch; relaunch it"
    assert name_holders.NOT_LOGGED == "its launch is not in the launch log"


@pytest.mark.parametrize("state", [modules.ABSENT, modules.BROKEN])
def test_no_launcher_or_an_older_one_binds_with_no_mark(rig, monkeypatch, state):
    launcher_answers(monkeypatch, None, state=state)
    with bound(name=SEAT, launch="req-1"):
        assert mark_of(rig, SEAT) is None


def busy():
    from moxi.store import StoreError

    class Busy(StoreError):
        pass

    return Busy("the launch log is held")


def too_new():
    from moxi.store import StoreTooNew
    return StoreTooNew("launcher.db", 99, 1)


@pytest.mark.parametrize("error", [busy, too_new], ids=["busy", "too-new"])
def test_a_log_that_cant_be_read_binds_with_a_mark(rig, monkeypatch, caplog, error):
    stand_in = launcher_answers(monkeypatch, Launcher(error(), unlaunched=seat("unlaunched")))
    with caplog.at_level(logging.WARNING, logger="comms.name_holders"), \
            bound(name=SEAT, launch="req-1"):
        assert mark_of(rig, SEAT) == name_holders.SeatMark(SEAT, name_holders.LOG_UNREAD)
        (row,) = checks.seat_mark_rows()
    assert row.name == f"seat name: {SEAT}" and row.state == "warn"
    assert row.detail == f"bound, not launched as seat {SEAT}: {name_holders.LOG_UNREAD}"
    assert row.problem == "Comms could not read the launch log to verify a seat's binding"
    assert row.fix_words == ("Run the launcher doctor checks to investigate "
                             "the unreadable launch log")
    assert row.fix_command == "moxi doctor launcher"
    assert stand_in.asked == [(SEAT, "global", "req-1"), (SEAT, "global", None)]
    assert "the launch log can't be read" in caplog.text


def test_presets_that_cant_be_read_bind_with_no_mark_and_a_log_line(rig, monkeypatch,
                                                                     caplog):
    from moxi.config import ConfigError

    launcher_answers(monkeypatch, Launcher(ConfigError("presets.toml", "seat", "not a table", "fix it")))
    with caplog.at_level(logging.WARNING, logger="comms.name_holders"), \
            bound(name=SEAT, launch="req-1"):
        assert mark_of(rig, SEAT) is None
    assert "presets can't be read" in caplog.text


def test_any_other_failure_of_the_launcher_binds_with_no_mark(rig, monkeypatch):
    launcher_answers(monkeypatch, Launcher(RuntimeError("boom")))
    with bound(name=SEAT, launch="req-1"):
        assert mark_of(rig, SEAT) is None


def test_a_connector_bind_and_an_auto_named_one_are_not_asked(rig, monkeypatch):
    stand_in = launcher_answers(monkeypatch, Launcher(seat("other", "builder")))
    with bound(name=SEAT, adapter="connector", launch="req-1"):
        assert SEAT in rig.daemon.bindings
    with bound(name="auto", launch="req-1") as answer:
        assert answer["identity"]["tier"] == "ephemeral"
    assert stand_in.asked == []


def test_a_name_held_for_the_connector_is_decided_by_its_own_rule(rig, monkeypatch):
    real = modules.announced
    monkeypatch.setattr(modules, "announced", lambda name: (
        SimpleNamespace(name=name, state=modules.PRESENT)
        if name == name_holders.CONNECTOR_MODULE else real(name)))
    write_config(None, f'[connector]\nidentity = "{SEAT}"\n')
    stand_in = launcher_answers(monkeypatch, Launcher(seat("other", "builder")))
    exc = refused(name=SEAT, launch="req-1")
    assert str(exc) == name_holders.bind_refusal(SEAT)
    assert stand_in.asked == []


@pytest.mark.parametrize(("scope", "global_", "asked"), [
    (None, False, "global"), ("", False, "global"), ("proj-a", True, "global"),
    ("proj-a", False, "proj-a")])
def test_the_question_names_the_scope_the_bind_binds_in(rig, monkeypatch, scope, global_,
                                                        asked):
    stand_in = launcher_answers(monkeypatch, Launcher(None))
    with bound(name=SEAT, scope=scope, global_=global_, launch=""):
        pass
    assert stand_in.asked == [(SEAT, asked, None)]


def test_a_second_session_with_the_seats_own_stamp_is_refused_as_already_bound(
        rig, monkeypatch):
    launcher_answers(monkeypatch, Launcher(seat("same", SEAT)))
    with bound(name=SEAT, launch="req-seat"):
        exc = refused(name=SEAT, launch="req-seat")
        assert exc.code == wire.NAME_HELD
        assert mark_of(rig, SEAT) is None


# ------------------------------------------------------------------ the mark shown

def test_the_agents_answer_carries_the_mark_of_a_marked_binding_only(rig, monkeypatch):
    launcher_answers(monkeypatch, Launcher(seat("unlaunched")))
    with bound(name=SEAT, launch=""), bound(name="helper", scope="proj-a", launch=""):
        c = DaemonClient(daemon_socket()).connect()
        try:
            answer = c.call("agents")
        finally:
            c.close()
    marks = {b["qualified"]: b["seat_mark"] for b in answer["bindings"]}
    assert marks[SEAT] == {"seat": SEAT, "reason": name_holders.BY_HAND}
    assert marks["helper@proj-a"] == {"seat": SEAT, "reason": name_holders.BY_HAND}
    launcher_answers(monkeypatch, Launcher(seat("same", SEAT)))
    with bound(name=SEAT, launch="req-seat"):
        c = DaemonClient(daemon_socket()).connect()
        try:
            (row,) = c.call("agents")["bindings"]
        finally:
            c.close()
    assert row["seat_mark"] is None


def test_the_agent_list_prints_the_mark_after_the_adapter(rig, monkeypatch):
    launcher_answers(monkeypatch, Launcher(seat("unlaunched")))
    with bound(name=SEAT, launch=""):
        code, out = rig.cli(["agents"])
        rows = api.roster_rows()
        json_code, json_out = rig.cli(["agents", "--json"])
    assert code == 0
    (line,) = [ln for ln in out.splitlines() if ln.startswith(SEAT)]
    assert line.endswith(f"adapter claude-shim, not launched as seat {SEAT}: "
                         f"{name_holders.BY_HAND}")
    (row,) = [r for r in rows if r.qualified == SEAT]
    assert row.seat_mark == name_holders.SeatMark(SEAT, name_holders.BY_HAND)
    assert json_code == 0
    (got,) = [r for r in json.loads(json_out)["rows"] if r["qualified"] == SEAT]
    assert got["seat_mark"] == {"seat": SEAT, "reason": name_holders.BY_HAND}


def test_a_row_with_no_mark_prints_as_before():
    info = {"bindings": [{"qualified": SEAT, "tier": "chosen", "adapter": "codex",
                          "seat_mark": None},
                         {"qualified": "old", "tier": "chosen", "adapter": "codex"}],
            "standing": []}
    assert roster_view.render_agents(info).splitlines() == [
        f"{SEAT:<24} chosen     adapter codex", f"{'old':<24} chosen     adapter codex"]


def test_doctor_warns_once_for_each_marked_binding(rig, monkeypatch):
    launcher_answers(monkeypatch, Launcher(seat("unknown")))
    with bound(name=SEAT, launch="req-gone"), bound(name="helper", launch="req-gone"):
        rows = checks.seat_mark_rows()
    assert [(r.name, r.state) for r in rows] == [("seat name: helper", "warn"),
                                                  (f"seat name: {SEAT}", "warn")]
    assert rows[1].detail == (f"bound, not launched as seat {SEAT}: "
                              f"{name_holders.NOT_LOGGED}")
    assert rows[1].problem == ("A seat's name is bound with no launch of that seat "
                               "behind it")
    assert rows[1].fix_words == (f"Once that session has ended, run moxi launcher "
                                 f"run --seat {SEAT}")
    assert rows[1].fix == rows[1].fix_words
    assert rows[1].fix_command is None
    assert checks.seat_mark_rows(ask=lambda: None) == []
    assert checks.seat_mark_rows(ask=lambda: {"bindings": [
        {"qualified": SEAT, "seat_mark": None}, {"qualified": "x"}]}) == []


def test_doctor_comms_gives_the_seat_name_rows(monkeypatch):
    from moxi.doctor import Row

    row = Row("comms", f"seat name: {SEAT}", "warn", "bound, ...", "...")
    monkeypatch.setattr(checks, "seat_mark_rows", lambda **kw: [row])
    assert row in checks.doctor_rows()


def test_the_page_row_carries_the_mark():
    mark = name_holders.SeatMark(SEAT, name_holders.NO_LAUNCH)
    row = api.RosterRow(qualified=SEAT, name=SEAT, scope="global", live=True, kind=None,
                        module=None, tier="chosen", adapter="claude-shim", seat_mark=mark)
    assert pagehandlers._row(row)["seat_mark"] == {"seat": SEAT,
                                                   "reason": name_holders.NO_LAUNCH}
    plain = dataclasses.replace(row, seat_mark=None)
    assert pagehandlers._row(plain)["seat_mark"] is None


def test_a_mark_reads_back_only_from_a_seat_and_a_reason():
    assert name_holders.mark_of({"seat": SEAT, "reason": "r"}) == name_holders.SeatMark(
        SEAT, "r")
    for value in (None, {}, {"seat": SEAT}, {"seat": "", "reason": "r"}, ["x"],
                  {"seat": 3, "reason": "r"}):
        assert name_holders.mark_of(value) is None


# ------------------------------------------------------------------ the real launcher

def real_launcher(launches) -> None:
    """The launcher at interface 10 in this test's home, with one seat preset for each
    name `launches` gives and one launch row for each `(request id, comms name)` there;
    the test is skipped where that launcher isn't installed."""
    found = modules.load("launcher", interface=name_holders.LAUNCHER_INTERFACE)
    if not found.ok:
        pytest.skip(f"the launcher at interface 10 isn't installed: {found.reason}")
    presets = pytest.importorskip("moxi_launcher.presets")
    store = pytest.importorskip("moxi_launcher.store")
    seats = sorted({name for name in launches.values() if name != "builder"})
    where = presets.path()
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_text("".join(f'[seat.{name}]\nharness = "claude"\nidentity = "{name}"\n'
                             for name in seats), encoding="utf-8")
    conn = store.connect()
    try:
        for rid, identity in launches.items():
            store.insert(conn, request_id=rid, by="ann", harness="claude", target="headless",
                         cwd=os.getcwd(), values={"identity": identity, "scope": ""},
                         argv=["claude"], env={}, posture="", preset_kind="seat",
                         preset_name=seats[0] if identity == "builder" else identity,
                         identity=identity, scope=None, session_id=str(uuid.uuid4()))
    finally:
        conn.close()


def test_the_launchers_own_answer_decides_the_bind(rig):
    real_launcher({"req-seat": SEAT, "req-builder": "builder"})
    with bound(name=SEAT, launch="req-seat"):
        assert mark_of(rig, SEAT) is None
    assert "builder" in str(refused(name=SEAT, launch="req-builder"))
    with bound(name=SEAT, launch=""):
        assert mark_of(rig, SEAT) == name_holders.SeatMark(SEAT, name_holders.BY_HAND)
    with bound(name=SEAT, launch="req-nowhere"):
        assert mark_of(rig, SEAT) == name_holders.SeatMark(SEAT, name_holders.NOT_LOGGED)


# ------------------------------------------------------------------ a daemon restart

SEATS = [f"seat-{n:02d}" for n in range(30)]
#: How long the 30 seats have to bind again after a restart, in the worst run.
REBIND_S = 30.0


class BusyLog(Launcher):
    """The launcher with its launch log busy: each question with a request id waits its
    full second and raises `Busy`; one with none, the presets' own answer, says the name
    is the seat's of the same name."""

    def __init__(self):
        super().__init__(None)
        self.busy = False

    def seat_name(self, name, scope=None, request_id=None, *, timeout_s=1.0):
        self.asked.append((name, scope, request_id))
        if request_id is None:
            return seat("unlaunched", seats=(name,))
        if self.busy:
            time.sleep(timeout_s)
            raise busy()
        return seat("same", name, seats=(name,))


def seats_bound(rig, caplog, launches) -> list:
    """The 30 seats' sessions, each a Claude adapter stamped with its own launch and bound."""
    shims = []
    for rid, name in launches.items():
        shim = rig.shim(name=name, autoreconnect=True, backoff=itertools.repeat(0.02),
                        start=False)
        shim.launcher_request = LauncherRequest({REQUEST_ENV: rid})
        shims.append(shim)
    for shim in shims:
        shim.start()
    assert wait_until(lambda: set(SEATS) <= set(rig.daemon.bindings), timeout=REBIND_S)
    caplog.clear()
    return shims


def restarted(rig) -> float:
    """Stop the rig's daemon and start a fresh one under the live seats: the seconds until
    all 30 are bound again."""
    rig.daemon.stop()
    began = time.monotonic()
    rig.daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False).start()
    assert wait_until(lambda: set(SEATS) <= set(rig.daemon.bindings), timeout=REBIND_S)
    return time.monotonic() - began


def test_thirty_seats_bind_again_after_a_restart_with_the_log_readable(rig, caplog):
    launches = {f"req-{name}": name for name in SEATS}
    real_launcher(launches)
    with caplog.at_level(logging.WARNING):
        seats_bound(rig, caplog, launches)
        took = restarted(rig)
    assert all(rig.daemon.bindings[name].mark is None for name in SEATS)
    assert "bind refused" not in caplog.text
    print(f"30 seats bound again in {took:.2f} s, the launch log readable")


def test_thirty_seats_bind_again_after_a_restart_with_the_log_busy(rig, monkeypatch,
                                                                   caplog):
    launches = {f"req-{name}": name for name in SEATS}
    stand_in = launcher_answers(monkeypatch, BusyLog())
    with caplog.at_level(logging.WARNING):
        seats_bound(rig, caplog, launches)
        stand_in.busy, stand_in.asked = True, []
        took = restarted(rig)
    assert {name: rig.daemon.bindings[name].mark for name in SEATS} == {
        name: name_holders.SeatMark(name, name_holders.LOG_UNREAD) for name in SEATS}
    assert "bind refused" not in caplog.text
    asked = {(name, rid) for name, _scope, rid in stand_in.asked}
    assert asked == {(name, rid) for rid, name in launches.items()} | {
        (name, None) for name in SEATS}
    assert took >= 1.0
    print(f"30 seats bound again in {took:.2f} s, the launch log busy")
