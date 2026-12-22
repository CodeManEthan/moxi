"""A queued check's asks of the launcher's command count (`queue_count`): the order of
its calls around the check lock's wait, a lane's placement the count declines, a run
sent back to waiting after a granted rejoin, an interrupted wait, and the runs that ask
nothing. Two tests run against the launcher's real interface 8 on the test's own store."""

from __future__ import annotations

import os
import sys
import uuid
from contextlib import ExitStack
from types import SimpleNamespace

import pytest
from moxi import proc
from test_check import PASS, ROUND, build, declare, ran, repo  # noqa: F401 -- fixtures

from moxi_rounds import check_line, checking, queue_count, sending
from moxi_rounds.errors import Refused

STAMP = "MOXI_LAUNCHER_QUEUE_RUN"


class FakeLauncher:
    """Interface 8 as a list of the calls made: `leave` is what `leave_count` answers,
    `rejoins` what `rejoin_count` answers in turn, its last kept."""

    QUEUE_RUN_ENV = STAMP

    def __init__(self, *, leave: str = "out", rejoins: tuple[str, ...] = ("rejoined",)):
        self.calls: list[str] = []
        self.leave = leave
        self.rejoins = list(rejoins)
        self.on_leave = None

    def leave_count(self, request_id, *, pid, created, waits_on, env=None):
        assert (request_id, pid, waits_on) == ("req-1", os.getpid(), "the check lock")
        self.calls.append("leave")
        if self.on_leave is not None:
            self.on_leave()
        return SimpleNamespace(outcome=self.leave, words=f"waits for {waits_on} outside")

    def rejoin_count(self, request_id, *, pid, created, holding, env=None):
        self.calls.append(f"rejoin:{holding}")
        outcome = self.rejoins.pop(0) if len(self.rejoins) > 1 else self.rejoins[0]
        return SimpleNamespace(outcome=outcome,
                               words="has its place; waits to rejoin" if outcome == "wait"
                               else ("rejoined after 1 s" if outcome == "rejoined" else ""))

    def end_count_wait(self, request_id, *, pid, created, env=None):
        self.calls.append("end")
        return SimpleNamespace(outcome="ended", words="")


@pytest.fixture
def fake(monkeypatch):
    found = FakeLauncher()
    monkeypatch.setattr(queue_count, "_launcher", lambda: found)
    monkeypatch.setattr(queue_count, "_sleep", lambda _wait_s: None)
    monkeypatch.setenv(STAMP, "req-1")
    return found


def watch_runs(monkeypatch, calls: list[str]) -> None:
    """Add `slot:<wait>` and `run` to `calls` as the check takes a place and runs."""
    slot, run_held = check_line.slot, checking.run_held

    def slot_seen(*args, **options):
        calls.append(f"slot:{options.get('wait', True)}")
        return slot(*args, **options)

    def run_seen(*args, **options):
        calls.append("run")
        return run_held(*args, **options)

    monkeypatch.setattr(check_line, "slot", slot_seen)
    monkeypatch.setattr(checking, "run_held", run_seen)


# -- the order of the calls -----------------------------------------------------------------


def test_a_waiting_check_tries_leaves_waits_rejoins_then_runs(build, declare, holder, fake,
                                                              monkeypatch):
    path, _tree, _made = build
    declare(PASS)
    held = holder(checking.lock_file())
    fake.on_leave = held.stdin.close
    fake.rejoins = ["wait", "wait", "rejoined"]
    watch_runs(monkeypatch, fake.calls)
    said: list[str] = []

    done = checking.check(ROUND, "B1", by="coder", say=said.append)

    assert done.passed and len(ran(path)) == 1
    assert fake.calls == ["slot:False", "leave", "slot:True", "rejoin:True", "rejoin:True",
                          "rejoin:True", "run"]
    assert said.count("has its place; waits to rejoin") == 1
    assert "waits for the check lock outside" in said and "rejoined after 1 s" in said


def test_a_check_that_takes_its_place_at_once_asks_nothing(build, declare, fake,
                                                           monkeypatch):
    declare(PASS)
    watch_runs(monkeypatch, fake.calls)

    assert checking.check(ROUND, "B1", by="coder").passed
    assert fake.calls == ["slot:False", "run"]


