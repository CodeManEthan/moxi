"""The look for a session's own handoff at a turn's end (`listen_handoff.describe`): whose
seat it reads, which file counts as the session's, and each stop."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from moxi import modules

from moxi_launcher import handoffs, listen_handoff, listen_ready, listeners, store

HARNESS = "claude"
FIRST = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
SECOND = "9a8b7c6d-1111-4222-8333-444455556666"
HERE = "1000@1.000000"
ELSEWHERE = "2000@2.000000"
DAY = "2026-10-29"


@dataclass
class Event:
    """A session event as turns hands one to a listener."""

    event: str
    session_id: str | None
    env: dict[str, str] = field(default_factory=dict)
    source: str | None = None
    harness: str = HARNESS
    cwd: str | None = None
    reason: str | None = None


@pytest.fixture(autouse=True)
def alone(monkeypatch):
    """notes not installed, one endpoint that has heard nothing yet, and no parent."""
    real = modules.available
    monkeypatch.setattr(modules, "available", lambda name: name != "notes" and real(name))
    monkeypatch.setattr(listeners, "endpoint_id", lambda: HERE)
    monkeypatch.setattr(listeners, "endpoint_parent", lambda: None)
    for name in ("_started", "_returned", "_looked_at"):
        monkeypatch.setattr(listen_handoff, name, {})
    monkeypatch.setattr(listen_handoff, "_failure_logged", False)


@pytest.fixture
def conn():
    conn = store.connect()
    yield conn
    conn.close()


def launched(conn, request_id="r1", *, session_id=FIRST, name="lead", ago_s=1000.0, **more):
    """A launch made `ago_s` seconds ago, held by this endpoint."""
    fields = {"request_id": request_id, "by": "someone", "harness": HARNESS,
              "target": "slot", "cwd": "/work", "values": {"mode": "interactive"},
              "argv": ["claude"], "env": {}, "posture": "operator", "session_id": session_id,
              "preset_kind": "seat", "preset_name": name, "at": at(ago_s), **more}
    store.insert(conn, **fields)
    store.claim(conn, request_id, harness=fields["harness"], session_id=session_id,
                endpoint=HERE)


def at(ago_s: float) -> str:
    return store.stamp(datetime.fromtimestamp(time.time() - ago_s, timezone.utc))


def write(key="lead", count=1, *, ago_s=0.0, date=DAY, text="where the work is\n",
          handoff_dir=None):
    """A handoff of `key`, last written `ago_s` seconds ago."""
    path = (handoff_dir or handoffs.own_handoffs_dir()) / handoffs.file_name(key, date, count)
    path.write_text(text, encoding="utf-8")
    written_s = time.time() - ago_s
    os.utime(path, (written_s, written_s))
    return path


def stamped(kind, session_id=FIRST, request_id="r1", **more):
    return Event(kind, session_id, {listeners.REQUEST_ENV: request_id}, **more)


def by_hand(kind, session_id=FIRST, name="planner", **more):
    env = {"PWD": "/work"}
    if name is not None:
        env["MOXI_COMMS_NAME"] = name
    return Event(kind, session_id, env, **more)


def heard(event, *, ago_s: float) -> None:
    """Tell the row of a `ready` as if it came `ago_s` seconds ago."""
    assert listen_handoff.describe(event) is None
    session = (event.harness, event.session_id)
    for times in (listen_handoff._started, listen_handoff._returned):
        if session in times:
            times[session] -= ago_s


def looked(event):
    """The handoff the row finds for `event`, or None."""
    found = listen_handoff._new_handoff(event, (event.harness, event.session_id))
    return None if found is None else found.path


# -- a launched session --------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["turn", "gone"])
def test_a_handoff_written_in_the_session_is_its_own_once_for_each_write(conn, kind):
    launched(conn)
    mine = write(ago_s=100)
    assert looked(stamped(kind)) == mine
    assert looked(stamped(kind)) is None
    write(ago_s=50)
    assert looked(stamped(kind)) == mine


def test_a_waiting_handoff_older_than_the_session_is_not_its_own(conn):
    write(ago_s=2000)
    launched(conn)
    assert looked(stamped("turn")) is None


def test_the_newest_handoff_counts_and_not_an_older_one_written_again(conn):
    launched(conn)
    write(count=1, ago_s=10)
    write(count=2, ago_s=2000)
    assert looked(stamped("turn")) is None


@pytest.mark.parametrize("how", ["given", "taken", "shown"])
def test_a_handoff_already_picked_gives_nothing_however_late_its_last_edit(conn, how):
    launched(conn)
    path = write(ago_s=10)
    store.add_pick(conn, str(path), "lead", how)
    assert looked(stamped("turn")) is None


def test_a_pick_of_a_same_named_file_elsewhere_is_another_handoff(
        conn, tmp_path):
    launched(conn)
    path = write(ago_s=10)
    store.add_pick(conn, str(tmp_path / path.name), "lead", "taken")
    assert looked(stamped("turn")) == path


def test_a_cleared_session_leaves_the_handoff_of_the_one_before_it(conn):
    launched(conn)
    write(ago_s=100)
    store.learn_session(conn, "r1", SECOND, "clear", at=at(50))
    assert looked(stamped("turn", SECOND)) is None
    newer = write(count=2, ago_s=10)
    assert looked(stamped("turn", SECOND)) == newer


@pytest.mark.parametrize("source", ["resume", "clear"])
def test_a_session_somebody_returns_to_leaves_the_handoff_written_in_between(conn, source):
    launched(conn)
    write(ago_s=100)
    heard(stamped("ready", source=source), ago_s=50)
    assert looked(stamped("turn")) is None
    newer = write(count=2, ago_s=10)
    assert looked(stamped("turn")) == newer


@pytest.mark.parametrize("source", ["startup", "compact"])
def test_a_startup_or_a_compaction_does_not_move_a_launched_sessions_beginning(conn, source):
    launched(conn)
    mine = write(ago_s=100)
    heard(stamped("ready", source=source), ago_s=50)
    assert looked(stamped("turn")) == mine


@pytest.mark.parametrize("fields", [
    {"target": "headless"},
    {"fork_of": "r0"},
    {"preset_kind": "project", "preset_name": "alpha", "project_key": "lead"},
])
def test_a_headless_launch_a_fork_and_a_projects_launch_have_none(conn, fields):
    launched(conn, **fields)
    write(ago_s=10)
    assert looked(stamped("turn")) is None


def test_a_launch_with_a_comms_name_is_read_under_it(conn):
    launched(conn, preset_kind="project", preset_name="alpha", project_key="alpha",
             identity="planner@alpha")
    write("alpha", ago_s=10)
    mine = write("planner", ago_s=10)
    assert looked(stamped("turn")) == mine


def test_a_session_started_from_inside_the_launched_one_has_none(conn, monkeypatch):
    launched(conn)
    write(ago_s=10)
    monkeypatch.setattr(listeners, "endpoint_id", lambda: ELSEWHERE)
    assert looked(stamped("turn", SECOND)) is None
    assert looked(stamped("turn")) is None


def test_an_id_the_launch_was_never_told_stops_and_reads_no_transcript(conn, monkeypatch):
    launched(conn)
    write(ago_s=10)
    monkeypatch.setattr(modules, "load", lambda name, **_: pytest.fail(f"loaded {name}"))
    assert looked(stamped("turn", SECOND)) is None


def test_a_launch_notes_gives_no_notes_dir_has_none(conn, monkeypatch):
    launched(conn)
    write(ago_s=10)
    homeless = SimpleNamespace(state=modules.PRESENT, reason="", api=SimpleNamespace(
        handoffs_dir=lambda path, *, create=False, override=None: None))
    monkeypatch.setattr(modules, "available", lambda name: name == "notes")
    monkeypatch.setattr(modules, "load", lambda name, interface=None: homeless)
    assert looked(stamped("turn")) is None


# -- two seats, one file name --------------------------------------------------------------


def test_a_name_two_seats_can_hold_is_the_seats_whose_whole_name_it_is(conn):
    launched(conn, "r1", session_id=FIRST, name="lead")
    launched(conn, "r2", session_id=SECOND, name="lead-2")
    lead_own = write("lead", ago_s=100)
    shared = write("lead-2", ago_s=10)
    assert shared.name == handoffs.file_name("lead", DAY, 2)
    assert looked(stamped("turn", SECOND, "r2")) == shared
    assert looked(stamped("turn", FIRST, "r1")) == lead_own


def test_a_counted_name_is_the_seats_own_when_no_launch_has_the_other_name(conn):
    launched(conn)
    write(count=1, ago_s=100)
    second = write(count=2, ago_s=10)
    assert looked(stamped("turn")) == second


# -- a session started by hand -------------------------------------------------------------


@pytest.mark.parametrize("source", ["startup", "resume", "clear"])
def test_a_session_started_by_hand_begins_at_the_ready_this_endpoint_heard(source):
    heard(by_hand("ready", source=source), ago_s=50)
    write("planner", ago_s=100)
    assert looked(by_hand("turn")) is None
    mine = write("planner", 2, ago_s=10)
    assert looked(by_hand("turn")) == mine


def test_a_session_by_hand_this_endpoint_heard_no_start_of_has_none():
    write("planner", ago_s=10)
    assert looked(by_hand("turn")) is None
    heard(by_hand("ready", source="compact"), ago_s=50)
    heard(by_hand("ready", source="fork"), ago_s=50)
    assert looked(by_hand("turn")) is None


def test_a_session_by_hand_with_no_name_has_none():
    heard(by_hand("ready", name=None, source="startup"), ago_s=50)
    write("planner", ago_s=10)
    assert looked(by_hand("turn", name=None)) is None


# -- what a turn's end costs ---------------------------------------------------------------


def test_a_turns_end_with_no_new_handoff_loads_nothing_opens_none_and_writes_nothing(
        conn, monkeypatch):
    launched(conn)
    path = write(ago_s=2000)
    listen_ready.observe(stamped("ready", source="startup"))
    before = conn.execute("PRAGMA data_version").fetchone()
    monkeypatch.setattr(modules, "load", lambda name, **_: pytest.fail(f"loaded {name}"))
    monkeypatch.setattr(store, "_writing", lambda conn: pytest.fail("wrote the launch log"))
    real_open = open

    def opened(file, *args, **kwargs):
        assert os.fspath(file) != str(path), "opened a handoff"
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr("builtins.open", opened)
    monkeypatch.setattr("io.open", opened)
    listen_handoff.describe(stamped("turn"))
    listen_handoff.describe(stamped("gone"))
    assert conn.execute("PRAGMA data_version").fetchone() == before


def test_with_no_launch_log_none_is_made():
    listen_handoff.describe(stamped("turn"))
    heard(by_hand("ready", source="startup"), ago_s=50)
    listen_handoff.describe(by_hand("turn"))
    assert not store.path().exists()


def test_a_look_that_fails_raises_nothing_and_is_logged_once(conn, monkeypatch, caplog):
    launched(conn)

    def broken(*args, **kwargs):
        raise OSError("the words of a fault")

    monkeypatch.setattr(handoffs, "handoffs", broken)
    for _ in range(3):
        assert listen_handoff.describe(stamped("turn")) is None
    assert [r.getMessage() for r in caplog.records] == [
        f"the look for a handoff of claude session {FIRST} failed: OSError"]


def test_an_event_with_no_session_id_is_passed_over():
    for kind in ("ready", "turn", "gone"):
        assert listen_handoff.describe(stamped(kind, None, source="startup")) is None
    assert listen_handoff._started == {}
