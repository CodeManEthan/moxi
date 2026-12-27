"""A launch's children fired at its prompts and ended: the child rows turns calls, the
detached firing process against a stand-in turns, the one path that ends a child, the
child mark in park, restore and crash discovery, and the refusal of a Codex child
whatever its hold."""

from __future__ import annotations

import http.client
import importlib
import json
import os
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest
from moxi import proc
from moxi_dev.testing import PROC_WAIT_S

from launcher_fake_harness import Harness
from moxi_launcher import (api, children, cli, feed, firing, first, fork, listen_children,
                           listen_ready, listeners, live, presets, slots, store, targets)
from moxi_launcher.api import LaunchRequest

turns = first.turns_api(quiet=True)
if turns is None:
    pytest.skip("turns is not installed", allow_module_level=True)

PARENT_SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
CHILD_SID = "9a8b7c6d-1111-4222-8333-444455556666"
REPORT_ENV = turns.REPORT_ENV
#: turns' own invocation registry, the one its endpoint keeps, reached through its API.
turns_invocations = importlib.import_module(f"{turns.__name__}.invocations")
pi_reader = pytest.importorskip("moxi_sessions.pi")


class _UnixHTTP(http.client.HTTPConnection):
    """One HTTP connection to turns' Pi leg over its Unix socket."""

    def __init__(self, path: str, timeout_s: float = 5.0):
        super().__init__("localhost", timeout=timeout_s)
        self.path = path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self.path)
        self.sock = sock


def leg_post(sock_path: str, path: str, body: dict, *, timeout_s: float = 5.0) -> dict:
    """Post one request to turns' Pi leg and return its successful JSON answer."""
    conn = _UnixHTTP(sock_path, timeout_s)
    try:
        conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        response = conn.getresponse()
        answer = json.loads(response.read() or b"{}")
        assert response.status == 200, (response.status, answer)
        return answer
    finally:
        conn.close()


@dataclass
class Event:
    """A session event as turns hands one to a listener."""

    event: str
    harness: str
    session_id: str | None
    env: dict[str, str] = field(default_factory=dict)
    text: str | None = None
    own: bool | None = None
    delivery_by: str | None = None
    delivery_senders: tuple | None = None
    cwd: str | None = "/work"
    invocation: str | None = None
    child: str | None = None
    end: str | None = None
    reason: str | None = None
    api: str | None = None
    report_held: bool | None = None


def child(name="sub", **over):
    """A child as a launch row records it: every key at its default, then `over`."""
    settings = {k: (list(s.default) if isinstance(s.default, list) else s.default)
                for k, s in children.KEYS.items()}
    settings.pop("from", None)
    settings.update(trigger="prompt-submit", hold="until-report", lifetime="until-report",
                    target=["slot"], brief="look", hold_cap_s=120)
    report = {k: s.default for k, s in children.REPORT_KEYS.items()}
    report["to"] = "parent"
    settings["report"] = {**report, **over.pop("report", {})}
    settings["rows"] = {}
    settings.update(over)
    return {"preset": name, "origin": "user", **settings}


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def claimed(monkeypatch):
    """Every event's endpoint holds the launch its stamp names: the claim itself is
    `test_listeners`'."""
    def claim(event, conn):
        rid = event.env.get(listeners.REQUEST_ENV)
        return store.get(conn, rid) if rid else None
    monkeypatch.setattr(listeners, "claim", claim)


@pytest.fixture(autouse=True)
def slots_here(monkeypatch):
    """Slots are installed and run here, whatever this machine has: a child's place asks
    both (`firing.place`)."""
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "CONDITIONS",
                        {**catalog.CONDITIONS, "slots-here": lambda harness: None})
    installed = slots.links
    monkeypatch.setattr(slots, "links", lambda name: name == "slots" or installed(name))


@pytest.fixture
def started(monkeypatch):
    """The firings and ends the rows start, in place of detached processes."""
    seen = {"jobs": [], "ends": []}
    monkeypatch.setattr(firing, "start",
                        lambda job, env=None: seen["jobs"].append(job))
    monkeypatch.setattr(firing, "start_end",
                        lambda row, env=None, report_deadline=None:
                        seen["ends"].append(row.request_id))
    return seen


def parent(conn, request_id="p1", kids=(), identity="builder@acme", harness="claude"):
    return store.insert(conn, request_id=request_id, by="someone", harness=harness,
                        target="slot", cwd="/work",
                        values={"mode": "interactive", "children": list(kids)},
                        argv=["claude"], env={listeners.REQUEST_ENV: request_id},
                        posture="operator",
                        session_id=PARENT_SID if harness in ("claude", "pi") else None,
                        identity=identity).row


def child_launch(conn, request_id="c1", *, invocation="inv-1", name="sub",
                 lifetime="until-report", grant="g-1", parent_sid=PARENT_SID,
                 session_id=CHILD_SID):
    duty = json.dumps({"invocation": invocation, "grant": grant, "child": name})
    return store.insert(conn, request_id=request_id, by="someone", harness="claude",
                        target="slot", cwd="/work", values={"mode": "interactive"},
                        argv=["claude"], env={listeners.REQUEST_ENV: request_id,
                                              REPORT_ENV: duty},
                        posture="operator", session_id=session_id, child_of=parent_sid,
                        child=name, lifetime=lifetime).row


def prompt(request_id="p1", **over):
    base = {"text": "fix the bug", "own": True}
    base.update(over)
    return Event("prompt", "claude", PARENT_SID,
                 {**os.environ, listeners.REQUEST_ENV: request_id}, **base)


# -- wait_ms ------------------------------------------------------------------------------


def test_wait_ms_is_the_longest_hold_with_the_flight_bound(conn, tmp_path):
    parent(conn, kids=[child("a", hold_cap_s=50), child("b", hold_cap_s=200),
                       child("c", trigger="none", hold_cap_s=900)])
    # A Moxi home of its own: with none, turns' flight bound is this machine's.
    env = {listeners.REQUEST_ENV: "p1", "MOXI_HOME": str(tmp_path / "moxi")}
    assert listen_children.wait_ms(env) == 210_000


def test_wait_ms_is_none_for_no_launch_or_no_child(conn):
    parent(conn)
    assert listen_children.wait_ms({listeners.REQUEST_ENV: "p1"}) is None
    assert listen_children.wait_ms({}) is None
    assert listen_children.wait_ms({listeners.REQUEST_ENV: "nope"}) is None


# -- the prompt row -----------------------------------------------------------------------


def test_an_own_prompt_fires_each_child_with_an_invocation(conn, started):
    parent(conn, kids=[child("sub", report_grace_s=60, rows={"run_limit_s": 180}),
                       child("quiet", trigger="none")])
    out = listen_children.prompt(prompt(api="anthropic-messages"))
    assert len(out) == 1 and isinstance(out[0], turns.Fired)
    fired = out[0]
    assert (fired.child, fired.hold, fired.wait_s, fired.lifetime) \
        == ("sub", "until-report", 120.0, "until-report")
    assert fired.launch_s >= 120 + 10
    assert fired.life_s == 240
    [job] = started["jobs"]
    assert job.invocation == fired.invocation and job.parent == PARENT_SID
    assert (job.parent_request, job.prompt, job.name, job.api, job.failed) \
        == ("p1", "fix the bug", "sub", "anthropic-messages", None)
    second = listen_children.prompt(prompt())
    assert second[0].invocation != fired.invocation


def test_a_prompt_child_inheriting_the_parents_run_limit_gets_a_life_bound(
        conn, started):
    store.insert(conn, request_id="p1", by="someone", harness="claude",
                 target="slot", cwd="/work",
                 values={"mode": "interactive", "run_limit_s": 180,
                         "children": [child("sub", report_grace_s=60)]},
                 argv=["claude"], env={listeners.REQUEST_ENV: "p1"},
                 posture="operator", session_id=PARENT_SID, identity="builder@acme")
    out = listen_children.prompt(prompt())
    assert len(out) == 1 and out[0].life_s == 240


def test_a_named_ask_registers_the_reporting_childs_life_bound(
        conn, started, monkeypatch):
    parent(conn, kids=[child("sub", report_grace_s=60,
                             rows={"run_limit_s": 180})])
    registered = []

    class Session:
        session_id = PARENT_SID

        def register_invocation(self, invocation, child_name, **facts):
            registered.append((invocation, child_name, facts))

        def close(self):
            pass

    fake_turns = SimpleNamespace(
        find=lambda **_kwargs: Session(),
        report_flight_s=lambda _env: 10,
    )
    monkeypatch.setattr(firing, "_turns", lambda _given: fake_turns)
    monkeypatch.setattr(firing, "note_fired", lambda *_args, **_kwargs: None)
    invocation = firing.fire_one(
        "sub", prompt="look deeper", env={**os.environ, listeners.REQUEST_ENV: "p1"})

    assert invocation is not None and started["jobs"][0].source == "ask"
    assert registered == [(invocation, "sub", {
        "hold": "none", "lifetime": "until-report", "delivery": "while-running",
        "late_report": "at-once", "launch_s": 100.0, "life_s": 240.0, "keep_open": True,
    })]


LOST = "Your recall was lost; ask again for the point you need."


def test_the_prompt_rows_fired_carries_the_childs_lost_notice(conn, started):
    parent(conn, kids=[child("sub", lost_notice=LOST), child("plain")])
    out = listen_children.prompt(prompt())
    assert [(f.child, f.lost_notice) for f in out] == [("sub", LOST), ("plain", "")]


def test_a_named_ask_registers_the_childs_lost_notice(conn, started, monkeypatch):
    parent(conn, kids=[child("sub", lost_notice=LOST)])
    registered = []

    class Session:
        session_id = PARENT_SID

        def register_invocation(self, invocation, child_name, **facts):
            registered.append(facts)

        def close(self):
            pass

    monkeypatch.setattr(firing, "_turns", lambda _given: SimpleNamespace(
        find=lambda **_kwargs: Session(), report_flight_s=lambda _env: 10))
    monkeypatch.setattr(firing, "note_fired", lambda *_args, **_kwargs: None)
    firing.fire_one("sub", prompt="look deeper",
                    env={**os.environ, listeners.REQUEST_ENV: "p1"})
    assert [facts["lost_notice"] for facts in registered] == [LOST]


def test_every_registration_of_a_firing_carries_its_lost_notice():
    registered = []

    class Session:
        def register_invocation(self, invocation, child_name, **facts):
            registered.append(facts.get("lost_notice"))
            return {"state": "open", "end": None}

    for source in ("ask", "prompt", "reply"):
        firing.register_firing(Session(), job(source=source,
                                              child=child("sub", lost_notice=LOST)),
                               life_s=None, keep_open=source == "ask")
    firing.register_firing(Session(), job(), life_s=None)
    assert registered == [LOST, LOST, LOST, None]


def test_an_own_prompt_fires_a_child_recorded_by_a_real_launch(
        conn, started, tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    Harness.on_path(tmp_path, monkeypatch)
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '[child.probe]\ntarget = ["slot"]\ntrigger = "prompt-submit"\n'
        'lifetime = "until-report"\nbrief = "look"\n', encoding="utf-8")
    monkeypatch.setattr(slots, "links", lambda name: name in {"slots", "turns"})
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    monkeypatch.setattr(targets, "_execve", lambda command, argv, env: None)
    here = os.getcwd()
    try:
        api.launch(LaunchRequest(cwd=str(work), request_id="p1", session_id=PARENT_SID,
                                 actor="ann", children=("probe",)))
    finally:
        os.chdir(here)
    recorded = store.get(conn, "p1")
    assert recorded is not None and recorded.values["children"][0]["preset"] == "probe"
    out = listen_children.prompt(prompt())
    assert len(out) == 1 and out[0].child == "probe"
    [job] = started["jobs"]
    assert job.child == recorded.values["children"][0]


def test_a_prompt_not_the_persons_fires_only_own_and_deliveries(conn, started):
    parent(conn, kids=[child("own"), child("all", trigger_prompts="own-and-deliveries")])
    out = listen_children.prompt(prompt(own=False, delivery_by="comms",
                                        delivery_senders=("someone@acme",)))
    assert [f.child for f in out] == ["all"]
    assert listen_children.prompt(prompt(own=False)) is None


def test_a_delivery_from_the_launchs_own_children_fires_nothing(conn, started):
    parent(conn, kids=[child("all", trigger_prompts="own-and-deliveries")])
    mine = prompt(own=False, delivery_by="comms", delivery_senders=("builder-all@acme",))
    assert listen_children.prompt(mine) is None
    mixed = prompt(own=False, delivery_by="comms",
                   delivery_senders=("builder-all@acme", "someone@acme"))
    assert [f.child for f in listen_children.prompt(mixed)] == ["all"]


