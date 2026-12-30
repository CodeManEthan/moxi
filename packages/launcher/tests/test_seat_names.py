"""Seats' comms names (`seat_names`): `api.seat_name`, the read of whose name a name is and
under which name a launch went, and the launch check that refuses an agent a seat's name
typed for a launch of its own."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import exit as exits
from moxi import modules, terminal
from moxi import store as core_store
from moxi.config import ConfigError

import launcher_fake_turns as fake_turns
from moxi_launcher import (api, cli, first, pagehandlers, presets, queue, seat_names, slots,
                           store, targets)
from moxi_launcher.api import ChildMark, LaunchRequest, ReplayRequest
from moxi_launcher.counting import QUEUE_RUN_ENV

SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
BRIEF = "Read the design and start the build."
SEATS = """
[seat.planner]
harness = "claude"
identity = "planner"

[seat.builder]
harness = "claude"
identity = "builder"
scope = "team"

[seat.unnamed]
harness = "claude"

[project.kestrel]
harness = "claude"
"""


def write_presets(text: str) -> None:
    where = presets.path()
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_text(text, encoding="utf-8")


def stored(rid: str, identity: str | None, scope: str | None = None) -> None:
    """A launch row under `rid` that took `identity` in `scope`."""
    conn = store.connect()
    try:
        store.insert(conn, request_id=rid, by="ann", harness="claude", target="headless",
                     cwd=os.getcwd(), values={"identity": identity or "",
                                              "scope": scope or ""},
                     argv=["claude"], env={}, posture="", preset_kind="seat",
                     preset_name="planner", identity=identity, scope=scope,
                     session_id=SID)
    finally:
        conn.close()


def written(rid: str = "r1") -> bool:
    if not store.path().exists():
        return False
    conn = store.connect(create=False)
    try:
        return store.get(conn, rid) is not None
    finally:
        conn.close()


# -- the read ---------------------------------------------------------------------------------


@pytest.fixture
def seats():
    write_presets(SEATS)


def test_a_name_no_seat_takes_answers_none_and_opens_no_log(seats):
    assert api.seat_name("kestrel") is None
    assert api.seat_name("someone", request_id="r1") is None
    assert not store.path().exists()


def test_a_project_presets_drawn_name_is_no_seats_name(seats):
    for drawn in ("kestrel-lead", "kestrel-helper", "kestrel-worker-1"):
        assert api.seat_name(drawn) is None


def test_a_seat_that_sets_no_identity_takes_no_name(seats):
    assert api.seat_name("unnamed") is None


def test_no_request_id_reads_unlaunched(seats):
    for none in (None, ""):
        assert api.seat_name("planner", request_id=none) == api.SeatName(
            ("planner",), "unlaunched", None)


def test_an_id_with_no_log_or_no_row_reads_unknown(seats):
    assert api.seat_name("planner", request_id="r1") == api.SeatName(
        ("planner",), "unknown", None)
    stored("r2", "planner")
    assert api.seat_name("planner", request_id="r1").launched_as == "unknown"


def test_the_launch_that_took_the_name_reads_same(seats):
    stored("r1", "planner")
    assert api.seat_name("planner", request_id="r1") == api.SeatName(
        ("planner",), "same", "planner")


def test_a_launch_under_another_name_reads_other_with_that_name(seats):
    stored("r1", "builder", "team")
    assert api.seat_name("planner", request_id="r1") == api.SeatName(
        ("planner",), "other", "builder@team")


def test_a_launch_that_took_no_name_reads_other_with_none(seats):
    stored("r1", None)
    assert api.seat_name("planner", request_id="r1") == api.SeatName(
        ("planner",), "other", None)


def test_a_scoped_seats_name_is_its_name_in_its_scope_only(seats):
    assert api.seat_name("builder", "team") == api.SeatName(("builder",), "unlaunched")
    assert api.seat_name("builder@team") == api.SeatName(("builder",), "unlaunched")
    assert api.seat_name("builder") is None
    assert api.seat_name("builder", "other") is None
    assert api.seat_name("planner", "team") is None
    stored("r1", "builder", "other")
    assert api.seat_name("builder", "team", "r1") == api.SeatName(
        ("builder",), "other", "builder@other")


def test_two_seats_with_one_name_are_both_named(seats):
    write_presets(SEATS + '\n[seat.lead]\nharness = "claude"\nidentity = "planner"\n')
    assert api.seat_name("planner").seats == ("lead", "planner")


@pytest.mark.parametrize("where", ["preset", "defaults"])
def test_a_seat_in_the_global_scope_is_its_bare_name(where):
    scope = 'scope = "global"\n'
    write_presets(("[defaults]\n" + scope if where == "defaults" else "")
                  + '[seat.planner]\nharness = "claude"\nidentity = "planner"\n'
                  + (scope if where == "preset" else ""))
    stored("r1", "planner", "global")
    for asked in (None, "", "global"):
        assert api.seat_name("planner", asked, "r1") == api.SeatName(
            ("planner",), "same", "planner")
    assert api.seat_name("planner@global", None, "r1").launched_as == "same"


def test_a_broken_presets_file_raises_config_error():
    write_presets("[seat.planner\n")
    with pytest.raises(ConfigError):
        api.seat_name("planner")


def test_a_busy_log_raises_busy(seats, monkeypatch):
    stored("r1", "planner")

    def busy(*, timeout=1.0, env=None):
        raise store.Busy("the launch log is busy: database is locked")

    monkeypatch.setattr(store, "reading", busy)
    with pytest.raises(api.Busy):
        api.seat_name("planner", request_id="r1")


def test_a_log_a_newer_launcher_wrote_raises_store_too_new(seats):
    stored("r1", "planner")
    conn = store.connect(create=False)
    try:
        conn.execute(f"PRAGMA user_version = {len(store.STEPS) + 1}")
    finally:
        conn.close()
    with pytest.raises(core_store.StoreTooNew):
        api.seat_name("planner", request_id="r1")


def test_interface_10_offers_the_read():
    modules.reset()
    try:
        found = modules.load("launcher", interface=10)
        assert found.ok and found.api is api and found.api.seat_name is api.seat_name
    finally:
        modules.reset()


# -- the launch check -------------------------------------------------------------------------


def _fake_comms(asked: list):
    def identity_state(name, scope=None, *, timeout_s: float = 2.0):
        asked.append((name, scope))
        return SimpleNamespace(qualified=name, state="free", holder=None, module=None,
                               reason=None, registered=False)

    return SimpleNamespace(identity_state=identity_state, HEADLESS=frozenset({"codex"}),
                           CODEX_RESUME=True, BIND_WAIT=5.0,
                           ENDS_ON_BIND_TIMEOUT=frozenset({"claude", "codex"}))


@pytest.fixture
def comms(monkeypatch, seats):
    """comms installed as a stand-in answering every name free; the asks it was given."""
    asked: list = []
    fake = _fake_comms(asked)
    monkeypatch.setattr(slots, "links", lambda name: name == "comms")
    monkeypatch.setattr(presets, "comms_api", lambda: fake)
    monkeypatch.setattr(first, "turns_api", lambda quiet=False: None)
    fake_turns.hide(monkeypatch)
    monkeypatch.delenv(QUEUE_RUN_ENV, raising=False)
    return asked


@pytest.fixture
def work(tmp_path) -> Path:
    path = tmp_path / "work"
    path.mkdir()
    return path


class Asker:
    """Stands in for the core's agent test, which names no harness inside a test run:
    `harness` is its answer, `calls` how often it was asked."""

    def __init__(self, monkeypatch, harness: str | None):
        self.harness, self.calls = harness, 0
        monkeypatch.setattr(terminal, "agent", self)

    def __call__(self, view=None, run=None):
        self.calls += 1
        return self.harness


@pytest.fixture
def agent(monkeypatch) -> Asker:
    return Asker(monkeypatch, "claude")


@pytest.fixture
def person(monkeypatch) -> Asker:
    return Asker(monkeypatch, None)


def request(work: Path, *, seat: str | None = None, project_preset: str | None = None,
            rid: str = "r1", **typed) -> LaunchRequest:
    return LaunchRequest(seat=seat, project_preset=project_preset,
                         typed={"brief": BRIEF, **typed}, cwd=str(work), request_id=rid,
                         session_id=SID, actor="ann")


def codes(refusals) -> list[str]:
    return [refused.code for refused in refusals]


def test_an_agents_launch_typing_a_seats_name_is_refused(comms, agent, work):
    with pytest.raises(seat_names.SeatNameTaken) as raised:
        api.launch(request(work, identity="planner"))
    refused = raised.value
    assert api.exit_code(refused) == exits.REFUSED and refused.code == "seat-name"
    assert refused.row == "identity"
    assert refused.problem == "planner is the name of seat planner"
    assert refused.hint == ("launch it with: moxi launcher run --seat planner, "
                            "or pick another name")
    assert not written() and not targets.runs_dir().exists()
    assert comms == []


def test_check_lists_the_refusal_alone_and_asks_comms_nothing(comms, agent, work):
    [refused] = api.check(request(work, identity="planner"))
    assert refused.code == "seat-name" and refused.exit_code == exits.REFUSED
    assert comms == [] and not written()


def test_the_refusal_names_the_qualified_name_and_the_first_seat(comms, agent, work):
    write_presets(SEATS + '\n[seat.architect]\nharness = "claude"\nidentity = "builder"\n'
                  'scope = "team"\n')
    [refused] = api.check(request(work, identity="builder", scope="team"))
    assert refused.problem == "builder@team is the name of seat architect"
    assert refused.hint.startswith("launch it with: moxi launcher run --seat architect,")


def test_the_cli_prints_the_refusal_in_order_and_exits_3(comms, agent, work, capsys,
                                                       monkeypatch):
    monkeypatch.chdir(work)
    code = cli.main(["run", "--identity", "planner", "--brief", BRIEF])
    err = capsys.readouterr().err
    assert code == exits.REFUSED
    problem = err.index("planner is the name of seat planner")
    assert err.index("launch it with: moxi launcher run --seat planner, or pick another "
                     "name") > problem
    assert not store.path().exists() or not written()


def test_the_queue_stamp_on_a_command_job_makes_the_process_an_agents(
        comms, person, work, monkeypatch):
    monkeypatch.setenv(QUEUE_RUN_ENV, "q-1")
    assert codes(api.check(request(work, identity="planner"))) == ["seat-name"]
    monkeypatch.setenv(QUEUE_RUN_ENV, "")
    assert api.check(request(work, identity="planner")) == []


def test_a_name_in_another_scope_is_not_the_seats(comms, agent, work):
    assert api.check(request(work, identity="planner", scope="team")) == []
    assert api.check(request(work, identity="builder")) == []
    assert agent.calls == 0


def test_an_agents_launch_through_the_seat_goes_through(comms, agent, work):
    assert api.check(request(work, seat="planner")) == []
    assert api.check(request(work, seat="planner", identity="planner")) == []
    assert agent.calls == 0


def test_a_launch_through_one_seat_typing_anothers_name_is_refused(comms, agent, work):
    write_presets(SEATS + '\n[seat.reviewer]\nharness = "claude"\nidentity = "reviewer"\n')
    [refused] = api.check(request(work, seat="reviewer", identity="planner"))
    assert refused.code == "seat-name" and refused.seat == "planner"


def test_a_name_a_preset_or_defaults_gives_goes_through(comms, agent, work):
    write_presets(SEATS + '\n[project.borrowed]\nharness = "claude"\nidentity = "planner"\n')
    assert api.check(request(work, project_preset="borrowed")) == []
    write_presets('[defaults]\nidentity = "planner"\n' + SEATS)
    assert api.check(request(work)) == []
    assert agent.calls == 0


def test_a_project_preset_that_draws_a_seats_name_goes_through(comms, agent, work):
    # No project: the preset's own name is the stem, so `planner` draws `planner-lead`.
    write_presets(SEATS + '\n[seat.lead]\nharness = "claude"\nidentity = "planner-lead"\n'
                  '\n[project.planner]\nharness = "claude"\n')
    found = presets.resolve(presets.Request(project_preset="planner", cwd=str(work)))
    assert found.identity == "planner-lead" and found.sources["identity"] == presets.FILLED
    assert api.check(request(work, project_preset="planner")) == []
    assert agent.calls == 0


def test_a_persons_launch_goes_through(comms, person, work):
    assert api.check(request(work, identity="planner")) == []
    assert person.calls == 1


def test_the_command_home_copies_goes_through_for_a_person(comms, person, work,
                                                           monkeypatch):
    body = {"values": {"harness": "claude", "target": "terminal", "cwd": str(work),
                       "identity": "planner", "brief": BRIEF}}
    _, command = pagehandlers.launch_request(body, "r1")
    assert command[:3] == ["moxi", "launcher", "run"] and "--identity=planner" in command
    checked = []

    def launch(request, **kw):
        checked.append(api.check(request))
        return SimpleNamespace(exit_code=exits.OK, line="checked", outcome=None)

    monkeypatch.setattr(api, "launch", launch)
    assert cli.main(command[2:]) == exits.OK
    assert checked == [[]] and person.calls == 1


def test_a_process_whose_walk_cant_go_on_is_a_persons(comms, work, monkeypatch):
    # The core's agent test itself, from a run whose process has ended and carries no
    # tool marks: the walk can't read it, and goes no further.
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    assert child.wait() == 0
    real = terminal.agent
    calls = []

    def walked(view=None, run=None):
        calls.append(1)
        return real(None, terminal.Run(child.pid, "", "", None))

    monkeypatch.setattr(terminal, "agent", walked)
    assert api.check(request(work, identity="planner")) == []
    assert calls == [1]


@pytest.fixture
def launched(comms):
    """A launch row that typed the seat's name, made by a person."""
    stored("r0", "planner")
    conn = store.connect(create=False)
    try:
        return store.get(conn, "r0")
    finally:
        conn.close()


