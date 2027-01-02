"""The go look follows only started rounds and shares a clock across wake-ups."""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_rounds import (acts, api, connector, driving, go_look, going, ideas, listing,
                         listener, log, opening, queue_read, standing, state, step_workers,
                         write)
from moxi_rounds import settings as own
from moxi_rounds.cli import main

NAME = "shed/cut-list"
START = "2026-01-02T12:00:00Z"
START_S = datetime.fromisoformat(START).timestamp()
SESSION = "0123456789abcdef"


@pytest.fixture
def work(add_project, tmp_path, monkeypatch):
    notes_dir = tmp_path / "notes"
    add_project("shed", notes_root=notes_dir)
    round_dir = notes_dir / "rounds" / "cut-list"
    opening.open_round(NAME, description="Write a cut list", by="designer",
                       idea=ideas.PERSON, at=START)
    found = SimpleNamespace(round_dir=round_dir, jobs=(), access=going.Queue(),
                            launches=())
    monkeypatch.setattr(go_look, "_comms", lambda: None)
    monkeypatch.setattr(going, "queue_access", lambda: found.access)
    monkeypatch.setattr(queue_read, "read", lambda since, *, launches=False:
                        queue_read.Read(queue_read.READ, found.jobs, found.launches))

    def give_go(**origin):
        ideas.go(NAME, words_=ideas.Words("Yes, go.", "comms:17", typed=False),
                 by="designer", at=START, origin=origin)

    found.give_go = give_go
    found.events = lambda: log.read_round(log.round_log(round_dir))
    return found


def job(job_id, job_state, **fields):
    return {"round": NAME, "step": going.DESIGN, "job_id": job_id, "state": job_state,
            **fields}


def at(minutes):
    return log.stamp(START_S + 60 * minutes)


def look(minutes, **kwargs):
    go_look.look(now_s=START_S + 60 * minutes, **kwargs)


def tried(work):
    return [event for event in work.events() if event["type"] == "go.tried"]


def told(work):
    return [event for event in work.events() if event["type"] == "go.told"]


def claim(work, *, launch=None):
    fields = {"step": going.DESIGN, "role": "designer", "session": SESSION,
              "act": "design-act"}
    if launch is not None:
        fields["launch"] = launch
    log.append(log.round_log(work.round_dir), "step.claimed", fields, by="designer", at=START)


class Comms:
    def __init__(self, monkeypatch, **deliveries):
        monkeypatch.setattr(go_look, "_comms", lambda: self)
        self.deliveries = deliveries
        self.checked = []
        self.sent = []
        self.rings = []
        self.ring_states = iter(["rung"])
        self.linked = True
        self.check_ring = lambda: None

    def owner(self, session_id):
        assert session_id == SESSION
        return SimpleNamespace(identity="caller")

    def queue_owner(self):
        return "queuekeeper"

    def tell(self, module, sender, key, to, text, *, dry_run=False):
        assert (module, sender) == ("rounds", "rounds")
        [name] = to
        delivery = self.deliveries.get(name, "unbound")
        if dry_run:
            self.checked.append(name)
        else:
            self.sent.append((name, text, key))
            assert delivery in {"live", "unchecked", "waiting", "held-cold"}
        return SimpleNamespace(sends=[SimpleNamespace(
            state="would-send" if dry_run else "sent",
            deliveries={name: delivery} if delivery else {})])

    def chat_link(self, identity):
        assert identity == "voice"
        return SimpleNamespace(linked=self.linked)

    def ring_chat(self, *, by, what, identity):
        self.check_ring()
        self.rings.append((by, what, identity))
        return SimpleNamespace(state=next(self.ring_states))