def test_a_reason_at_the_trigger_is_told_once_without_starting_a_firing(conn, started):
    parent(conn, kids=[child("sub")], identity=None)
    out = listen_children.prompt(prompt())
    line = "[child sub not started: the session has no comms name for its report to reach]"
    assert out == [line] and started["jobs"] == []
    assert listen_children.prompt(prompt()) is None and started["jobs"] == []


def test_a_changed_trigger_reason_is_told_once_and_a_cleared_reason_fires(
        conn, started, monkeypatch):
    parent(conn, kids=[child("sub")])
    reasons = iter(["first reason", "first reason", "second reason", None])
    monkeypatch.setattr(listen_children, "trigger_problem", lambda child, row: next(reasons))
    assert listen_children.prompt(prompt()) == ["[child sub not started: first reason]"]
    assert listen_children.prompt(prompt()) is None
    assert listen_children.prompt(prompt()) == ["[child sub not started: second reason]"]
    fired = listen_children.prompt(prompt())
    assert len(fired) == 1 and fired[0].child == "sub" and len(started["jobs"]) == 1


@pytest.mark.parametrize("slots_installed, slots_run", [(True, False), (False, True)])
def test_a_slot_or_headless_child_fires_headless_where_no_slot_can_be_made(
        conn, started, monkeypatch, slots_installed, slots_run):
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "CONDITIONS", {
        **catalog.CONDITIONS,
        "slots-here": lambda harness: None if slots_run else "no tmux here"})
    monkeypatch.setattr(slots, "links", lambda name: name != "slots" or slots_installed)
    parent(conn, kids=[child("both", target=["slot", "headless"]),
                       child("only", target=["slot"])])
    out = listen_children.prompt(prompt())
    [fired] = [f for f in out if isinstance(f, turns.Fired)]
    [line] = [f for f in out if isinstance(f, str)]
    assert fired.child == "both" and [j.name for j in started["jobs"]] == ["both"]
    assert line.startswith("[child only not started: no slot can be made here: ")


def test_the_start_names_each_child_that_starts_only_when_asked(conn):
    parent(conn, kids=[child("sub"), child("helper", trigger="none", hold="none"),
                       child("notes", trigger="none", hold="none", report={"to": "none"})])
    said = listen_children.start(Event("start", "claude", PARENT_SID,
                                       {listeners.REQUEST_ENV: "p1"}))
    assert said == (
        'child helper: `moxi launcher child helper "<text>"` starts it, the text as its '
        "prompt, and it sends you its report. It starts only when asked; each start "
        "spends tokens.\n"
        'child notes: `moxi launcher child notes "<text>"` starts it, the text as its '
        "prompt. It starts only when asked; each start spends tokens.")


def test_the_start_says_nothing_with_no_child_that_waits_to_be_asked(conn):
    parent(conn, kids=[child("sub")])
    assert listen_children.start(Event("start", "claude", PARENT_SID,
                                       {listeners.REQUEST_ENV: "p1"})) is None
    assert listen_children.start(Event("start", "claude", PARENT_SID, {})) is None


def test_a_prompt_of_no_launch_fires_nothing(conn, started):
    assert listen_children.prompt(prompt(request_id="nope")) is None
    assert started["jobs"] == []


# -- the ending rows ----------------------------------------------------------------------


@pytest.fixture
def alive(monkeypatch):
    monkeypatch.setattr(live, "alive", lambda row: True)


def test_a_childs_turn_ends_an_until_report_child(conn, started):
    child_launch(conn, "c1")
    child_launch(conn, "c2", lifetime="with-parent", session_id="other-sid")
    parent(conn)
    for rid in ("c1", "c2", "p1"):
        listen_children.turn(Event("turn", "claude", CHILD_SID,
                                   {listeners.REQUEST_ENV: rid}))
    assert started["ends"] == ["c1"]


def test_a_caller_child_with_no_parent_ends_with_its_turn_through_end_child(
        conn, started, monkeypatch):
    child_launch(conn, "c1", parent_sid=None)
    child_launch(conn, "c2", parent_sid=None, lifetime="with-parent", session_id="other")
    for rid in ("c1", "c2"):
        listen_children.turn(Event("turn", "claude", CHILD_SID,
                                   {listeners.REQUEST_ENV: rid}))
    assert started["ends"] == ["c1"]
    ended = []
    monkeypatch.setattr(firing, "end_child", lambda row: ended.append(row.request_id))
    assert firing.end("c1") == 0 and ended == ["c1"]


@pytest.mark.parametrize("held", [True, False, None])
def test_a_turn_with_its_report_held_starts_an_end_bounded_by_the_report_grace(
        conn, monkeypatch, held):
    parent(conn, kids=[child("sub", report_grace_s=7), child("other", report_grace_s=90)])
    child_launch(conn, "c1")
    seen = []
    monkeypatch.setattr(firing, "start_end",
                        lambda row, env=None, report_deadline=None:
                        seen.append((row.request_id, report_deadline)))
    before = time.time()
    listen_children.turn(Event("turn", "claude", CHILD_SID, {listeners.REQUEST_ENV: "c1"},
                               report_held=held))
    after = time.time()
    [(rid, deadline)] = seen
    assert rid == "c1"
    if held:
        assert before + 7 <= deadline <= after + 7
    else:
        assert deadline is None


def test_a_held_reports_grace_is_the_default_when_the_parent_lists_no_such_child(
        conn, monkeypatch):
    parent(conn)
    child_launch(conn, "c1")
    seen = []
    monkeypatch.setattr(firing, "start_end",
                        lambda row, env=None, report_deadline=None: seen.append(
                            report_deadline))
    before = time.time()
    listen_children.turn(Event("turn", "claude", CHILD_SID, {listeners.REQUEST_ENV: "c1"},
                               report_held=True))
    grace = children.KEYS["report_grace_s"].default
    assert before + grace <= seen[0] <= time.time() + grace


def test_a_held_reports_end_starts_with_the_default_grace_when_the_parent_read_fails(
        conn, monkeypatch, caplog):
    parent(conn, kids=[child("sub", report_grace_s=7)])
    child_launch(conn, "c1")
    seen = []
    monkeypatch.setattr(firing, "start_end",
                        lambda row, env=None, report_deadline=None: seen.append(
                            (row.request_id, report_deadline)))

    def broken(conn, request_id):
        raise RuntimeError("store unreadable")

    monkeypatch.setattr(store, "resolve", broken)
    before = time.time()
    listen_children.turn(Event("turn", "claude", CHILD_SID, {listeners.REQUEST_ENV: "c1"},
                               report_held=True))
    grace = children.KEYS["report_grace_s"].default
    [(rid, deadline)] = seen
    assert rid == "c1"
    assert before + grace <= deadline <= time.time() + grace
    assert "child.grace-unread launch=c1" in caplog.text


def _end_held(conn, monkeypatch, fake, *, deadline=7.0, request_id="c1"):
    """Run the detached end of child `request_id` in place, with a report deadline on a
    clock that starts at 0: the times `end_child` was called at."""
    clock = Clock()
    ended = []
    monkeypatch.setattr(firing, "end_child",
                        lambda row: ended.append((row.request_id, clock.now)))
    assert firing.end(request_id, report_deadline=deadline, turns=fake, clock=clock,
                      sleep=clock.sleep) == 0
    return ended


def test_the_end_of_a_held_report_waits_until_the_parents_invocation_ends(
        conn, monkeypatch):
    child_launch(conn, "c1")
    fake = FakeTurns()
    fake.states = [{"state": "open", "end": None}, {"state": "open", "end": None},
                   {"state": "in-flight", "end": None}, {"state": "ended", "end": "passed"}]
    assert _end_held(conn, monkeypatch, fake) == [("c1", 1.5)]
    assert fake.calls == [("state", "inv-1")] * 4


def test_the_end_of_a_held_report_ends_the_child_once_its_grace_is_over(
        conn, monkeypatch):
    child_launch(conn, "c1")
    fake = FakeTurns()
    fake.states = [{"state": "open", "end": None}] * 100
    assert _end_held(conn, monkeypatch, fake) == [("c1", 7.0)]
    assert len(fake.calls) == 15


@pytest.mark.parametrize("how", ["unknown", "gone"])
def test_the_end_of_a_held_report_ends_at_once_when_the_parent_holds_no_invocation(
        conn, monkeypatch, how):
    child_launch(conn, "c1")
    fake = FakeTurns(gone=how == "gone")
    fake.states = [{"state": "unknown", "end": None}]
    assert _end_held(conn, monkeypatch, fake) == [("c1", 0.0)]


def test_the_end_of_a_child_with_no_report_deadline_asks_nothing(conn, monkeypatch):
    child_launch(conn, "c1")
    fake = FakeTurns()
    fake.states = [{"state": "open", "end": None}] * 100
    assert _end_held(conn, monkeypatch, fake, deadline=None) == [("c1", 0.0)]
    assert fake.calls == []


def test_the_report_deadline_reaches_the_detached_end(conn, monkeypatch):
    row = child_launch(conn, "c1")
    spawned = []
    firing.start_end(row, env=dict(os.environ), report_deadline=1234.5,
                     spawn=lambda argv, **kw: spawned.append(list(argv)))
    assert spawned[0][-4:] == ["end-child", "c1", "--report-deadline", "1234.5"]
    firing.start_end(row, env=dict(os.environ),
                     spawn=lambda argv, **kw: spawned.append(list(argv)))
    assert spawned[1][-2:] == ["end-child", "c1"]
    got = []
    monkeypatch.setattr(firing, "end", lambda rid, *, report_deadline=None:
                        got.append((rid, report_deadline)) or 0)
    assert cli.main(["end-child", "c1", "--report-deadline", "1234.5"]) == 0
    assert cli.main(["end-child", "c1"]) == 0
    assert got == [("c1", 1234.5), ("c1", None)]


def test_an_invocation_end_ends_its_until_report_child(conn, started, alive):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1")
    child_launch(conn, "c2", invocation="inv-2", session_id="other-sid")
    listen_children.invocation(Event("invocation", "claude", PARENT_SID,
                                     {listeners.REQUEST_ENV: "p1"}, invocation="inv-2",
                                     child="sub", end="capped"))
    assert started["ends"] == ["c2"]


def test_a_parents_end_ends_each_child_still_running(conn, started, monkeypatch):
    parent(conn)
    child_launch(conn, "c1")
    child_launch(conn, "c2", session_id="other-sid", invocation="inv-2")
    child_launch(conn, "c3", session_id="third-sid", parent_sid="someone-else")
    monkeypatch.setattr(live, "alive", lambda row: row.request_id != "c2")
    listen_children.gone(Event("gone", "claude", PARENT_SID, {listeners.REQUEST_ENV: "p1"},
                               reason="exit"))
    assert started["ends"] == ["c1"]


def _run_ends_in_place(monkeypatch):
    ended = []

    class Comms:
        def revoke_grant(self, grant):
            pass

    def exit_session(sid, *, mode):
        ended.append((sid, mode))
        return type("R", (), {"data": {"outcome": "exited"}})()

    monkeypatch.setattr(
        firing, "start_end",
        lambda row, env=None, report_deadline=None: firing.end_child(
            row, turns=FakeTurns(), comms=Comms(), exit_session=exit_session))
    return ended


def test_a_cap_ends_its_mid_turn_child_without_waiting_for_quiet(conn, monkeypatch, alive):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1")
    ended = _run_ends_in_place(monkeypatch)
    listen_children.invocation(Event("invocation", "claude", PARENT_SID,
                                     {listeners.REQUEST_ENV: "p1"}, invocation="inv-1",
                                     child="sub", end="capped"))
    assert ended == [(CHILD_SID, "child")]


def test_a_parents_end_ends_its_mid_turn_child_without_waiting_for_quiet(
        conn, monkeypatch, alive):
    parent(conn)
    child_launch(conn, "c1")
    ended = _run_ends_in_place(monkeypatch)
    listen_children.gone(Event("gone", "claude", PARENT_SID,
                               {listeners.REQUEST_ENV: "p1"}, reason="exit"))
    assert ended == [(CHILD_SID, "child")]


# -- the firing process -------------------------------------------------------------------


class FakeSession:
    def __init__(self, turns):
        self.turns = turns

    def report_ended(self, invocation, end, reason=None, *, by=None):
        self.turns.calls.append(("ended", invocation, end, reason))
        return self.turns.answer(invocation)

    def launched(self, invocation, launch, *, session_id=None):
        self.turns.calls.append(("launched", invocation, launch, session_id))
        return self.turns.answer(invocation)

    def deliver(self, text, *, by=None, invocation=None):
        self.turns.calls.append(("deliver", text, invocation, by))
        if self.turns.refuse_deliver:
            raise RuntimeError(self.turns.refuse_deliver)
        if invocation is not None and not self.turns.owes_report:
            raise ValueError("invocation is a reporting child's later brief, and this "
                             "session owes no report")
        return SimpleNamespace(id="d-1")

    def steer(self, text, *, by=None):
        self.turns.calls.append(("steer", text, by))
        return self.turns.steer_result or SimpleNamespace(id="s-1")

    def invocation(self, invocation):
        self.turns.calls.append(("state", invocation))
        return self.turns.states.pop(0) if self.turns.states else {"state": "ended",
                                                                   "end": "superseded"}

    def close(self):
        pass