@pytest.mark.parametrize("make", [
    lambda row: ReplayRequest(row, relaunch_of=row.request_id, request_id="r1"),
    lambda row: ReplayRequest(row, resume_of=row.request_id, request_id="r1"),
    lambda row: ReplayRequest(row, resume_of=row.request_id, request_id="r1", slot="3"),
    lambda row: ReplayRequest(row, fork_of=SID, request_id="r1"),
], ids=["relaunch", "resume", "restore", "fork"])
def test_a_replay_an_agent_makes_is_not_refused(launched, agent, make):
    replay = make(launched)
    assert "seat-name" not in codes(api.check(replay))
    typed = SimpleNamespace(identity="planner", scope=None,
                            sources={"identity": presets.TYPED})
    assert seat_names.refusal(replay, typed, {}) is None
    assert agent.calls == 0


def test_a_child_launch_is_not_refused(comms, agent, work):
    child = LaunchRequest(typed={"identity": "planner", "brief": BRIEF}, cwd=str(work),
                          request_id="r1", child=ChildMark(of=SID, name="probe",
                                                           lifetime="until-report"))
    assert "seat-name" not in codes(api.check(child))
    assert agent.calls == 0


def test_a_queue_run_under_a_seats_name_is_not_refused(comms, agent, work, monkeypatch):
    # The queue's request, as its tick builds it: the preset by name and only its typed
    # rows, whoever runs the tick.
    monkeypatch.setenv(QUEUE_RUN_ENV, "q-1")
    run = LaunchRequest(seat="planner", typed={"model": "opus", "brief": BRIEF},
                        cwd=str(work), request_id="r1", actor="ann")
    assert api.check(run) == []
    assert agent.calls == 0