def test_an_interrupted_wait_ends_its_count_wait(build, declare, holder, fake):
    path, _tree, _made = build
    declare(PASS)
    held = holder(checking.lock_file())

    def say(line: str) -> None:
        if line.startswith("waiting for the machine's check lock"):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        checking.check(ROUND, "B1", by="coder", say=say)
    held.stdin.close()
    assert fake.calls == ["leave", "end"]
    assert ran(path) == []


# -- the runs that ask nothing -----------------------------------------------------------


def test_with_no_stamp_or_no_launcher_or_no_wait_there_is_no_count(fake, monkeypatch):
    assert queue_count.found() is not None
    assert queue_count.found(wait=False) is None
    assert queue_count.found({}) is None
    monkeypatch.delenv(STAMP)
    assert queue_count.found() is None
    monkeypatch.setenv(STAMP, "req-1")
    monkeypatch.setattr(queue_count, "_launcher", lambda: None)
    assert queue_count.found() is None
    assert fake.calls == []


def test_with_no_stamp_a_waiting_check_asks_nothing(build, declare, holder, fake,
                                                    monkeypatch):
    declare(PASS)
    monkeypatch.delenv(STAMP)
    held = holder(checking.lock_file())
    said: list[str] = []

    def say(line: str) -> None:
        said.append(line)
        held.stdin.close()

    assert checking.check(ROUND, "B1", by="coder", say=say).passed
    assert fake.calls == []
    assert said[0].startswith("waiting for the machine's check lock")
    assert said[1].startswith("got the check lock after ")


def test_no_wait_asks_nothing(build, declare, holder, fake):
    declare(PASS)
    held = holder(checking.lock_file())

    with pytest.raises(Refused):
        checking.check(ROUND, "B1", by="coder", wait=False)
    held.stdin.close()
    assert fake.calls == []


def test_a_check_sent_to_a_named_lane_asks_nothing(fake, monkeypatch, tmp_path):
    result = (0, 0.0, tmp_path / "out", object(), {})
    monkeypatch.setattr(checking, "_on_lane", lambda *_args, **_kwargs: result)
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=[],
                           timeout_s=1.0, lanes=("far",))
    held = checking._Held(name="p/r", step="check", count=queue_count.found())

    with ExitStack() as keep:
        assert checking._choose(found, "fix", held=held, keep=keep, settings={},
                                lane="far") == result
    assert fake.calls == []


# -- lanes ---------------------------------------------------------------------------------


def coordinate(monkeypatch, tmp_path, count, *, answers: list, local_at: float,
               away=lambda: None, finish=None) -> dict:
    """Run the plain coordinated wait on a fake clock with one lane, `far`, whose poll
    reads `answers` in turn, until `local_at`, when the local place is taken."""
    clock = [0.0]
    seen: dict = {"made": [], "shut": [], "away": 0, "restored": 0, "left": 0}

    class Poll:
        def __init__(self, _name, _machine, _request, *, say=None):
            seen["made"].append(clock[0])
            self.answer_by = None
            self.lane = {"host": "far-test"}
            self.is_shut = False

        def ask(self, now=None):
            self.answer_by = now + 1.0

        def read(self, _until):
            self.answer_by = None
            return ("placed", "") if answers and answers.pop(0) else None

        def finish(self, **_options):
            return finish()

        def close(self):
            if not self.is_shut:
                self.is_shut = True
                seen["shut"].append(clock[0])

    def place_away(*_args):
        seen["away"] += 1
        return away()

    def restore(*_args, **_options):
        seen["restored"] += 1
        return tmp_path / "ticket.json"

    result = (0, 0.0, tmp_path / "out", object(), {})
    monkeypatch.setattr(checking, "_monotonic", lambda: clock[0])
    monkeypatch.setattr(checking, "_sleep", lambda wait_s: clock.__setitem__(
        0, clock[0] + wait_s))
    monkeypatch.setattr(sending, "PollSession", Poll)
    monkeypatch.setattr(checking, "_lane_request", lambda *_args, **_kwargs: (
        {}, [], {"host": "far-test", "connect_timeout_s": 1}))
    monkeypatch.setattr(checking, "_lane_argv", lambda *_args, **_kwargs: ([], []))
    monkeypatch.setattr(checking, "_local_coordinated", lambda *_args, **_kwargs: (
        result if clock[0] >= local_at else None))
    monkeypatch.setattr(checking, "_restore_ticket", restore)
    monkeypatch.setattr(check_line, "take", lambda *_args: tmp_path / "ticket.json")
    monkeypatch.setattr(check_line, "own_lanes", lambda *_args, **_kwargs: ("far",))
    monkeypatch.setattr(check_line, "place_away", place_away)
    monkeypatch.setattr(check_line, "tickets", lambda *_args: [])
    monkeypatch.setattr(check_line, "lane_owners", lambda *_args: {})
    monkeypatch.setattr(check_line, "_shared_state", lambda *_args: ())
    monkeypatch.setattr(check_line, "ticket_at", lambda *_args: None)
    monkeypatch.setattr(check_line, "release_lanes", lambda *_args: True)
    monkeypatch.setattr(check_line, "leave", lambda *_args: seen.__setitem__(
        "left", seen["left"] + 1))
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=[],
                           timeout_s=1.0, lanes=("far",))
    held = checking._Held(name="p/r", step="check", count=count)
    with ExitStack() as keep:
        assert checking._coordinated_choose(
            found, "fix", held=held, keep=keep, settings={}, initial_why=[],
            one_cycle=False) == result
    return seen