class FakeTurns:
    REPORT_ENV = REPORT_ENV
    Duty = turns.Duty

    def __init__(self, *, gone=False, unknown=0, state="open"):
        self.calls: list = []
        self.gone = gone
        self.unknown = unknown
        self.state = state
        self.states: list = []
        self.unreachable: set = set()
        self.refuse_deliver: str | None = None
        self.steer_result = None
        #: Whether the child's endpoint owes a report: turns refuses an invocation on a
        #: delivery to a session that owes none.
        self.owes_report = True

    def find(self, *, session_id):
        return None if self.gone or session_id in self.unreachable else FakeSession(self)

    def answer(self, invocation):
        if self.unknown:
            self.unknown -= 1
            return {"taken": False, "state": "unknown", "end": None}
        return {"taken": self.state == "open", "state": self.state, "end": None}


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


#: The brief `look` with the job's fire text below it.
LOOK = f"look\n\n{children.FIRE_HEADING}\nfix the bug"


def job(invocation="inv-9", **over):
    base = dict(invocation=invocation, parent=PARENT_SID, parent_request="p1",
                harness="claude", cwd="/work", prompt="fix the bug", child=child("sub"),
                launch_s=30.0, flight_s=10.0)
    base.update(over)
    return firing.Job(**base)


def run(turns, the_job, **kw):
    clock = Clock()
    firing.write_job(the_job)
    code = firing.fire(the_job.invocation, turns=turns, clock=clock, sleep=clock.sleep, **kw)
    assert not firing.job_path(the_job.invocation).exists()
    return code


def test_the_firing_launches_and_tells_launched_and_its_fork_hears_of_asks(conn):
    parent(conn)
    turns = FakeTurns()
    seen = []

    def launch(the_job, brief):
        seen.append(brief)
        return firing.Launched("c9", CHILD_SID)

    assert run(turns, job(), launch=launch, ending=lambda row: "x") == 0
    assert seen == [f"{LOOK}\n\n{feed.ASK_NOTICE}"]
    assert turns.calls == [("launched", "inv-9", "c9", CHILD_SID)]


def test_an_unmeasured_pi_fork_warns_in_its_log_and_parent_turn(conn, caplog):
    parent(conn, harness="pi")
    turns = FakeTurns()
    warning = "[child sub: a Pi fork's cache read on google-generative-ai was never measured]"

    def launch(_job, _brief):
        return firing.Launched("c9", CHILD_SID, warning)

    assert run(turns, job(harness="pi"), launch=launch, ending=lambda row: "x") == 0
    assert turns.calls == [
        ("launched", "inv-9", "c9", CHILD_SID),
        ("steer", warning, firing.BY),
    ]
    assert warning in caplog.text


def test_an_unmeasured_pi_forks_warning_is_delivered_when_the_parent_is_idle(conn):
    parent(conn, harness="pi")
    turns = FakeTurns()
    turns.steer_result = SimpleNamespace(
        id="s-1", wait_started=lambda _timeout_s: SimpleNamespace(
            KIND="refused", reason="idle"))
    warning = "[child sub: a Pi fork's cache read on google-generative-ai was never measured]"

    assert run(turns, job(harness="pi"), launch=lambda _job, _brief: firing.Launched(
        "c9", CHILD_SID, warning), ending=lambda row: "x") == 0
    assert turns.calls == [
        ("launched", "inv-9", "c9", CHILD_SID),
        ("steer", warning, firing.BY),
        ("deliver", warning, None, firing.BY),
    ]


def test_a_child_refused_at_launch_ends_the_firing_launch_failed(conn):
    parent(conn)
    turns = FakeTurns()
    refused = children.ChildRefused(
        "child-needs", "sub",
        "a Pi fork on openai-responses is known or likely not to read its "
        "parent's prompt cache",
        "use a provider whose Pi forks read the parent's prompt cache")

    def launch(the_job, brief):
        raise refused

    assert run(turns, job(harness="pi"), launch=launch,
               ending=lambda row: "x") == 0
    assert turns.calls == [("ended", "inv-9", "launch-failed", str(refused))]


def test_a_grant_comms_refuses_ends_the_firing_launch_failed(conn, monkeypatch):
    parent(conn)
    comms = FakeComms(refuse="builder-sub@acme can't be granted: a binding holds it")
    monkeypatch.setattr(firing, "_comms", lambda given: comms)
    turns = FakeTurns()
    assert run(turns, job()) == 0
    [call] = turns.calls
    assert call == ("ended", "inv-9", "launch-failed",
                    "builder-sub@acme can't be granted: a binding holds it")
    assert comms.calls == [("grant", "builder@acme", "sub", comms.calls[0][3], 30.0)]


def test_a_declining_builder_ends_declined(conn, monkeypatch):
    parent(conn)
    monkeypatch.setattr(children, "build_brief",
                        lambda c, f: children.Brief(children.DECLINED))
    turns = FakeTurns()
    run(turns, job())
    assert turns.calls == [("ended", "inv-9", "declined", None)]


def test_a_failure_at_the_trigger_is_told_and_nothing_launches(conn):
    turns = FakeTurns()
    run(turns, job(failed="no slot"), launch=lambda j, b: pytest.fail("launched"))
    assert turns.calls == [("ended", "inv-9", "launch-failed", "no slot")]


def test_a_word_answered_unknown_is_asked_again_until_registered(conn):
    parent(conn)
    turns = FakeTurns(unknown=3)
    run(turns, job(failed="no slot"))
    assert [c[0] for c in turns.calls] == ["ended"] * 4


def test_a_parent_gone_launches_nothing(conn):
    turns = FakeTurns(gone=True)
    run(turns, job(), launch=lambda j, b: pytest.fail("launched"))
    assert turns.calls == []


def test_a_launch_whose_invocation_ended_is_ended(conn):
    parent(conn)
    child_launch(conn, "c9", invocation="inv-9")
    turns = FakeTurns(state="ended")
    ended = []
    run(turns, job(), launch=lambda j, b: firing.Launched("c9", CHILD_SID),
        ending=lambda row: ended.append(row.request_id))
    assert ended == ["c9"]


def test_an_earlier_child_in_flight_is_waited_out_then_ended(conn, monkeypatch):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1")
    order = []
    monkeypatch.setattr(live, "alive", lambda row: ("end", row.request_id) not in order)
    turns = FakeTurns()
    turns.states = [{"state": "in-flight", "end": None}] * 2
    run(turns, job(), launch=lambda j, b: order.append("launch") or firing.Launched("c9"),
        ending=lambda row: order.append(("end", row.request_id)))
    assert [c for c in turns.calls if c[0] == "state"] == [("state", "inv-1")] * 3
    assert order == [("end", "c1"), "launch"]


def test_a_firing_launches_nothing_beside_an_earlier_child_that_still_runs(
        conn, monkeypatch):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1")
    monkeypatch.setattr(live, "alive", lambda row: True)
    turns = FakeTurns()
    run(turns, job(), launch=lambda j, b: pytest.fail("launched beside it"),
        ending=lambda row: "not-exited")
    assert turns.calls[-1] == ("ended", "inv-9", "launch-failed",
                               "the earlier sub child (launch c1) could not be ended")



def feed_job(invocation="inv-9", **over):
    return job(invocation, child=child("sub", refire="feed", hold="none", **over))


@pytest.fixture
def two_part_brief(monkeypatch):
    """A builder that gives its brief in two parts when the facts allow it, and the
    feed's brief appends, recorded."""
    from moxi_launcher import feed

    seen = {"facts": [], "appended": [], "later_runs": 0}

    def later():
        seen["later_runs"] += 1
        return "the hits"

    def build(child_obj, facts):
        seen["facts"].append(facts)
        if facts.later_ok:
            return children.Brief(children.BUILT, LOOK, later=later)
        return children.Brief(children.BUILT, LOOK)

    def append_brief(parent_sid, parent_request, name, invocation, text, *, env=None):
        seen["appended"].append((parent_sid, parent_request, name, invocation, text))
        return True

    monkeypatch.setattr(children, "build_brief", build)
    monkeypatch.setattr(feed, "append_brief", append_brief)
    return seen


def test_a_feed_child_starts_on_the_first_text_and_gets_the_rest_through_its_feed(
        conn, two_part_brief):
    from moxi_launcher import feed

    parent(conn)
    turns = FakeTurns()
    order = []

    def launch(the_job, brief):
        order.append(("launch", brief))
        return firing.Launched("c9", CHILD_SID)

    run(turns, feed_job(), launch=launch, ending=lambda row: "x")
    assert [f.later_ok for f in two_part_brief["facts"]] == [True]
    assert order == [("launch", f"{LOOK}\n\n{feed.FEED_NOTICE}")]
    assert turns.calls == [("launched", "inv-9", "c9", CHILD_SID)]
    assert two_part_brief["appended"] == [(PARENT_SID, "p1", "sub", "inv-9", "the hits")]


def test_a_feed_childs_first_text_holds_its_brief_add_and_the_rest_does_not(
        conn, monkeypatch):
    from moxi_launcher import feed

    appended = []

    def build(facts):
        return ("Recall it.", lambda: "the hits") if facts.later_ok else None

    entry = SimpleNamespace(name="memory.recall", module="memory", target="x:y",
                            load=lambda: build)
    monkeypatch.setattr(children, "_brief_entries", lambda entries: [entry])
    monkeypatch.setattr(feed, "append_brief",
                        lambda *args, env=None: appended.append(args[-1]) or True)
    parent(conn)
    launched = []

    def launch(the_job, brief):
        launched.append(brief)
        return firing.Launched("c9", CHILD_SID)

    run(FakeTurns(), feed_job(brief="", brief_from="memory.recall",
                              brief_add="Check every claim."),
        launch=launch, ending=lambda row: "x")
    assert launched == [f"Recall it.\n\nCheck every claim.\n\n{children.FIRE_HEADING}\n"
                        f"fix the bug\n\n{feed.FEED_NOTICE}"]
    assert appended == ["the hits"]


@pytest.mark.parametrize("state, unknown", [("ended", 0), ("open", 10_000)])
def test_a_feed_child_the_parent_did_not_take_gets_no_rest(conn, two_part_brief,
                                                           state, unknown):
    parent(conn)
    child_launch(conn, "c9", invocation="inv-9")
    turns = FakeTurns(state=state, unknown=unknown)
    ended = []
    run(turns, feed_job(), launch=lambda j, b: firing.Launched("c9", CHILD_SID),
        ending=lambda row: ended.append(row.request_id))
    assert ended == ["c9"]
    assert two_part_brief["later_runs"] == 0 and two_part_brief["appended"] == []


@pytest.mark.parametrize("over", [{"refire": "replace"}, {"lifetime": "with-parent"}])
def test_a_child_that_takes_nothing_through_a_feed_waits_for_its_whole_brief(
        conn, two_part_brief, over):
    parent(conn)
    turns = FakeTurns()
    the_job = job(child=child("sub", **{"refire": "feed", **over}))
    run(turns, the_job, launch=lambda j, b: firing.Launched("c9", CHILD_SID),
        ending=lambda row: "x")
    assert [f.later_ok for f in two_part_brief["facts"]] == [False]
    assert two_part_brief["appended"] == []


def test_a_failed_rest_sends_the_nothing_line(conn, monkeypatch, two_part_brief):
    parent(conn)

    def broken():
        raise RuntimeError("index locked")

    monkeypatch.setattr(children, "build_brief", lambda child_obj, facts: children.Brief(
        children.BUILT, LOOK, later=broken))
    run(FakeTurns(), feed_job(), launch=lambda j, b: firing.Launched("c9", CHILD_SID),
        ending=lambda row: "x")
    assert two_part_brief["appended"] == [
        (PARENT_SID, "p1", "sub", "inv-9", children.LATER_NOTHING)]

# -- a child that lives with its parent ---------------------------------------------------


def later_job(invocation="inv-9", **over):
    return job(invocation, child=child("sub", lifetime="with-parent", **over))


def test_a_running_with_parent_child_takes_the_later_brief_as_its_next_turn(
        conn, monkeypatch):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1", lifetime="with-parent")
    monkeypatch.setattr(live, "alive", lambda row: True)
    turns = FakeTurns()
    run(turns, later_job(), launch=lambda j, b: pytest.fail("launched beside it"),
        ending=lambda row: pytest.fail("ended it"))
    assert turns.calls == [("deliver", LOOK, "inv-9", "launcher"),
                           ("launched", "inv-9", "c1", CHILD_SID)]