def test_failed_job_gets_one_fresh_brief_then_waits_for_a_new_go(work, monkeypatch):
    work.give_go()
    look(0)
    first = step_workers.queued_steps(state.fold(work.events()))[0].brief
    work.jobs = (job("draft-1", "failed", ended_at=at(1), reason="stopped before claim"),)
    look(1)
    fresh = step_workers.queued_steps(state.fold(work.events()))[0].brief
    assert fresh != first
    assert "This is the second try." in (work.round_dir / fresh).read_text(encoding="utf-8")
    assert "stopped before claim" in (work.round_dir / fresh).read_text(encoding="utf-8")
    look(2)
    assert len(tried(work)) == 2
    work.jobs += (job("draft-2", "failed", ended_at=at(3), reason="session exited"),)
    look(3)
    look(4)
    assert [(one["number"], one.get("job")) for one in tried(work)] == [(1, None), (2, "draft-1")]
    [notice] = told(work)
    assert notice["what"] == "stuck" and "session exited" in notice["message"]
    assert api.operator_items()["stuck"][0]["round"] == NAME
    monkeypatch.setattr(going, "_origin", lambda caller, chat: {})
    going.go(NAME, words_=ideas.Words("Try again.", "comms:18", typed=False),
             by="designer", caller=acts.NO_SESSION, at=at(5))
    assert tried(work)[-1]["number"] == 1
    assert tried(work)[-1]["said"] == "Try again."
    assert [one["type"] for one in work.events()].count("round.started") == 1
    assert api.operator_items()["stuck"] == []
    work.jobs += (job("draft-3", "failed", ended_at=at(6)),)
    look(6)
    assert tried(work)[-1]["number"] == 2
    assert "said" not in tried(work)[-1]


def test_configured_try_limit_and_no_send_when_delivery_map_is_missing(work, monkeypatch):
    comms = Comms(monkeypatch, caller=None, queuekeeper=None)
    work.give_go(session=SESSION)
    look(0)
    settings = dict(own.load().values)
    settings["go.tries"] = 1
    work.jobs = (job("draft-1", "failed", ended_at=at(1)),)
    look(1, settings=settings)
    assert len(tried(work)) == 1
    assert comms.checked == ["caller", "queuekeeper"]
    assert comms.sent == []
    assert "comms could not confirm delivery" in told(work)[0]["message"]


def test_unknown_delivery_word_passes_over_the_recipient_and_rings_the_chat(work,
                                                                             monkeypatch):
    comms = Comms(monkeypatch, queuekeeper="operator")
    work.give_go(chat="voice")
    work.access = going.Queue("no queue lane takes design work")
    look(0)
    assert comms.checked == ["queuekeeper"]
    assert comms.sent == []
    assert comms.rings == [(go_look.ACTOR, go_look.RING_LINE, "voice")]
    [row] = api.operator_items()["stuck"]
    assert "comms could not confirm delivery" in row["text"]


@pytest.mark.parametrize(("delivery", "reason"), [
    ("unbound", "its lead has no session"),
    (None, "comms could not confirm delivery"),
    ("no names", "comms could not confirm delivery"),
    ("no comms", "comms is not installed"),
])
def test_no_session_is_reported_only_for_confirmed_unbound_delivery(work, monkeypatch,
                                                                     delivery, reason):
    if delivery != "no comms":
        comms = Comms(monkeypatch, queuekeeper=delivery)
        if delivery == "no names":
            monkeypatch.setattr(comms, "queue_owner", lambda: "")
    work.give_go()
    work.access = going.Queue("no queue lane takes design work")
    look(0)
    [notice] = told(work)
    assert notice["to"] == []
    assert notice["message"].endswith(f". {reason}.")


