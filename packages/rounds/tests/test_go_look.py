"""The go look follows only started rounds and shares a clock across wake-ups."""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

from moxi_rounds import (driving, go_look, going, ideas, listener, log, opening,
                         queue_read, standing, state)
from moxi_rounds import settings as own
from moxi_rounds.cli import main

NAME = "shed/cut-list"
START = "2026-01-02T12:00:00Z"
START_S = datetime.fromisoformat(START).timestamp()


@pytest.fixture
def work(add_project, tmp_path, monkeypatch):
    notes_dir = tmp_path / "notes"
    add_project("shed", notes_root=notes_dir)
    round_dir = notes_dir / "rounds" / "cut-list"
    opening.open_round(NAME, description="Write a cut list", by="designer",
                       idea=ideas.PERSON, at=START)
    found = SimpleNamespace(round_dir=round_dir, jobs=(), access=going.Queue(),
                            launches=())
    monkeypatch.setattr(going, "queue_access", lambda: found.access)
    monkeypatch.setattr(queue_read, "read", lambda since, *, launches=False:
                        queue_read.Read(queue_read.READ, found.jobs, found.launches))

    def give_go():
        ideas.go(NAME, words_=ideas.Words("Yes, go.", "comms:17", typed=False),
                 by="designer", at=START)

    found.give_go = give_go
    found.events = lambda: log.read_round(log.round_log(round_dir))
    return found


def test_first_queue_request_waits_for_a_lane_and_the_minute_gate(work):
    go_look.look(now_s=START_S)
    assert [event["type"] for event in work.events()] == ["round.opened"]
    work.give_go()
    work.access = going.Queue("no queue lane takes design work")
    go_look.look(now_s=START_S + 60)
    assert not any(event["type"] == "go.tried" for event in work.events())

    work.access = going.Queue()
    go_look.look(now_s=START_S + 119)
    assert not any(event["type"] == "go.tried" for event in work.events())
    go_look.look(now_s=START_S + 120)
    go_look.look(now_s=START_S + 180)
    tries = [event for event in work.events() if event["type"] == "go.tried"]
    assert [(event["number"], event["how"]) for event in tries] == [(1, "queue")]
    assert (work.round_dir / going.BRIEF).is_file()


@pytest.mark.parametrize(("job_state", "access", "kind", "line"), [
    ("waiting", going.Queue(), "waiting", "not started yet, every lane is busy"),
    ("waiting", going.Queue("the queue is off", enabled=False), "unavailable",
     f"not started yet, the queue is off. Take it here: moxi rounds go {NAME} --here"),
    ("held", going.Queue(), "held", "Job draft-1 is held by planner. Reason: paused. "
     "To lift the hold: moxi launcher queue release draft-1"),
    ("launching", going.Queue(), "running",
     "not started yet, job draft-1 runs and has yet to claim the design"),
    ("failed", going.Queue(), "ended", "job draft-1 failed without a design (paused)"),
    ("waiting", going.Queue("no queue lane takes design work"), "unavailable",
     f"not started yet, no queue lane takes design work. Take it here: moxi rounds go "
     f"{NAME} --here"),
])
def test_queue_standing(work, job_state, access, kind, line):
    work.give_go()
    work.access = access
    work.jobs = ({"round": NAME, "step": going.DESIGN, "job_id": "draft-1",
                  "state": job_state, "held_by": "planner", "reason": "paused"},)
    folded = state.fold(work.events())
    read = queue_read.read(START, launches=True)
    got = standing.work_of(folded, NAME, work.round_dir, read, settings=own.load(), now=START)
    assert (got.kind, got.line) == (kind, line)
    assert standing.of(folded, NAME, work.round_dir, now=START, read=read) == [line]


def test_wakeups_run_the_look_with_the_driver_and_sweep_off(work, monkeypatch):
    calls = []
    monkeypatch.setattr(go_look, "look", lambda **kw: calls.append(kw))
    monkeypatch.setattr(driving, "_any_wanted", lambda *args, **kwargs: False)
    monkeypatch.setattr(driving.later_look, "look", lambda **kw: None)
    assert driving._drive_due((), settings=own.load(), comms=None, start=False) == (
        [], [], None)
    assert len(calls) == 1

    monkeypatch.setattr(own, "load", lambda: {"sweep.at_start": False})
    listener.ready(object())
    assert len(calls) == 2


def test_show_and_go_wake_the_look(work, monkeypatch):
    calls = []
    monkeypatch.setattr(go_look, "look", lambda **kw: calls.append(kw))
    assert main(["go", NAME, "--said", "Yes, go."]) == 0
    assert main(["show", NAME]) == 0
    assert len(calls) == 2