@pytest.mark.parametrize("told", [{"parent_instructions": "Ask sub."},
                                  {"parent_reminder": "Recall is sub's: ask it."},
                                  {"fork_notice": "You are sub. Do it yourself."}])
def test_a_running_fork_its_parent_is_told_about_gets_no_line_on_a_later_turn(
        conn, monkeypatch, told):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1", lifetime="with-parent")
    monkeypatch.setattr(live, "alive", lambda row: True)
    turns = FakeTurns()
    run(turns, later_job(start="fork", **told),
        launch=lambda j, b: pytest.fail("launched beside it"),
        ending=lambda row: pytest.fail("ended it"))
    assert turns.calls == [("deliver", LOOK, "inv-9", "launcher"),
                           ("launched", "inv-9", "c1", CHILD_SID)]


def test_a_with_parent_child_that_reports_to_no_one_takes_each_later_brief_as_a_turn(
        conn, monkeypatch):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1", lifetime="with-parent")
    monkeypatch.setattr(live, "alive", lambda row: True)
    turns = FakeTurns()
    turns.owes_report = False
    for invocation in ("inv-8", "inv-9"):
        run(turns, later_job(invocation=invocation, hold="none", report={"to": "none"}),
            launch=lambda j, b: pytest.fail("launched beside it"),
            ending=lambda row: pytest.fail("ended it"))
    headed = f"Brief from launcher, launched by launcher\n\n{LOOK}"
    assert turns.calls == [("deliver", headed, None, "launcher"),
                           ("launched", "inv-8", "c1", CHILD_SID),
                           ("deliver", headed, None, "launcher"),
                           ("launched", "inv-9", "c1", CHILD_SID)]


def test_a_fresh_with_parent_childs_later_brief_carries_its_context(conn, monkeypatch):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1", lifetime="with-parent")
    monkeypatch.setattr(live, "alive", lambda row: True)
    turns = FakeTurns()
    run(turns, later_job(start="fresh", context="prompt"),
        launch=lambda j, b: pytest.fail("launched"))
    [deliver] = [c for c in turns.calls if c[0] == "deliver"]
    assert deliver[1] == ("Context from the session that started you:\nfix the bug\n\n"
                          "look")


def test_a_later_brief_the_child_refuses_ends_launch_failed(conn, monkeypatch):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1", lifetime="with-parent")
    monkeypatch.setattr(live, "alive", lambda row: True)
    turns = FakeTurns()
    turns.refuse_deliver = "invalid params"
    run(turns, later_job(), launch=lambda j, b: pytest.fail("launched"),
        ending=lambda row: pytest.fail("ended it"))
    assert turns.calls[-1] == ("ended", "inv-9", "launch-failed",
                               "the running sub child refused its next brief: invalid "
                               "params")


def test_a_with_parent_child_that_cant_be_reached_is_ended_and_a_new_one_launched(
        conn, monkeypatch):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1", lifetime="with-parent")
    order = []
    monkeypatch.setattr(live, "alive", lambda row: ("end", row.request_id) not in order)
    turns = FakeTurns()
    turns.unreachable = {CHILD_SID}
    run(turns, later_job(), launch=lambda j, b: order.append("launch")
        or firing.Launched("c9", "new-sid"),
        ending=lambda row: order.append(("end", row.request_id)))
    assert order == [("end", "c1"), "launch"]
    assert turns.calls[-1] == ("launched", "inv-9", "c9", "new-sid")


def test_a_with_parent_childs_first_firing_launches_it(conn):
    parent(conn)
    turns = FakeTurns()
    run(turns, later_job(), launch=lambda j, b: firing.Launched("c9", CHILD_SID))
    assert turns.calls == [("launched", "inv-9", "c9", CHILD_SID)]


# -- a child still in its turn ------------------------------------------------------------


@pytest.fixture
def stuck(conn):
    """A child launch whose turn never ends: a sleeping process stands in for it, its pid
    and start time recorded on the row and its endpoint claimed. Returns the row and the
    process; every process is killed at the end."""
    made = []

    def make(request_id="c1", **over):
        options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                   if sys.platform == "win32" else {"start_new_session": True})
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                   **options)
        made.append(process)
        child_launch(conn, request_id, **over)
        ident = proc.identity(process.pid)
        store.set_facts(conn, request_id, pid=process.pid, pid_started=ident.started)
        conn.execute("UPDATE launches SET endpoint = ? WHERE request_id = ?",
                     (f"{process.pid}@{ident.started}", request_id))
        conn.commit()
        return store.get(conn, request_id), process

    yield make
    for process in made:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=PROC_WAIT_S)


class Asked:
    """`exit_session` for a child mid-turn: each ask answers the next of `answers`, the
    last again once they run out; `then`, when given, runs at the answer it names."""

    def __init__(self, answers, then=None):
        self.answers, self.then = list(answers), then or {}
        self.calls: list = []

    def __call__(self, sid, *, mode):
        self.calls.append((sid, mode))
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if answer in self.then:
            self.then[answer]()
        return SimpleNamespace(data={"outcome": answer})


def _ends_in_place(monkeypatch, asked, *, grace_s=15.0):
    """The rows' detached ends, run in place through `end_child` with `asked` for the
    exit and a clock that moves only when it sleeps. Returns the clock and the
    outcomes."""
    clock, outcomes = Clock(), []
    monkeypatch.setattr(
        firing, "start_end",
        lambda row, env=None, report_deadline=None: outcomes.append(firing.end_child(
            row, turns=FakeTurns(), comms=FakeComms(), exit_session=asked,
            grace_s=grace_s, clock=clock, sleep=clock.sleep)))
    return clock, outcomes


def _ended(process):
    process.wait(timeout=PROC_WAIT_S)
    return True


def test_a_cap_forces_out_a_child_still_in_its_turn_once_its_grace_is_over(
        conn, monkeypatch, stuck):
    parent(conn)
    _, process = stuck("c1", invocation="inv-1")
    asked = Asked(["held"])
    clock, outcomes = _ends_in_place(monkeypatch, asked)
    listen_children.invocation(Event("invocation", "claude", PARENT_SID,
                                     {listeners.REQUEST_ENV: "p1"}, invocation="inv-1",
                                     child="sub", end="capped"))
    assert outcomes == ["forced"] and _ended(process)
    assert clock.now == 15.0 and len(asked.calls) == 1 + 15.0 / firing.HELD_STEP_S
    [ended] = store.exits_log(conn)
    assert ended.request_id == "c1" and ended.verdict == "exited"


def test_a_parents_end_forces_out_a_child_still_in_its_turn_once_its_grace_is_over(
        conn, monkeypatch, stuck):
    parent(conn)
    _, process = stuck("c1")
    asked = Asked(["held"])
    clock, outcomes = _ends_in_place(monkeypatch, asked)
    listen_children.gone(Event("gone", "claude", PARENT_SID,
                               {listeners.REQUEST_ENV: "p1"}, reason="exit"))
    assert outcomes == ["forced"] and _ended(process) and clock.now == 15.0


def test_the_crashed_parent_sweep_forces_out_a_child_still_in_its_turn(
        conn, monkeypatch, stuck):
    parent(conn)
    conn.execute("UPDATE launches SET endpoint = '100@1' WHERE request_id = 'p1'")
    conn.commit()
    _, process = stuck("c1")
    monkeypatch.setattr(store, "endpoint_gone", lambda endpoint: endpoint == "100@1")
    clock, outcomes = _ends_in_place(monkeypatch, Asked(["held"]))
    [(row, said)] = firing.end_orphaned_children(conn)
    assert row.request_id == "c1" and said == "started"
    assert outcomes == ["forced"] and _ended(process) and clock.now == 15.0


def test_only_the_live_orphans_rows_are_read_whole(conn, monkeypatch):
    import psutil

    parent(conn)
    conn.execute("UPDATE launches SET endpoint = '100@1' WHERE request_id = 'p1'")
    me = proc.identity(os.getpid())
    top = max(psutil.pids())
    for n in range(50):
        child_launch(conn, f"ended-{n}", session_id=f"ended-sid-{n}")
        store.set_state(conn, f"ended-{n}", "started", pid=top + 1000 + 4 * n,
                        pid_started=1.0)
    child_launch(conn, "c-live")
    store.set_state(conn, "c-live", "started", pid=me.pid, pid_started=me.started)
    child_launch(conn, "c-kept", parent_sid="no-such-parent", session_id="kept-sid")
    store.set_state(conn, "c-kept", "started", pid=me.pid, pid_started=me.started)
    store.insert(conn, request_id="plain", by="someone", harness="claude", target="slot",
                 cwd="/work", values={}, argv=["claude"], env={}, posture="operator",
                 session_id="plain-sid")
    store.set_state(conn, "plain", "started", pid=me.pid, pid_started=me.started)
    monkeypatch.setattr(store, "endpoint_gone", lambda endpoint: endpoint == "100@1")
    made: list[str] = []
    real = store._row

    def counted(cursor, values, **extra):
        row = real(cursor, values, **extra)
        if row is not None:
            made.append(row.request_id)
        return row

    monkeypatch.setattr(store, "_row", counted)
    found = firing.orphaned_children(conn)
    assert [row.request_id for row in found] == ["c-kept", "c-live"]
    assert found == [store.get(conn, "c-kept"), store.get(conn, "c-live")]
    # Beside the orphans' own rows, only the parent `store.resolve` finds is read whole.
    assert set(made) <= {"c-kept", "c-live", "p1"}


def test_a_refire_forces_out_the_earlier_child_before_it_launches(conn, monkeypatch, stuck):
    from moxi.paths import Layout

    from moxi_launcher import exits

    path = Layout("launcher").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[child]\nend_grace_s = 1\n", encoding="utf-8")
    assert firing.end_grace_s() == 1.0
    monkeypatch.setattr(firing, "HELD_STEP_S", 0.1)
    monkeypatch.setattr(firing, "_comms", lambda given: FakeComms())
    asked = Asked(["held"])
    monkeypatch.setattr(exits, "exit_session", asked)
    parent(conn)
    _, process = stuck("c1", invocation="inv-1")
    ident = proc.identity(process.pid)
    seen = []

    def launch(the_job, brief):
        seen.append(proc.alive(ident))
        return firing.Launched("c9", CHILD_SID)

    run(FakeTurns(), job(), launch=launch)
    assert seen == [False] and len(asked.calls) > 1


def test_a_child_whose_turn_ends_within_its_grace_exits_clean(conn, monkeypatch, stuck):
    from moxi_launcher import exits

    row, process = stuck("c1")
    asked = Asked(["held", "held", "exited"], then={"exited": process.terminate})
    monkeypatch.setattr(exits, "end_process_tree", lambda *a, **kw: pytest.fail("forced"))
    clock = Clock()
    assert firing.end_child(row, turns=FakeTurns(), comms=FakeComms(), exit_session=asked,
                            grace_s=15.0, clock=clock, sleep=clock.sleep) == "exited"
    assert len(asked.calls) == 3 and clock.now == 2 * firing.HELD_STEP_S
    assert _ended(process)


# -- launching a child ---------------------------------------------------------------------


class FakeComms:
    """comms' granted senders, recorded: `refuse` makes the grant raise."""

    def __init__(self, refuse=None):
        self.refuse = refuse
        self.calls: list = []

    def grant_sender(self, recipient, word, launch, *, unclaimed_s):
        self.calls.append(("grant", recipient, word, launch, unclaimed_s))
        if self.refuse:
            raise ValueError(self.refuse)
        return "g-new"

    def revoke_grant(self, grant):
        self.calls.append(("revoke", grant))


class Started:
    """`fork.start`, recorded: answers a launch `outcome`, or raises `error`."""

    def __init__(self, exit_code=0, error=None, reason=None, pid=None):
        self.exit_code, self.error, self.reason, self.pid = exit_code, error, reason, pid
        self.calls: list = []

    def __call__(self, session_id, **kw):
        self.calls.append((session_id, kw))
        if self.error is not None:
            raise self.error
        result = type("Result", (), {"exit_code": self.exit_code,
                                     "request_id": kw["request_id"],
                                     "session_id": CHILD_SID, "reason": self.reason,
                                     "pid": self.pid,
                                     "line": "launch failed"})()
        return result, session_id


def named_parent(conn):
    return store.insert(conn, request_id="p1", by="someone", harness="claude",
                        target="slot", cwd="/work",
                        values={"mode": "interactive", "name": "lead", "children": []},
                        argv=["claude"], env={listeners.REQUEST_ENV: "p1"},
                        posture="operator", session_id=PARENT_SID,
                        identity="builder@acme").row