def test_live_claim_notifies_then_dead_session_gets_a_fresh_request(work, monkeypatch):
    comms = Comms(monkeypatch, caller="live", reader="unchecked")
    settings = dict(own.load().values)
    settings["defaults.landed_to"] = ["reader"]
    work.give_go(session=SESSION)
    look(0, settings=settings)
    claim(work, launch="request-1")
    work.jobs = (job("draft-1", "running", run_ids=["request-1"]),)
    work.launches = ({"request_id": "request-1", "live": True, "session_id": SESSION},)
    look(1, settings=settings)
    look(2, settings=settings)
    assert [one[0] for one in comms.sent] == ["caller", "reader"]
    assert all("Started: Write a cut list." in one[1] for one in comms.sent)
    work.jobs = (job("draft-1", "failed", run_ids=["request-1"], ended_at=at(3)),)
    work.launches = ()
    look(3, settings=settings)
    assert [one["number"] for one in tried(work)] == [1, 2]
    assert [one["what"] for one in told(work)] == ["started"]


def test_waiting_and_launching_have_separate_clocks(work, monkeypatch):
    comms = Comms(monkeypatch, queuekeeper="live")
    launches = []
    monkeypatch.setattr(going, "launch_at", lambda job_id: launches.append(job_id) or at(11))
    work.give_go()
    look(0)
    work.jobs = (job("draft-1", "waiting"),)
    look(9)
    assert comms.sent == []
    look(10)
    assert len(comms.sent) == 1 and "every lane is busy" in comms.sent[-1][1]
    work.jobs = (job("draft-1", "launching"),)
    look(11)
    look(20)
    assert len(comms.sent) == 1
    look(21)
    look(22)
    assert len(comms.sent) == 2 and "has yet to claim" in comms.sent[-1][1]
    assert launches == ["draft-1"] * 4
    assert len(tried(work)) == 1


def test_live_recipient_wins_over_early_held_names_and_chat_retries_outside_lock(work,
                                                                              monkeypatch):
    comms = Comms(monkeypatch, caller="held-cold", planner="unbound",
                  reviewer="waiting", queuekeeper="unchecked")
    comms.ring_states = iter(["too-soon", "rung"])
    comms.check_ring = lambda: write.look(write.Where(
        "shed", work.round_dir.parent, "cut-list"), wait_s=0)
    work.give_go(chat="voice")
    # A chat has no giving session. The round and project can still have their own leads.
    log.append(log.round_log(work.round_dir), "lead.changed", {"lead": "planner"},
               by="designer", at=START)
    homes = go_look.folders.homes

    def with_lead(settings):
        found, errors = homes(settings)
        return [replace(home, lead="reviewer") for home in found], errors

    monkeypatch.setattr(go_look.folders, "homes", with_lead)
    work.jobs = (job("draft-1", "waiting"),)
    work.access = going.Queue("the queue is off", enabled=False)
    look(0)
    look(1)
    look(2)
    assert comms.checked == ["planner", "reviewer", "queuekeeper"]
    assert len(comms.sent) == 1
    assert comms.sent[0][0] == "queuekeeper"
    assert "the queue is off" in comms.sent[0][1]
    assert f"moxi rounds go {NAME} --here" in comms.sent[0][1]
    assert comms.rings == [(go_look.ACTOR, go_look.RING_LINE, "voice")] * 2
    assert [one["to"] for one in told(work)] == [["queuekeeper"], ["chat:voice"]]
    assert api.operator_items()["stuck"] == []


def test_held_recipient_and_landed_copy_leave_notice_in_list_and_startup(work, monkeypatch):
    comms = Comms(monkeypatch, caller="held-cold", watcher="unchecked")
    settings = dict(own.load().values)
    settings["defaults.landed_to"] = ["watcher"]
    work.give_go(session=SESSION)
    work.jobs = (job("draft-1", "held", reason="leave this with the planner"),)
    look(0, settings=settings)
    assert [one[0] for one in comms.sent] == ["caller", "watcher"]
    assert "moxi rounds mark shed/cut-list --lead caller" in comms.sent[0][1]
    held = "Job draft-1 is held by hand in the queue. Reason: leave this with the planner."
    assert held in comms.sent[0][1]
    assert "moxi launcher queue release draft-1" in comms.sent[0][1]
    assert comms.sent[0][1].count("held by") == 1
    waiting = listing.waiting(settings=settings, now=START, read_git=False)
    assert "stuck after a go:" in listing.waiting_as_text(waiting)
    items = api.operator_items()
    [row] = items["stuck"]
    assert row["round"] == NAME
    assert "comms is holding the notice" in row["text"]
    lines, _ = connector.section_lines(items, START, lambda line: line)
    assert any(line.startswith(f"Stuck: {NAME}.") for line in lines)
    monkeypatch.setattr(standing, "_alive", lambda *args: True)
    claim(work)
    assert listing.waiting(settings=settings, now=START, read_git=False).stuck == ()