@pytest.mark.parametrize("back", ["no-away", "not-ready"])
def test_a_run_sent_back_to_waiting_after_a_granted_rejoin_leaves_again(
        fake, monkeypatch, tmp_path, back):
    count = queue_count.found()
    count.leave()

    def not_ready():
        raise sending.NotReady("far", "lane far not ready", "fix")

    seen = coordinate(monkeypatch, tmp_path, count, answers=[True], local_at=10.0,
                      away=(lambda: None) if back == "no-away" else (
                          lambda: tmp_path / "away.json"),
                      finish=not_ready)

    assert fake.calls == ["leave", "rejoin:False", "leave"]
    assert seen["away"] == 1
    assert seen["restored"] == (1 if back == "not-ready" else 0)


def test_a_check_with_lanes_leaves_the_count_before_its_coordinated_wait(
        fake, holder, monkeypatch, tmp_path):
    held_lock = holder(checking.lock_file())
    watch_runs(monkeypatch, fake.calls)
    result = (0, 0.0, tmp_path / "out", object(), {})

    def coordinated(*_args, initial_why, **_options):
        fake.calls.append("coordinated")
        assert initial_why
        return result

    monkeypatch.setattr(checking, "_coordinated_choose", coordinated)
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path, argv=[],
                           timeout_s=1.0, lanes=("far",))
    held = checking._Held(name="p/r", step="check", count=queue_count.found())

    with ExitStack() as keep:
        assert checking._choose(found, "fix", held=held, keep=keep, settings={},
                                lane=None) == result
    held_lock.stdin.close()
    assert fake.calls == ["slot:False", "leave", "coordinated"]


def test_a_local_run_on_the_coordinated_path_rejoins_before_it_holds_its_place_and_runs(
        fake, monkeypatch, tmp_path):
    count = queue_count.found()
    count.leave()
    fake.rejoins = ["wait", "rejoined"]
    watch_runs(monkeypatch, fake.calls)
    now_held = checking._now_held

    def held_seen(held):
        fake.calls.append("held")
        now_held(held)

    monkeypatch.setattr(checking, "_now_held", held_seen)
    found = checking._Look(unmet=[], worktree=tmp_path, scratch=tmp_path,
                           argv=[sys.executable, "-c", "pass"], timeout_s=60.0,
                           lanes=("far",))
    held = checking._Held(name="p/r", step="check", count=count)
    ticket = check_line.take(checking.lock_file(),
                             checking._coordinated_fields(found, held))

    with ExitStack() as keep:
        done = checking._local_coordinated(
            found, "fix", held=held, keep=keep, ticket=ticket, output=None,
            limits=held.limits(), line_state=[None],
            close=lambda: fake.calls.append("close"),
            on_wait=lambda *_args: fake.calls.append("wait"),
            on_taken=lambda _taken: fake.calls.append("taken"))

    assert done is not None and done[0] == 0
    assert fake.calls == ["leave", "close", "rejoin:True", "rejoin:True", "held", "close",
                          "taken", "run"]


def me() -> tuple[int, float]:
    found = proc.identity(os.getpid())
    assert found is not None
    return found.pid, found.started