def pi_parent_text(*, api: str | None = None) -> str:
    """A complete Pi parent file with one prompt and, when named, one request."""
    header = {"type": "session", "version": 3, "id": PARENT_SID,
              "timestamp": "2026-12-17T00:00:00.000Z", "cwd": "/work"}
    user = {"type": "message", "id": "u1", "parentId": None,
            "timestamp": "2026-12-17T00:00:01.000Z",
            "message": {"role": "user", "content": "fix it"}}
    entries = [header, user]
    if api is not None:
        entries.append({
            "type": "message", "id": "a1", "parentId": "u1",
            "timestamp": "2026-12-17T00:00:02.000Z",
            "message": {"role": "assistant", "provider": "provider", "model": "model",
                        "api": api, "content": [{"type": "text", "text": "working"}],
                        "usage": {"input": 2, "output": 1}},
        })
    return "".join(json.dumps(entry) + "\n" for entry in entries)


def pi_parent_file(conn, path, *, api: str | None = None):
    """A Pi parent launch whose ready names `path`, with a complete conversation."""
    parent(conn, harness="pi")
    path.write_text(pi_parent_text(api=api), encoding="utf-8")
    store.add_event(conn, listen_ready.RECORD_EVENT, {"path": str(path)}, request_id="p1",
                    session_id=PARENT_SID)


def test_a_first_prompt_pi_fork_uses_the_prompt_events_measured_api(conn, tmp_path):
    pi_parent_file(conn, tmp_path / "parent.jsonl")
    start = Started()
    got = firing.launch_child(
        job(harness="pi", api="anthropic-messages"), "the brief", turns=FakeTurns(),
        comms=FakeComms(), start=start, sessions=SimpleNamespace(pi=pi_reader))
    assert got.warning is None and len(start.calls) == 1


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: Python has no AF_UNIX there, and turns' Pi leg "
                           "serves on a Unix socket")
def test_a_first_prompt_hold_waits_for_the_parent_file_then_returns_the_child_report(
        conn, started, tmp_path):
    leg = pytest.importorskip("moxi_turns.claude_leg")
    protocol = pytest.importorskip("moxi_turns.protocol")
    endpoint_cls = pytest.importorskip("moxi_turns.endpoint").Endpoint
    turns_listeners = pytest.importorskip("moxi_turns.listeners")
    listener_cls, registry_cls = turns_listeners.Listener, turns_listeners.Registry
    pi_harness_cls = pytest.importorskip("moxi_turns.pi_endpoint").PiHarness

    parent_path = tmp_path / "parent.jsonl"
    parent(conn, kids=[child("sub", hold_cap_s=10)], harness="pi")
    store.add_event(conn, listen_ready.RECORD_EVENT, {"path": str(parent_path)},
                    request_id="p1", session_id=PARENT_SID)

    reader_fd, writer_fd = os.pipe()
    reader = os.fdopen(reader_fd, "rb")
    writer = os.fdopen(writer_fd, "wb", buffering=0)
    harness = pi_harness_cls(writer, pid=os.getpid())
    registry = registry_cls((listener_cls(
        "launcher", frozenset({"prompt"}), "moxi_launcher.listen_children:prompt",
        wait_ms="moxi_launcher.listen_children:wait_ms"),))
    endpoint = endpoint_cls(harness, registry=registry,
                        env={**os.environ, listeners.REQUEST_ENV: "p1"})
    endpoint.prepare()
    harness.serve(str(endpoint.dir / protocol.MOD_SOCK))
    assert harness.first_line()
    hello = json.loads(reader.readline())
    leg_post(hello["mod_sock"], leg.PATH_REPORT, {
        "seq": 1, "kind": leg.R_SESSION, "session_id": PARENT_SID,
        "session_file": str(parent_path), "mod_version": "0.1.0",
    })
    endpoint.open()

    hold_result: dict = {}
    fire_result: dict = {}
    errors: list[BaseException] = []
    hold_asking = threading.Event()
    parent_read = threading.Event()
    forked = threading.Event()

    class WaitingReader:
        @staticmethod
        def conversation(path):
            parent_read.set()
            return pi_reader.conversation(path)

        request_api = staticmethod(pi_reader.request_api)

    try:
        prompt_answer = leg_post(hello["mod_sock"], leg.PATH_CONTEXT, {
            "event": "prompt", "session_id": PARENT_SID, "text": "fix the bug",
            "origin": "interactive", "opens": True, "api": "anthropic-messages",
        }, timeout_s=10)
        hold = prompt_answer["hold"]
        assert hold["children"] == ["sub"] and not parent_path.exists()
        [the_job] = started["jobs"]

        def ask_hold():
            try:
                hold_asking.set()
                hold_result["answer"] = leg_post(
                    hello["mod_sock"], leg.PATH_HOLD, {"hold": hold["id"]}, timeout_s=10)
            except BaseException as exc:  # noqa: BLE001 -- asserted after both threads join
                errors.append(exc)

        hold_thread = threading.Thread(target=ask_hold, name="test-pi-hold")
        hold_thread.start()
        assert hold_asking.wait(2)

        start = Started()

        def start_fork(session_id, **kw):
            assert hold_thread.is_alive()
            answer = start(session_id, **kw)
            forked.set()
            return answer

        def run_firing():
            try:
                firing.write_job(the_job)
                fire_result["code"] = firing.fire(
                    the_job.invocation, turns=turns,
                    launch=lambda current, brief: firing.launch_child(
                        current, brief, turns=turns, comms=FakeComms(), start=start_fork,
                        sessions=SimpleNamespace(pi=WaitingReader())))
            except BaseException as exc:  # noqa: BLE001 -- asserted after both threads join
                errors.append(exc)

        fire_thread = threading.Thread(target=run_firing, name="test-pi-fire")
        fire_thread.start()
        assert parent_read.wait(2) and not forked.is_set()

        parent_path.write_text(pi_parent_text(), encoding="utf-8")
        assert forked.wait(3)
        fire_thread.join(3)
        assert not fire_thread.is_alive() and fire_result == {"code": 0}

        session_obj = turns.find(session_id=PARENT_SID)
        assert session_obj is not None
        try:
            assert session_obj.report_accepted(the_job.invocation)["state"] == "in-flight"
            delivery = session_obj.steer(
                "Found: the first prompt fork ran", by="child", report=the_job.invocation)
            assert delivery.id is not None
        finally:
            session_obj.close()

        hold_thread.join(3)
        assert not hold_thread.is_alive()
        assert errors == []
        assert hold_result["answer"]["lines"] == [
            "Report from sub:\nFound: the first prompt fork ran"]
        assert start.calls and start.calls[0][0] == PARENT_SID
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(30)
        reader.close()
        writer.close()


def test_a_pi_fork_reads_the_last_assistant_api_before_the_prompt_event(conn, tmp_path):
    pi_parent_file(conn, tmp_path / "parent.jsonl", api="openai-responses")
    comms, start = FakeComms(), Started()
    with pytest.raises(children.ChildRefused) as caught:
        firing.launch_child(
            job(harness="pi", api="anthropic-messages"), "the brief", turns=FakeTurns(),
            comms=comms, start=start, sessions=SimpleNamespace(pi=pi_reader))
    assert caught.value.code == "child-needs"
    assert "openai-responses" in caught.value.problem
    assert comms.calls == [] and start.calls == []


def test_an_unmeasured_pi_fork_carries_one_warning_line(conn, tmp_path):
    pi_parent_file(conn, tmp_path / "parent.jsonl", api="google-generative-ai")
    got = firing.launch_child(
        job(harness="pi", api="anthropic-messages"), "the brief", turns=FakeTurns(),
        comms=FakeComms(), start=Started(), sessions=SimpleNamespace(pi=pi_reader))
    assert got.warning == (
        "[child sub: a Pi fork's cache read on google-generative-ai was never measured]")


def test_a_pi_fork_whose_file_and_prompt_name_no_api_warns_on_this_api(conn, tmp_path):
    pi_parent_file(conn, tmp_path / "parent.jsonl")
    start = Started()
    got = firing.launch_child(
        job(harness="pi"), "the brief", turns=FakeTurns(),
        comms=FakeComms(), start=start, sessions=SimpleNamespace(pi=pi_reader))
    assert got.warning == (
        "[child sub: a Pi fork's cache read on this API was never measured]")
    assert len(start.calls) == 1


def test_a_child_is_granted_its_sender_then_forked_into_a_slot_with_its_duty(conn):
    named_parent(conn)
    comms, start = FakeComms(), Started()
    the_job = job(child=child("sub", report={"fields": ["Found"], "tries": 2,
                                             "checklist": ["assumptions", "claims"],
                                             "stream_findings": True,
                                             "at_limit": "as-is"},
                              rows={"tool_limit": "read-only"}))
    got = firing.launch_child(the_job, "the brief", turns=FakeTurns(), comms=comms,
                              start=start)
    [(sid, kw)] = start.calls
    assert sid == PARENT_SID and kw["target"] == "slot" and kw["brief"] == "the brief"
    assert got == firing.Launched(kw["request_id"], CHILD_SID)
    assert comms.calls == [("grant", "builder@acme", "sub", kw["request_id"], 30.0)]
    mark = kw["child"]
    assert (mark.of, mark.name, mark.lifetime, mark.session_name) == (
        PARENT_SID, "sub", "until-report", "sub-lead")
    assert mark.rows["tool_limit"] == "listed"
    assert "command:moxi turns report" in mark.rows["tool_limit_list"]
    duty = json.loads(mark.stamps[REPORT_ENV])
    assert (duty["invocation"], duty["grant"], duty["child"], duty["parent"]) == (
        "inv-9", "g-new", "sub", PARENT_SID)
    assert (duty["fields"], duty["tries"], duty["target"]) == (["Found"], 2, "parent")
    assert duty["checklist"] == ["assumptions", "claims"]
    assert duty["stream_findings"] is True and duty["at_limit"] == "as-is"


def _limited_parent(conn, values):
    return store.insert(conn, request_id="p1", by="someone", harness="claude",
                        target="slot", cwd="/work",
                        values={"mode": "interactive", "name": "lead", "children": [],
                                **values},
                        argv=["claude"], env={listeners.REQUEST_ENV: "p1"},
                        posture="operator", session_id=PARENT_SID,
                        identity="builder@acme").row


def test_a_fork_child_of_a_limited_parent_is_given_its_list_and_the_report_command(conn):
    _limited_parent(conn, {"tool_limit": "listed",
                           "tool_limit_list": ["read", "command:git status"]})
    start = Started()
    firing.launch_child(job(), "b", turns=FakeTurns(), comms=FakeComms(), start=start)
    rows = start.calls[0][1]["child"].rows
    assert (rows["tool_limit"], rows["tool_limit_list"]) == (
        "listed", ["read", "command:git status", "command:moxi turns report"])


def test_a_fork_child_of_an_unlimited_parent_is_given_no_limit(conn):
    _limited_parent(conn, {})
    start = Started()
    firing.launch_child(job(), "b", turns=FakeTurns(), comms=FakeComms(), start=start)
    rows = start.calls[0][1]["child"].rows
    assert "tool_limit" not in rows and "tool_limit_list" not in rows


def test_a_fresh_child_of_a_limited_parent_is_given_no_limit(conn):
    _limited_parent(conn, {"tool_limit": "read-only"})
    launched = []

    def fresh_launch(request):
        launched.append(request)
        return type("Result", (), {"exit_code": 0, "request_id": request.request_id,
                                   "session_id": CHILD_SID})()

    firing.launch_child(job(child=child("sub", start="fresh")), "b", turns=FakeTurns(),
                        comms=FakeComms(), fresh_launch=fresh_launch)
    assert "tool_limit" not in launched[0].child.rows
    assert "tool_limit" not in launched[0].typed


def test_a_child_that_reports_to_no_one_is_granted_nothing_and_stamped_no_duty(conn):
    named_parent(conn)
    comms, start = FakeComms(), Started()
    firing.launch_child(job(child=child("sub", report={"to": "none"})), "b",
                        turns=FakeTurns(), comms=comms, start=start)
    assert comms.calls == [] and dict(start.calls[0][1]["child"].stamps) == {}


@pytest.mark.parametrize("start", [Started(error=RuntimeError("slot 3 is held")),
                                   Started(exit_code=1, reason="the harness did not start")])
def test_a_launch_that_fails_revokes_the_grant_it_was_given(conn, start):
    named_parent(conn)
    comms = FakeComms()
    with pytest.raises(firing.LaunchFailed) as caught:
        firing.launch_child(job(), "b", turns=FakeTurns(), comms=comms, start=start)
    assert str(caught.value) in ("slot 3 is held", "the harness did not start")
    assert comms.calls[-1] == ("revoke", "g-new")