def test_quiet_unverified_claim_gets_a_notice_and_no_retry(work, monkeypatch):
    work.give_go(chat="voice")
    comms = Comms(monkeypatch)
    comms.linked = False
    monkeypatch.setattr(standing, "_alive", lambda *args: None)
    claim(work)
    look(30)
    assert tried(work) == []
    assert comms.sent == comms.rings == []
    assert "last sign" in told(work)[0]["message"]
    assert "its lead has no session" in told(work)[0]["message"]
    assert "the chat could not be reached" in told(work)[0]["message"]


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
    ("held", going.Queue(), "held", "Job draft-1 is held by hand in the queue. "
     "Reason: paused. To lift the hold: moxi launcher queue release draft-1"),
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
                  "state": job_state, "reason": "paused"},)
    folded = state.fold(work.events())
    read = queue_read.read(START, launches=True)
    got = standing.work_of(folded, NAME, work.round_dir, read, settings=own.load(), now=START)
    assert (got.kind, got.line) == (kind, line)
    assert standing.of(folded, NAME, work.round_dir, now=START, read=read) == [line]


#: The fields `stage_jobs` returns for one queue job.
STAGE_JOB_FIELDS = (
    "job_id", "state", "work_dir", "round", "stage", "step", "ended_at", "reason",
    "requeues", "requeue_at", "run_ids", "brief_round", "brief_stage",
)


def stage_job(reason):
    """One held job as the launcher's `stage_jobs` returns it."""
    return {
        "job_id": "draft-1",
        "state": "held",
        "work_dir": "/work/cut-list",
        "round": NAME,
        "stage": None,
        "step": going.DESIGN,
        "ended_at": None,
        "reason": reason,
        "requeues": 0,
        "requeue_at": None,
        "run_ids": [],
        "brief_round": None,
        "brief_stage": None,
    }


@pytest.mark.parametrize("reason", ["paused", None])
def test_a_held_job_is_held_by_hand_in_the_queue(work, reason):
    row = stage_job(reason)
    assert tuple(row) == STAGE_JOB_FIELDS
    work.give_go()
    work.jobs = (row,)
    folded = state.fold(work.events())
    read = queue_read.read(START, launches=True)
    release = "moxi launcher queue release draft-1"
    line = "Job draft-1 is held by hand in the queue"
    if reason:
        line += f". Reason: {reason}"
    line += f". To lift the hold: {release}"
    got = standing.work_of(folded, NAME, work.round_dir, read, settings=own.load(),
                           now=START)
    assert (got.kind, got.line) == ("held", line)
    assert standing.of(folded, NAME, work.round_dir, now=START, read=read) == [line]
    look(0)
    [notice] = told(work)
    assert notice["what"] == "stuck"
    assert line in notice["message"]
    assert notice["message"].count("held by") == 1
    if reason is None:
        assert "Reason:" not in notice["message"]
        assert "no reason recorded" not in notice["message"]


def test_ready_in_a_fresh_home_writes_nothing(write_config):
    write_config("[sweep]\nat_start = false\narmed = false\n")
    home = Path(os.environ["MOXI_ROUNDS_HOME"])

    def snapshot():
        return {str(path.relative_to(home)): (None if path.is_dir() else path.read_bytes())
                for path in sorted(home.rglob("*"))}

    before = snapshot()
    listener.ready(object())
    assert snapshot() == before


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