def launcher_api():
    """The launcher's API at interface 8, loaded the way rounds loads it."""
    from moxi import modules

    found = modules.load("launcher", interface=queue_count.LAUNCHER_INTERFACE)
    if not found.ok:
        pytest.skip(f"the launcher can't be loaded at interface 8: {found.reason}")
    return found.api


@pytest.fixture
def queue_store():
    """The launcher's own store in the test's fenced state folder, and `caps(...)` to set
    the figures its count reads in the test's own launcher config."""
    from moxi import cli

    api = launcher_api()

    def caps(figures: dict) -> None:
        for key, value in figures.items():
            assert cli.main(["config", "set", "launcher", key, str(value)]) == 0

    conn = api.store.connect()
    try:
        yield SimpleNamespace(conn=conn, caps=caps, jobs=api.queue_store, store=api.store)
    finally:
        conn.close()


def running_job(found, name: str):
    """A command job running in `found`'s store, its launch row's process this one."""
    conn, jobs, store = found.conn, found.jobs, found.store
    settings = {"command": True, "argv": ["sleep", "60"], "harness": ["command"],
                "target": "headless", "cwd": "/work/here", "one_per": "repo"}
    job = jobs.add(conn, job_id=name, by="test", work="command", harness="command",
                   chain=name, notify=None, cwd="/work/here", brief="", settings=settings)
    request_id = str(uuid.uuid4())
    store.insert(conn, request_id=request_id, by="test", harness="command",
                 target="headless", cwd=job.cwd, values={}, argv=["sleep", "60"], env={},
                 posture="")
    pid, started = me()
    store.set_facts(conn, request_id, pid=pid, pid_started=started)
    running = jobs.update(conn, job.seq, state="running", request_id=request_id,
                          entry="command", runs=[{"n": 1, "request_id": request_id,
                                                  "entry": "command", "harness": "command"}],
                          counting={"count_apart": False, "count_wait": None})
    assert running is not None
    return running


def reread(found, job):
    return found.jobs.get(found.conn, job.seq)


def event_kinds(found, job) -> list[str]:
    return [event.kind for event in found.jobs.events(found.conn, job.seq)]


def test_a_lane_placement_the_full_count_declines_is_asked_again_and_wants_nothing(
        queue_store, monkeypatch, tmp_path):
    queue_store.caps({"queue.commands_max": 1, "queue.run_waits_max": 1})
    running_job(queue_store, "other")
    job = running_job(queue_store, "this")
    monkeypatch.setenv(STAMP, job.request_id)
    said: list[str] = []
    count = queue_count.found(say=said.append)
    count.leave()
    assert reread(queue_store, job).settings["count_wait"]["counted"] is False

    seen = coordinate(monkeypatch, tmp_path, count, answers=[True, False, False],
                      local_at=40.0)

    mark = reread(queue_store, job).settings["count_wait"]
    assert "wants_in_since" not in mark
    assert seen["away"] == 0 and seen["left"] == 0
    assert seen["made"][0] == 0.0 and seen["made"][1] >= checking.LANE_RECONNECT_S
    assert seen["shut"][0] < checking.LANE_RECONNECT_S
    assert said.count("lane far placed it, but the queue's command count is full; the "
                      "lane is asked again in 30 s") == 1


def test_with_both_caps_at_0_a_waiting_check_is_today_s_and_the_queue_holds_no_event(
        queue_store, build, declare, holder, monkeypatch):
    path, _tree, _made = build
    declare(PASS)
    job = running_job(queue_store, "this")
    before = event_kinds(queue_store, job)
    monkeypatch.setenv(STAMP, job.request_id)
    held = holder(checking.lock_file())
    said: list[str] = []

    def say(line: str) -> None:
        said.append(line)
        held.stdin.close()

    assert checking.check(ROUND, "B1", by="coder", say=say).passed
    assert len(said) == 2
    assert said[0] == (f"waiting for the machine's check lock, held by pid {held.own_pid}; "
                       "0 ahead of you")
    assert said[1].startswith("got the check lock after ")
    assert event_kinds(queue_store, job) == before
    assert "count_wait" not in {key for key, value in
                                reread(queue_store, job).settings.items() if value}
    assert len(ran(path)) == 1


def test_the_launcher_offers_interface_8_with_the_stamp_s_name():
    assert launcher_api().QUEUE_RUN_ENV == STAMP