def test_a_failed_launch_with_a_process_is_ended(conn):
    named_parent(conn)
    comms = FakeComms()
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])

    def start(session_id, **kw):
        child_launch(conn, kw["request_id"], grant="g-new")
        ident = proc.identity(process.pid)
        store.set_state(conn, kw["request_id"], "started", pid=process.pid,
                        pid_started=ident.started)
        store.set_state(conn, kw["request_id"], "failed", reason="screen-not-answered")
        result = type("Result", (), {"exit_code": 1, "request_id": kw["request_id"],
                                     "session_id": CHILD_SID,
                                     "reason": "screen-not-answered",
                                     "pid": process.pid, "line": "launch failed"})()
        return result, session_id

    try:
        with pytest.raises(firing.LaunchFailed, match="screen-not-answered"):
            firing.launch_child(job(), "b", turns=FakeTurns(), comms=comms, start=start)
        assert process.wait(timeout=PROC_WAIT_S) is not None
        assert comms.calls[0][:3] == ("grant", "builder@acme", "sub")
        assert comms.calls[-1] == ("revoke", "g-new")
        [ended] = store.exits_log(conn)
        assert ended.verdict == "exited" and ended.request_id == comms.calls[0][3]
    finally:
        if process.poll() is None:
            process.kill()


def test_a_child_this_launcher_cant_launch_is_refused_before_any_grant(conn, monkeypatch):
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "CONDITIONS", {
        **catalog.CONDITIONS, "slots-here": lambda harness: "no tmux here"})
    named_parent(conn)
    comms, start = FakeComms(), Started()
    with pytest.raises(firing.LaunchFailed, match="target slot"):
        firing.launch_child(job(child=child("sub", target=["slot"])), "b",
                            turns=FakeTurns(), comms=comms, start=start)
    assert comms.calls == [] and start.calls == []


def test_a_comms_that_grants_nothing_fails_the_launch(conn):
    named_parent(conn)
    with pytest.raises(firing.LaunchFailed, match="grants no senders"):
        firing.launch_child(job(), "b", turns=FakeTurns(), comms=object(),
                            start=Started())


# -- ending a child -----------------------------------------------------------------------


def test_ending_a_child_revokes_its_grant_then_exits_it(conn):
    row = child_launch(conn, "c1", grant="g-7")
    order = []

    class Comms:
        def revoke_grant(self, grant):
            order.append(("revoke", grant))

    def exit_session(sid, *, mode):
        order.append(("exit", sid, mode))
        return type("R", (), {"data": {"outcome": "exited"}})()

    assert firing.end_child(row, turns=FakeTurns(), comms=Comms(),
                            exit_session=exit_session) == "exited"
    assert order == [("revoke", "g-7"), ("exit", CHILD_SID, "child")]


def test_a_comms_with_no_revoke_leaves_the_grant_to_its_sweep(conn):
    row = child_launch(conn, "c1")
    assert firing.revoke_grant(row, turns=FakeTurns(), comms=object()) is False
    plain = parent(conn)
    assert firing.revoke_grant(plain, turns=FakeTurns(), comms=object()) is False


def test_end_child_refuses_a_launch_that_is_no_child(conn):
    parent(conn)
    assert firing.end("p1") == 1
    assert firing.end("nope") == 1


def test_the_firing_process_env_drops_the_launchers_stamps():
    env = {listeners.REQUEST_ENV: "p1", listeners.RELAUNCH_ENV: "1", "KEEP": "x"}
    assert firing.process_env(env) == {"KEEP": "x"}


def test_start_writes_the_job_and_spawns_fire(conn):
    spawned = []
    firing.start(job("inv-s"), env=dict(os.environ),
                 spawn=lambda argv, **kw: spawned.append((argv, kw)))
    [(argv, kw)] = spawned
    assert argv[1:] == ["launcher", "fire", "inv-s"] and kw["detached"] is True
    assert firing.read_job("inv-s").name == "sub"


# -- the child mark -----------------------------------------------------------------------


def test_a_child_launch_is_marked_and_no_other(conn):
    assert fork.child_launch(child_launch(conn, "c1")) is True
    assert fork.child_launch(parent(conn)) is False
    assert fork.child_launch(None) is False


# -- a Codex child's hold -----------------------------------------------------------------


def _check(harness, **over):
    values = {"trigger": "prompt-submit", "hold": "until-report", "lifetime": "until-report",
              "delivery": "with-prompt",
              "target": ["slot"], "brief": "look", "report": {"to": "parent"}, **over}
    return children.check_child("sub", values, harness, available=lambda m: True,
                                conditions=lambda n: True)


def test_a_codex_child_is_refused_whatever_its_hold(monkeypatch):
    monkeypatch.setattr(children, "_check_tools", lambda *a: None)
    with pytest.raises(children.ChildRefused) as caught:
        _check("codex", hold_cap_s=588)
    assert caught.value.code == "child-needs"
    assert "Codex" in caught.value.problem
    assert _check("claude", hold_cap_s=3000).settings["hold_cap_s"] == 3000


# -- fresh children and the subagent route ------------------------------------------------


def test_a_fresh_childs_context_goes_ahead_of_its_brief():
    fresh = child("sub", start="fresh", context="prompt")
    the_job = job(child=fresh)
    assert firing.first_turn(the_job, "look") == (
        "Context from the session that started you:\nfix the bug\n\nlook")
    fresh_none = child("sub", start="fresh", context="none")
    assert firing.first_turn(job(child=fresh_none), "look") == "look"
    fresh_recent = child("sub", start="fresh", context="recent-turns", context_turns=2)
    the_job = job(child=fresh_recent, recent_turns=(("q1", "a1"), ("q2", "a2")))
    assert firing.context_text(the_job) == (
        "Person: q1\n\nAgent: a1\n\nPerson: q2\n\nAgent: a2\n\nPerson: fix the bug")


def test_a_fresh_child_gets_only_its_own_recent_turn_count():
    fresh = child("sub", start="fresh", context="recent-turns", context_turns=1)
    the_job = job(child=fresh, recent_turns=(("q1", "a1"), ("q2", "a2")))
    assert firing.context_text(the_job) == (
        "Person: q2\n\nAgent: a2\n\nPerson: fix the bug")


def test_a_fresh_child_launches_as_a_launch_of_its_own(conn):
    parent(conn)
    seen = []

    class Result:
        request_id = "c9"
        session_id = CHILD_SID
        exit_code = 0

    def fresh_launch(request):
        seen.append(request)
        return Result()

    fresh = child("sub", start="fresh", context="prompt", report={"to": "none"})
    launched = firing.launch_child(job(child=fresh), "look", turns=FakeTurns(),
                                   fresh_launch=fresh_launch)
    assert launched.request_id == "c9"
    [request] = seen
    assert request.child is not None and request.child.of == PARENT_SID
    assert request.typed["brief"].startswith("Context from the session that started you:")
    assert request.typed["target"] == "slot"


def test_a_subagent_child_runs_through_turns_fork(conn):
    seen = {}

    class Ended:
        outcome = "answer"

    class Delivery:
        id = "d1"

        def wait_ended(self, timeout):
            seen["wait"] = timeout
            return Ended()

    class Session:
        session_id = PARENT_SID

        def fork(self, text, **kw):
            seen.update(text=text, **kw)
            return Delivery()

        def launched(self, invocation, launch):
            seen["launched"] = (invocation, launch)
            return {"state": "open", "end": None}

        def close(self):
            pass

    class Turns:
        def find(self, *, session_id):
            return Session()

    sub = child("sub", route="subagent", report={"to": "parent", "fields": ["found"]})
    launched = firing.launch_child(job(child=sub), "look", turns=Turns())
    assert launched.request_id == "d1"
    assert seen["name"] == "sub" and seen["fresh"] is False
    assert seen["report"]["invocation"] == "inv-9"
    assert seen["launched"] == ("inv-9", "d1")


def test_a_subagent_child_carries_its_tool_list_to_the_fork(conn):
    seen = {}

    class Ended:
        pass

    class Delivery:
        id = "d1"

        def wait_ended(self, timeout):
            return Ended()

    class Session:
        def fork(self, text, **kw):
            seen.update(kw)
            return Delivery()

        def launched(self, invocation, launch):
            return {"state": "open", "end": None}

        def close(self):
            pass

    class Turns:
        def find(self, *, session_id):
            return Session()

    sub = child("sub", route="subagent", report={"to": "parent"},
                rows={"tool_limit": "listed", "tool_limit_list": ["read", "search"]})
    firing.launch_child(job(child=sub), "look", turns=Turns())
    assert seen["tools"] == ("read", "search", "command:moxi turns report")


def test_a_fresh_subagent_child_carries_its_model_to_the_fork(conn):
    seen = {}

    class Ended:
        pass

    class Delivery:
        id = "d1"

        def wait_ended(self, timeout):
            return Ended()

    class Session:
        def fork(self, text, **kw):
            seen.update(kw)
            return Delivery()

        def launched(self, invocation, launch):
            return {"state": "open", "end": None}

        def close(self):
            pass

    class Turns:
        def find(self, *, session_id):
            return Session()

    sub = child("sub", route="subagent", start="fresh",
                report={"to": "parent"}, rows={"model": "sonnet"})
    firing.launch_child(job(child=sub), "look", turns=Turns())
    assert seen["fresh"] is True and seen["model"] == "sonnet"


def test_a_subagent_wait_that_expires_fails_the_launch(conn):
    class Delivery:
        id = "d1"

        def wait_ended(self, timeout):
            return None

    class Session:
        def fork(self, text, **kw):
            return Delivery()

        def launched(self, invocation, launch):
            return {"state": "open", "end": None}

        def close(self):
            pass

    class Turns:
        def find(self, *, session_id):
            return Session()

    sub = child("sub", route="subagent", report={"to": "parent"})
    with pytest.raises(firing.LaunchFailed, match="did not end"):
        firing.launch_child(job(child=sub), "look", turns=Turns())


def test_the_child_verb_names_its_child():
    args = cli.parse(["child", "subconscious"])
    assert args.verb == "child" and args.name == "subconscious" and args.text == ""


def test_the_child_verb_gives_its_text_to_the_firing_as_the_prompt(monkeypatch):
    asked = {}
    monkeypatch.setattr(firing, "fire_one",
                        lambda name, *, prompt="": asked.update(name=name, prompt=prompt)
                        or "inv-1")
    assert cli.main(["child", "subconscious", "the flaky render test"]) == 0
    assert asked == {"name": "subconscious", "prompt": "the flaky render test"}


# -- the headless target ------------------------------------------------------------------


@pytest.mark.parametrize("targets_, slots_run, place", [
    (["headless"], True, "headless"),
    (["slot", "headless"], True, "slot"),
    (["slot", "headless"], False, "headless"),
])
def test_a_fork_child_goes_to_the_first_place_of_its_target_list_that_runs_here(
        conn, monkeypatch, targets_, slots_run, place):
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "CONDITIONS", {
        **catalog.CONDITIONS,
        "slots-here": lambda harness: None if slots_run else "no tmux here"})
    monkeypatch.setattr(slots, "links", lambda name: True)
    named_parent(conn)
    start = Started()
    firing.launch_child(job(child=child("sub", target=targets_)), "b", turns=FakeTurns(),
                        comms=FakeComms(), start=start)
    assert start.calls[0][1]["target"] == place


def test_a_headless_child_that_never_claimed_its_endpoint_is_ended_at_once(conn,
                                                                           monkeypatch):
    from moxi_launcher import exits

    row = store.insert(conn, request_id="h1", by="someone", harness="claude",
                       target="headless", cwd="/work", values={"mode": "print"},
                       argv=["claude"], env={}, posture="operator", session_id=CHILD_SID,
                       child_of=PARENT_SID, child="sub", lifetime="until-report").row
    ended = []
    monkeypatch.setattr(exits, "end_process_tree", lambda c, r: ended.append(
        r.request_id) or SimpleNamespace(data={"outcome": "exited"}))
    monkeypatch.setattr(exits, "exit_session", lambda *a, **kw: pytest.fail("exited"))
    assert firing.end_child(row, turns=FakeTurns(), comms=FakeComms()) == "exited"
    assert ended == ["h1"]


def _headless(conn, stuck):
    row, process = stuck("h1")
    conn.execute("UPDATE launches SET target = 'headless' WHERE request_id = 'h1'")
    conn.commit()
    return store.get(conn, "h1"), process


def test_a_headless_child_still_in_its_turn_is_forced_out_once_its_grace_is_over(
        conn, stuck):
    row, process = _headless(conn, stuck)
    clock = Clock()
    assert firing.end_child(row, turns=FakeTurns(), comms=FakeComms(),
                            exit_session=lambda *a, **kw: pytest.fail("exited"),
                            grace_s=15.0, clock=clock, sleep=clock.sleep) == "forced"
    assert clock.now == 15.0 and _ended(process)
    [ended] = store.exits_log(conn)
    assert ended.request_id == "h1" and ended.verdict == "exited"


def test_a_headless_child_that_ends_within_its_grace_is_left_to_end(conn, monkeypatch,
                                                                     stuck):
    from moxi_launcher import exits

    row, process = _headless(conn, stuck)
    monkeypatch.setattr(exits, "end_process_tree", lambda *a, **kw: pytest.fail("forced"))
    clock = Clock()

    def sleep(seconds):
        clock.sleep(seconds)
        if clock.now >= 2 * firing.HELD_STEP_S:
            process.terminate()
            _ended(process)

    assert firing.end_child(row, turns=FakeTurns(), comms=FakeComms(),
                            exit_session=lambda *a, **kw: pytest.fail("exited"),
                            grace_s=15.0, clock=clock, sleep=sleep) == "exited"
    assert clock.now == 2 * firing.HELD_STEP_S