def test_a_queue_job_types_no_identity():
    assert "identity" not in queue.TYPED_ROWS
    assert "scope" not in queue.TYPED_ROWS


def test_a_launch_asked_on_home_is_not_refused(comms, agent, work):
    page = LaunchRequest(typed={"identity": "planner", "brief": BRIEF}, cwd=str(work),
                         request_id="r1", from_page=True)
    assert api.check(page) == []
    assert agent.calls == 0


def test_the_agent_is_asked_only_when_every_earlier_question_answers_yes(comms, agent,
                                                                          work):
    api.check(request(work))
    api.check(request(work, identity="someone"))
    api.check(request(work, seat="planner", identity="planner"))
    assert agent.calls == 0
    api.check(request(work, identity="planner"))
    assert agent.calls == 1


def test_a_broken_presets_file_adds_no_refusal_of_the_check(comms, agent, work,
                                                           monkeypatch):
    def broken(*a, **k):
        raise ConfigError(presets.path(), "seat", "is broken", "fix it")

    monkeypatch.setattr(presets, "read", broken)
    resolved = SimpleNamespace(identity="planner", scope=None,
                               sources={"identity": presets.TYPED})
    assert seat_names.refusal(request(work, identity="planner"), resolved, {}) is None
    assert agent.calls == 0