# -- a child's slot list, its own children and the wait ------------------------------------

class SlotsApi:
    """slots' `show`, each slot number to what it shows (None: no such slot)."""

    def __init__(self, shown):
        self.shown, self.asked = shown, []

    def show(self, number):
        self.asked.append(number)
        return self.shown.get(number)


def shown(*, launchable=False, state="running", hold=None, created="2026-12-01"):
    return SimpleNamespace(launchable=launchable, state=state, hold=hold, created=created)


def test_a_slot_list_takes_its_first_free_slot(conn):
    named_parent(conn)
    start = Started()
    api_ = SlotsApi({18: shown(), 19: shown(state="missing"), 20: shown(launchable=True)})
    firing.launch_child(job(child=child("sub", rows={"slot": ["17", "18", "19", "20"]})),
                        "b", turns=FakeTurns(), comms=FakeComms(), start=start,
                        slots_api=api_)
    assert start.calls[0][1]["child"].rows["slot"] == "19"
    assert api_.asked == [17, 18, 19]


def test_a_slot_list_with_no_free_slot_fails_naming_them(conn):
    named_parent(conn)
    comms = FakeComms()
    api_ = SlotsApi({18: shown(), 19: shown(state="missing", hold="x"),
                     20: shown(launchable=True, created=None)})
    with pytest.raises(firing.LaunchFailed, match="none of slots 18, 19, 20 is free"):
        firing.launch_child(job(child=child("sub", rows={"slot": ["18", "19", "20"]})),
                            "b", turns=FakeTurns(), comms=comms, start=Started(),
                            slots_api=api_)
    assert comms.calls == []


def test_a_slot_list_is_dropped_headless(conn, monkeypatch):
    from moxi_launcher import catalog

    monkeypatch.setattr(catalog, "CONDITIONS", {**catalog.CONDITIONS,
                                                "slots-here": lambda harness: "no tmux"})
    named_parent(conn)
    start = Started()
    firing.launch_child(job(child=child("sub", target=["slot", "headless"],
                                        rows={"slot": ["18"]})),
                        "b", turns=FakeTurns(), comms=FakeComms(), start=start,
                        slots_api=SlotsApi({}))
    assert "slot" not in start.calls[0][1]["child"].rows


PART = {"preset": "part", "name": "", "route": "session", "report": {"to": "parent"}}


def test_a_childs_own_children_go_on_its_mark(conn):
    named_parent(conn)
    start = Started()
    firing.launch_child(job(child=child("sub", children=[PART])), "b", turns=FakeTurns(),
                        comms=FakeComms(), start=start)
    assert list(start.calls[0][1]["child"].children) == [PART]


@pytest.mark.parametrize("kids, named", [([PART], True),
                                         ([{**PART, "report": {"to": "none"}}], False),
                                         ([], False)])
def test_a_fresh_child_a_child_of_its_own_reports_to_takes_a_comms_name(
        conn, monkeypatch, kids, named):
    monkeypatch.setattr(slots, "links", lambda name: True)
    named_parent(conn)
    launched = []

    def fresh_launch(request):
        launched.append(request)
        return SimpleNamespace(exit_code=0, request_id=request.request_id,
                               session_id=CHILD_SID)

    firing.launch_child(job(child=child("sub", start="fresh", children=kids)), "b",
                        turns=FakeTurns(), comms=FakeComms(), fresh_launch=fresh_launch)
    [request] = launched
    tag = request.request_id.replace("-", "")[:8]
    assert request.typed.get("identity") == (f"builder-fork-{tag}@acme" if named else None)
    assert list(request.child.children) == kids


@pytest.mark.parametrize("kids, named", [([PART], True),
                                         ([{**PART, "route": "subagent"}], False),
                                         ([], False)])
def test_a_child_fork_takes_a_comms_name_only_when_its_own_child_reports_to_it(
        conn, monkeypatch, kids, named):
    monkeypatch.setattr(slots, "links", lambda name: True)
    row = named_parent(conn)
    mark = api.ChildMark(of=PARENT_SID, name="sub", lifetime="until-report",
                         children=kids)
    request = SimpleNamespace(row=row, child=mark, request_id="3f2a1b9c-0000")
    assert api._fork_name(request) == (("builder-fork-3f2a1b9c@acme", None) if named
                                       else (None, None))


class WaitTurns:
    """turns as the wait reads it: each invocation's answers, in turn, the last kept."""

    REPORT_ENV = REPORT_ENV

    def __init__(self, answers):
        self.answers = {k: list(v) for k, v in answers.items()}

    def find(self, *, pid):
        return self

    def invocation(self, invocation):
        said = self.answers[invocation]
        return said.pop(0) if len(said) > 1 else said[0]


OPEN, ENDED = {"state": "open", "end": None}, {"state": "ended", "end": "launch-failed"}
PASSED = {"state": "ended", "end": "passed"}
@pytest.fixture
def wait_env():
    """This session's environment, its launch `p1`."""
    return {**os.environ, listeners.REQUEST_ENV: "p1"}


def test_the_wait_ends_once_every_newest_firing_has_reported_or_ended(conn, wait_env):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-2", name="part1")
    for invocation, name in (("inv-1", "part1"), ("inv-2", "part1"), ("inv-3", "part2")):
        firing.note_fired("p1", invocation, name, env=wait_env)
    clock = Clock()
    turns_ = WaitTurns({"inv-2": [OPEN, OPEN, PASSED], "inv-3": [OPEN, ENDED]})
    states, done = firing.wait_children(wait_s=60, env=wait_env, turns=turns_,
                                        clock=clock, sleep=clock.sleep)
    assert done and states == [("part1", "reported"), ("part2", "ended")]
    assert 0 < clock.now < 60


def test_the_wait_gives_each_childs_state_when_its_bound_passes(conn, wait_env):
    parent(conn)
    child_launch(conn, "c1", invocation="inv-1", name="part1")
    firing.note_fired("p1", "inv-1", "part1", env=wait_env)
    firing.note_fired("p1", "inv-2", "part2", env=wait_env)
    firing.note_fired("p1", "inv-3", "part3", env=wait_env)
    clock = Clock()
    turns_ = WaitTurns({"inv-1": [OPEN], "inv-2": [OPEN],
                        "inv-3": [{"state": "in-flight", "end": None}]})
    states, done = firing.wait_children(wait_s=5, env=wait_env, turns=turns_,
                                        clock=clock, sleep=clock.sleep)
    assert not done and clock.now == 5
    assert states == [("part1", "running"), ("part2", "fired"), ("part3", "reported")]


def test_the_wait_in_no_launched_session_is_refused():
    with pytest.raises(ValueError, match="no launched session"):
        firing.wait_children(env={}, turns=WaitTurns({}))


def test_the_child_verb_waits_and_prints_each_childs_state(monkeypatch, capsys):
    asked = {}

    def wait(*, wait_s):
        asked["wait_s"] = wait_s
        return [("part1", "reported"), ("part2", "running")], False

    monkeypatch.setattr(firing, "wait_children", wait)
    assert cli.main(["child", "--wait", "--wait-s", "30"]) == 1
    out = capsys.readouterr().out
    assert "part1: reported\npart2: running\n" in out and "30 s" in out
    assert asked == {"wait_s": 30.0}


@pytest.mark.parametrize("argv", [["child", "part1", "--wait"], ["child", "--wait-s", "5"],
                                  ["child"], ["child", "--wait", "--wait-s", "-1"]])
def test_the_child_verb_refuses_a_wait_it_cannot_run(argv, capsys):
    assert cli.main(argv) == 2


# -- an ask never ends a running fork -----------------------------------------------------


class AskSession:
    """The parent's endpoint, and a fork's, as an ask and its feeder use them: every
    registration goes to turns' own invocation registry, as the endpoint's does."""

    session_id = PARENT_SID

    def __init__(self, turns_):
        self.turns = turns_

    def register_invocation(self, invocation, child_name, *, launch_s=None, life_s=None,
                            lifetime="until-report", keep_open=False, **_facts):
        self.turns.registered.append(invocation)
        taken = self.turns.registry.register(invocation, child_name, launch_s=launch_s or 30,
                                             life_s=life_s, lifetime=lifetime,
                                             keep_open=keep_open)
        if isinstance(taken, str):
            return {"state": turns_invocations.OWED, "invocation": taken}
        return self.turns.registry.state(invocation)

    def invocation(self, invocation):
        return self.turns.registry.state(invocation)

    def report_ended(self, invocation, end, reason=None, *, by=None):
        return self.turns.registry.ended(invocation, end, reason, by=by)

    def launched(self, invocation, launch, *, session_id=None):
        return {"taken": True, **self.turns.registry.state(invocation)}

    def steer(self, text, *, by, **options):
        self.turns.steered.append((text, by))
        self.turns.steer_options.append(options)
        return SimpleNamespace(wait_started=lambda _wait_s: SimpleNamespace(KIND="started"))

    def close(self):
        pass


class AskTurns:
    """turns for an ask: its real invocation registry, the ids registered there, and the
    steers made."""

    REPORT_ENV = REPORT_ENV

    def __init__(self, registry):
        self.registry = registry
        self.registered: list = []
        self.steered: list = []
        self.steer_options: list = []

    def find(self, **_where):
        return AskSession(self)

    def report_flight_s(self, _env):
        return 10


@pytest.fixture
def ask_turns():
    """turns with its own invocation registry, closed at the test's end."""
    registry = turns_invocations.Invocations(flight_s=10.0, on_end=lambda _inv: None)
    yield AskTurns(registry)
    registry.close("the test ended")


@pytest.fixture
def ask_env(monkeypatch):
    """The parent session's environment, its launch `p1`, the feeders an ask starts,
    recorded in place of detached processes, and the launches ended, alive until then."""
    feeders = []
    monkeypatch.setattr(feed.proc, "spawn", lambda argv, **_kw: feeders.append(argv))
    monkeypatch.setattr(firing, "note_fired", lambda *_args, **_kw: None)
    ended: list = []
    monkeypatch.setattr(live, "alive", lambda row: row.request_id not in ended)
    return SimpleNamespace(env={**os.environ, listeners.REQUEST_ENV: "p1"},
                           feeders=feeders, ended=ended)


def _ask(turns_, ask_env, started, monkeypatch, *, text="what did we decide"):
    """Ask `sub` by name, then run what the ask started: each firing process it started,
    and its feeder when it started one. The launches made and the launches ended."""
    monkeypatch.setattr(firing, "_turns", lambda given: turns_ if given is None else given)
    firing.fire_one("sub", prompt=text, env=ask_env.env)
    launched, ended = [], ask_env.ended
    for the_job in [j for j in started["jobs"] if j.source == "ask"]:
        run(turns_, the_job, launch=lambda j, _b: launched.append(j.invocation)
            or firing.Launched("c-ask", CHILD_SID),
            ending=lambda row: ended.append(row.request_id))
    if ask_env.feeders:
        feed.run(PARENT_SID, "sub", turns=turns_, env=ask_env.env, sleep=lambda _s: None)
    return launched, ended


def _steered_ask(turns_, text="what did we decide"):
    [(steered, by)] = turns_.steered
    assert by == feed.BY[feed.ASK]
    assert steered.startswith(f"{feed.HEADINGS[feed.ASK]}\n{text}\n")


def test_an_ask_under_replace_is_steered_into_the_running_fork_and_ends_nothing(
        conn, started, ask_env, ask_turns, monkeypatch):
    parent(conn, kids=[child("sub")])
    [fired] = listen_children.prompt(Event("prompt", "claude", PARENT_SID, ask_env.env,
                                           text="fix the bug", own=True))
    assert ask_turns.registry.register(fired.invocation, "sub", launch_s=30)
    child_launch(conn, "c1", invocation=fired.invocation)
    launched, ended = _ask(ask_turns, ask_env, started, monkeypatch)
    assert ended == [] and launched == []
    assert ask_turns.registry.state(fired.invocation)["state"] == "open"
    _steered_ask(ask_turns)


def test_an_ask_the_feed_lost_track_of_keeps_the_open_fork_and_is_steered_into_it(
        conn, started, ask_env, ask_turns, monkeypatch):
    parent(conn, kids=[child("sub", refire="feed")])
    assert ask_turns.registry.register("inv-1", "sub", launch_s=30)
    child_launch(conn, "c1", invocation="inv-1")
    assert feed._read(PARENT_SID, "sub", ask_env.env)["current"] is None  # noqa: SLF001
    monkeypatch.setattr(firing, "_turns", lambda given: ask_turns if given is None else given)
    assert firing.fire_one("sub", prompt="what did we decide", env=ask_env.env) is None
    state = feed._read(PARENT_SID, "sub", ask_env.env)  # noqa: SLF001 -- the queue file
    assert state["current"] == "inv-1" and state["current_at"] is not None
    assert (state["launch_s"], state["flight_s"]) == (100.0, 10.0)
    assert [e["kind"] for e in state["queue"]] == [feed.ASK] and len(ask_env.feeders) == 1
    launched, ended = _ask_run(ask_turns, ask_env, started)
    assert ended == [] and launched == [] and started["jobs"] == []
    assert ask_turns.registry.state("inv-1")["state"] == "open"
    assert ask_turns.registry.get(ask_turns.registered[0]) is None
    _steered_ask(ask_turns)


def _ask_run(turns_, ask_env, started):
    """Run the firings and the feeder an ask already started."""
    launched, ended = [], ask_env.ended
    for the_job in started["jobs"]:
        run(turns_, the_job, launch=lambda j, _b: launched.append(j.invocation)
            or firing.Launched("c-ask", CHILD_SID),
            ending=lambda row: ended.append(row.request_id))
    feed.run(PARENT_SID, "sub", turns=turns_, env=ask_env.env, sleep=lambda _s: None)
    return launched, ended


def test_the_feeder_steers_a_queued_prompt_into_an_open_fork_and_supersedes_nothing(
        conn, started, ask_env, ask_turns):
    parent(conn, kids=[child("sub", refire="feed")])
    assert ask_turns.registry.register("inv-1", "sub", launch_s=30)
    child_launch(conn, "c1", invocation="inv-1")
    the_job = job("inv-2", child=child("sub", refire="feed"), prompt="the next prompt")
    assert feed.submit(job("inv-0", child=child("sub", refire="feed")), feed.PROMPT,
                       env=ask_env.env)
    assert not feed.submit(the_job, feed.PROMPT, env=ask_env.env)
    feed.ended(PARENT_SID, "sub", "inv-0", env=ask_env.env, spawn=lambda *_a: None)
    launched, ended = _ask_run(ask_turns, ask_env, started)
    assert ended == [] and launched == [] and started["jobs"] == []
    assert ask_turns.registry.state("inv-1")["state"] == "open"
    [(steered, by)] = ask_turns.steered
    assert by == feed.BY[feed.PROMPT] and "the next prompt" in steered


@pytest.mark.parametrize(("said", "restarts"), [
    ({"own": True}, True),
    ({"own": False, "delivery_by": "comms", "delivery_senders": ("someone@acme",)}, False),
])
def test_only_a_prompt_the_person_typed_restarts_the_limit_under_own_and_deliveries(
        conn, started, ask_env, ask_turns, monkeypatch, said, restarts):
    load = feed.modules.load
    monkeypatch.setattr(feed.modules, "load", lambda name, *, interface=None:
                        SimpleNamespace(ok=True)
                        if (name, interface) == ("turns", feed.RESTART_LIMIT_INTERFACE)
                        else load(name, interface=interface))
    parent(conn, kids=[child("sub", refire="feed", trigger_prompts="own-and-deliveries")])
    [fired] = listen_children.prompt(prompt())
    assert ask_turns.registry.register(fired.invocation, "sub", launch_s=30)
    child_launch(conn, "c1", invocation=fired.invocation)
    assert listen_children.prompt(prompt(text="look at this too", **said)) is None
    feed.run(PARENT_SID, "sub", turns=ask_turns, env=ask_env.env, sleep=lambda _s: None)
    [(steered, by)] = ask_turns.steered
    assert by == feed.BY[feed.PROMPT] and "look at this too" in steered
    assert ask_turns.steer_options == [{"restart_limit": True} if restarts else {}]
    assert steered.endswith(feed.NEW_QUESTION) is restarts


def test_an_ask_handed_back_with_no_current_is_steered_into_the_owed_fork(
        conn, started, ask_env, ask_turns):
    parent(conn, kids=[child("sub")])
    assert ask_turns.registry.register("inv-1", "sub", launch_s=30)
    child_launch(conn, "c1", invocation="inv-1")
    the_job = job("inv-9", source="ask", prompt="what did we decide")
    assert feed.hand_back(the_job, "inv-1", env=ask_env.env) is False
    assert feed._read(PARENT_SID, "sub", ask_env.env)["current"] is None  # noqa: SLF001
    launched, ended = _ask_run(ask_turns, ask_env, started)
    assert ended == [] and launched == [] and started["jobs"] == []
    assert ask_turns.registry.state("inv-1")["state"] == "open"
    assert feed._read(PARENT_SID, "sub", ask_env.env)["current"] == "inv-1"  # noqa: SLF001
    _steered_ask(ask_turns)


def test_a_handed_back_ask_keeps_a_newer_prompts_current_and_is_steered_into_its_fork(
        conn, started, ask_env, ask_turns):
    parent(conn, kids=[child("sub")])
    the_job = job(source="ask", prompt="what did we decide")
    assert feed.submit(the_job, feed.ASK, env=ask_env.env)
    feed.claim(job("inv-p", prompt="next prompt"), env=ask_env.env, at=5.0)
    assert ask_turns.registry.register("inv-p", "sub", launch_s=30)
    assert feed.hand_back(the_job, "inv-1", env=ask_env.env) is False
    state = feed._read(PARENT_SID, "sub", ask_env.env)  # noqa: SLF001 -- the queue file
    assert (state["current"], state["current_at"]) == ("inv-p", 5.0)
    assert [e["kind"] for e in state["queue"]] == [feed.ASK]
    child_launch(conn, "c2", invocation="inv-p", session_id="c2-session")
    launched, ended = _ask_run(ask_turns, ask_env, started)
    assert ended == [] and launched == []
    _steered_ask(ask_turns)
    assert feed._read(PARENT_SID, "sub", ask_env.env)["queue"] == []  # noqa: SLF001


def test_an_ask_with_the_last_fork_ended_starts_a_new_fork(
        conn, started, ask_env, ask_turns, monkeypatch):
    parent(conn, kids=[child("sub")])
    assert ask_turns.registry.register("inv-1", "sub", launch_s=30)
    ask_turns.registry.ended("inv-1", "passed")
    child_launch(conn, "c1", invocation="inv-1")
    launched, ended = _ask(ask_turns, ask_env, started, monkeypatch)
    assert len(launched) == 1 and ended == ["c1"] and ask_turns.steered == []
    assert ask_turns.registry.state(launched[0])["state"] == "open"


def test_a_prompt_under_replace_still_ends_the_running_fork(
        conn, started, ask_env, ask_turns):
    parent(conn, kids=[child("sub")])
    assert ask_turns.registry.register("inv-1", "sub", launch_s=30)
    child_launch(conn, "c1", invocation="inv-1")
    [fired] = listen_children.prompt(Event("prompt", "claude", PARENT_SID, ask_env.env,
                                           text="fix the bug", own=True))
    [the_job] = started["jobs"]
    launched, ended = [], ask_env.ended
    run(ask_turns, the_job, launch=lambda j, _b: launched.append(j.invocation)
        or firing.Launched("c9"), ending=lambda row: ended.append(row.request_id))
    assert ended == ["c1"] and launched == [fired.invocation]


def test_a_turns_without_keep_open_registers_as_before():
    registered = []

    class OldSession:
        def register_invocation(self, invocation, child_name, *, hold="none",
                                wait_s=0.0, launch_s=None, life_s=None,
                                lifetime="until-report", delivery="while-running",
                                late_report="at-once"):
            registered.append((invocation, child_name, launch_s, life_s, lifetime))
            return {"state": "open", "end": None}

    answer = firing.register_firing(
        OldSession(), job(source="ask", child=child("sub", lost_notice="lost")),
        life_s=60.0, keep_open=True)
    assert answer == {"state": "open", "end": None}
    assert firing.owed_invocation(answer) is None
    assert registered == [("inv-9", "sub", 30.0, 60.0, "until-report")]


def test_a_type_error_inside_a_keep_open_registration_is_not_retried_without_it():
    calls = []

    class BrokenSession:
        def register_invocation(self, invocation, child_name, *, keep_open=False,
                                **_facts):
            calls.append(keep_open)
            raise TypeError("a fault inside the registration")

    with pytest.raises(TypeError, match="inside the registration"):
        firing.register_firing(BrokenSession(), job(source="ask"), life_s=60.0,
                               keep_open=True)
    assert calls == [True]


def test_a_replace_prompt_sets_the_feeds_current_and_a_failed_start_clears_it(
        conn, ask_env, monkeypatch):
    parent(conn, kids=[child("sub")])
    monkeypatch.setattr(firing, "start", lambda job, env=None: None)
    [fired] = listen_children.prompt(Event("prompt", "claude", PARENT_SID, ask_env.env,
                                           text="fix the bug", own=True))
    state = feed._read(PARENT_SID, "sub", ask_env.env)  # noqa: SLF001 -- the queue file
    assert state["current"] == fired.invocation

    def refuse(job, env=None):
        raise OSError("no spawn")

    monkeypatch.setattr(firing, "start", refuse)
    assert listen_children.prompt(Event("prompt", "claude", PARENT_SID, ask_env.env,
                                        text="again", own=True)) is None
    assert feed._read(PARENT_SID, "sub", ask_env.env)["current"] is None  # noqa: SLF001


def test_a_replace_prompt_fires_when_the_feeds_state_cannot_be_written(
        conn, started, ask_env, monkeypatch):
    parent(conn, kids=[child("sub")])

    def unwritable(*_args, **_kwargs):
        raise OSError("read-only state")

    monkeypatch.setattr(feed, "claim", unwritable)
    monkeypatch.setattr(feed, "reset_current", unwritable)
    [fired] = listen_children.prompt(Event("prompt", "claude", PARENT_SID, ask_env.env,
                                           text="fix the bug", own=True))
    assert [j.invocation for j in started["jobs"]] == [fired.invocation]
    monkeypatch.setattr(firing, "start", lambda *_a, **_kw: unwritable())
    assert listen_children.prompt(Event("prompt", "claude", PARENT_SID, ask_env.env,
                                        text="again", own=True)) is None


def test_an_ask_by_name_under_replace_frees_the_feed_when_its_start_fails(
        conn, started, ask_env, ask_turns, monkeypatch):
    parent(conn, kids=[child("sub")])
    monkeypatch.setattr(firing, "_turns", lambda given: ask_turns if given is None else given)

    def refuse(job, env=None):
        raise OSError("no spawn")

    monkeypatch.setattr(firing, "start", refuse)
    with pytest.raises(OSError):
        firing.fire_one("sub", prompt="first", env=ask_env.env)
    assert feed._read(PARENT_SID, "sub", ask_env.env)["current"] is None  # noqa: SLF001
    ask_turns.registry.ended(ask_turns.registered[0], "launch-failed")
    monkeypatch.setattr(firing, "start", lambda job, env=None: started["jobs"].append(job))
    invocation = firing.fire_one("sub", prompt="second", env=ask_env.env)
    assert invocation is not None and [j.invocation for j in started["jobs"]] == [invocation]


@pytest.mark.parametrize(("over", "harness"), [
    ({"route": "subagent"}, "claude"),
    ({}, "opencode"),
    ({"route": "subagent", "refire": "feed"}, "claude"),
], ids=["subagent-replace", "no-steer-harness", "subagent-feed"])
def test_a_fork_that_cannot_take_a_steer_is_not_told_asks_arrive_in_its_turn(
        conn, over, harness):
    parent(conn)
    seen = []

    def launch(_job, text):
        seen.append(text)
        return firing.Launched("c9", CHILD_SID)

    run(FakeTurns(), job(child=child("sub", **over), harness=harness), launch=launch,
        ending=lambda row: "x")
    assert seen == [LOOK]


def test_the_wait_says_an_ask_was_queued_for_the_running_fork_and_does_not_wait(
        conn, wait_env, ask_turns, monkeypatch):
    parent(conn, kids=[child("sub")])
    monkeypatch.setattr(feed.proc, "spawn", lambda argv, **_kw: None)
    monkeypatch.setattr(firing, "_turns", lambda given: ask_turns if given is None else given)
    feed.claim(job("inv-p"), env=wait_env)
    assert firing.fire_one("sub", prompt="what did we decide", env=wait_env) is None
    states, done = firing.wait_children(wait_s=5, env=wait_env, turns=WaitTurns({}),
                                        clock=Clock(), sleep=lambda _s: None)
    assert done and states == [("sub", firing.QUEUED)]


def test_the_child_verb_prints_an_ask_queued_for_the_running_fork(monkeypatch, capsys):
    monkeypatch.setattr(firing, "wait_children",
                        lambda *, wait_s: ([("sub", firing.QUEUED)], True))
    assert cli.main(["child", "--wait"]) == 0
    assert capsys.readouterr().out == "sub: queued for its running fork\n"
