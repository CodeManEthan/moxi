"""What the notice pass treats as stuck: started, free, and untouched for the set time."""

from types import SimpleNamespace

import pytest
from test_notice_timer import FakeComms, settings

from moxi_rounds import (flows, listing, log, needs, notice_timer, notices, opening, queue_file,
                         queue_read)
from moxi_rounds import state as states
from moxi_rounds.errors import RoundsError

AT = "1970-01-01T00:00:00Z"
STEP = 15 * 60
WAIT = 60 * 60
NAME = "proj-a/work"


def event(n, type_, **fields):
    return {"v": 1, "n": n, "at": AT, "actor": "planner", "type": type_, **fields}


def opened(flow="fix", *, lead="lead-a", steps=None):
    return event(1, "round.opened", description="a round", flow=flow, lead=lead,
                 steps=flows.BUILT_IN[flow] if steps is None else steps)


def stage(n, stage_id="B1", *, after=(), needs_=()):
    body = {"id": stage_id, "repo": "proj-a", "branch": "work"}
    if after:
        body["after"] = list(after)
    if needs_:
        body["needs"] = list(needs_)
    return event(n, "stage.declared", **body)


def commissioned(n, stage_id="B1", **extra):
    return event(n, "build.commissioned", stage=stage_id, repo="proj-a", branch="work",
                 base="b" * 40, target="main", builder="coder", **extra)


def fold(*events):
    return states.fold(events)


def check(stage_id="B1", *, step="check", then=None, reason="a check is owed",
          causes=(), stage=None):
    nxt = then if then is not None else f"moxi rounds check {NAME} {stage_id}"
    return {"step": step, "stage": stage_id if stage is None else stage, "state": "waiting",
            "why": reason, "waits": [{"reason": reason, "fix": nxt}], "then": [nxt],
            "causes": list(causes)}


class World:
    """Open rounds the pass reads, with the launcher, git and the merge queue stubbed."""

    def __init__(self, monkeypatch, *, launcher="stub"):
        self.states = {}
        self.groups = {}
        self.jobs = []
        self.launches = []
        self.queues = {}
        self.commits = {}
        self.broken = set()
        self.project_blind = set()
        self.next_reads = []
        monkeypatch.setattr(notice_timer, "_close_installed", lambda **_kwargs: None)
        monkeypatch.setattr(notice_timer, "_start_ready", lambda **_kwargs: None)
        monkeypatch.setattr(notice_timer, "_lander_retries", lambda **_kwargs: None)
        monkeypatch.setattr(notice_timer.folders, "homes", self._homes)
        monkeypatch.setattr(notice_timer.folders, "slugs", self._slugs)
        monkeypatch.setattr(notice_timer.showing, "show", self._show)
        monkeypatch.setattr(notice_timer.next_step, "groups_of", self._next)
        monkeypatch.setattr(notice_timer.open_builds, "read",
                            lambda *_args, **_kwargs: SimpleNamespace(builds=()))
        monkeypatch.setattr(notice_timer.queue_file, "read", self._queue)
        monkeypatch.setattr(notice_timer, "_commit_time", self._commit)
        if launcher == "stub":
            monkeypatch.setattr(notice_timer, "_read_launcher",
                                lambda _since: (tuple(self.jobs), tuple(self.launches)))
        elif launcher == "absent":
            monkeypatch.setattr(queue_read.modules, "available", lambda _name: False)
        elif launcher == "old":
            monkeypatch.setattr(queue_read.modules, "available", lambda _name: True)
            monkeypatch.setattr(queue_read.modules, "load", lambda *_args, **_kwargs:
                                SimpleNamespace(ok=False, reason="older than interface 7"))
        else:
            def stage_jobs(_since):
                raise OSError("busy")

            api = SimpleNamespace(stage_jobs=stage_jobs, running=lambda: ())
            monkeypatch.setattr(queue_read.modules, "available", lambda _name: True)
            monkeypatch.setattr(queue_read.modules, "load", lambda *_args, **_kwargs:
                                SimpleNamespace(ok=True, api=api))

    def add(self, name, state, *groups):
        self.states[name] = state
        if groups:
            self.groups[name] = list(groups)
        return self

    def scan(self, at, comms, **kwargs):
        return notice_timer.scan(settings=settings(), comms=comms, clock=lambda: at,
                                 **kwargs)

    def _homes(self, _settings):
        projects = dict.fromkeys(name.split("/", 1)[0] for name in self.states)
        return [SimpleNamespace(project=project,
                                rounds_dir=SimpleNamespace(project=project))
                for project in projects], []

    def _slugs(self, rounds_dir):
        project = rounds_dir.project
        return [name.split("/", 1)[1] for name in self.states
                if name.split("/", 1)[0] == project]

    def _show(self, name, **_kwargs):
        if name in self.broken:
            raise RoundsError(f"{name}: the log can't be read")
        return SimpleNamespace(
            name=name, state=self.states[name], project_lead=None,
            register=None,
            register_unreadable="the project log can't be read"
            if name in self.project_blind else None,
            round_dir=f"/rounds/{name}", unreadable=None)

    def _next(self, found, **_kwargs):
        self.next_reads.append(found.name)
        return self.groups.get(found.name, [])

    def _queue(self, repo, env=None):
        found = self.queues.get(repo)
        if found is None:
            return queue_file.Queue(repo)
        if isinstance(found, Exception):
            raise found
        return found

    def _commit(self, repo, branch):
        found = self.commits.get((repo, branch))
        if isinstance(found, Exception):
            raise found
        return found


def drive(world, comms, until=WAIT, start=0):
    written = []
    at = start
    while at <= until:
        written.append(world.scan(at, comms))
        at += STEP
    return written


def texts(comms):
    return [call[4] for call in comms.calls]


def told(comms, *needles):
    body = "\n".join(texts(comms))
    for needle in needles:
        assert needle in body
    return body


def quiet(comms, written):
    assert comms.calls == []
    assert notices.TOLD not in [one["event"] for batch in written for one in batch]


def plant(name=NAME, scope="B1", *, at=0, confirmed=3500, identity="free-1",
          step="build"):
    notices.append({"event": notices.FREE, "id": identity, "name": name, "scope": scope,
                    "step": step, "confirmed": log.stamp(confirmed)}, now=at)


def job(state="running", *, name=NAME, stage="B1", work_dir=None, ended_at=None):
    return {"job_id": "job-1", "state": state, "round": name, "stage": stage,
            "work_dir": work_dir, "ended_at": ended_at, "step": None}


def test_an_open_build_is_told_and_a_stage_nobody_started_is_not(monkeypatch):
    world = World(monkeypatch)
    world.add("proj-a/bare", fold(opened(), stage(2)), check())
    bare = FakeComms()
    quiet(bare, drive(world, bare))

    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    comms = FakeComms()
    drive(world, comms)
    told(comms, "1 stage is stuck", f"{NAME} B1", "untouched since", "Next:")
    assert all("proj-a/bare" not in text for text in texts(comms))


def test_a_recorded_start_whose_commission_is_ready_is_told_and_one_that_is_not_is_not(
        monkeypatch):
    world = World(monkeypatch)
    waiting = fold(opened(flow="full"), stage(2),
                   event(3, "stage.start_set", stage="B1", builder="coder"))
    world.add("proj-a/waiting", waiting, check())
    held = FakeComms()
    quiet(held, drive(world, held))

    ready = fold(opened(), stage(2),
                 event(3, "stage.start_set", stage="B1", builder="coder"))
    world.add(NAME, ready, check())
    comms = FakeComms()
    drive(world, comms)
    told(comms, f"{NAME} B1")


def test_a_claimed_step_is_told_a_round_never_worked_is_not_and_retro_is_not(monkeypatch):
    user = [*flows.BUILT_IN["full"], {"step": "audit", "by": "worker"}]
    world = World(monkeypatch)
    world.add("proj-a/idle", fold(opened(flow="full", steps=user)))
    idle = FakeComms()
    quiet(idle, drive(world, idle))

    claimed = fold(opened(flow="full", steps=user),
                   event(2, "step.claimed", step="audit"),
                   event(3, "step.claimed", step="retro"))
    world.add(NAME, claimed, check(None, step="audit", then="do the audit", stage=None))
    comms = FakeComms()
    drive(world, comms)
    body = told(comms, f"{NAME}:", "do the audit")
    assert "retro" not in body


def test_a_frozen_design_starts_verify_design_and_a_finished_design_is_not_told(monkeypatch):
    frozen = fold(opened(flow="full"),
                  event(2, "design.frozen", version=1, digest="d" * 64))
    world = World(monkeypatch)
    world.add(NAME, frozen, check(None, step="verify-design", then="read the design",
                                  stage=None))
    comms = FakeComms()
    drive(world, comms)
    told(comms, "read the design")
    subjects = [call[5].get("heads_up") for call in comms.calls]
    assert "proj-a/work stuck at verify-design" in subjects
    assert "proj-a/work stuck at design" not in subjects


def test_a_switch_the_lead_owes_is_told_once_its_build_has_landed(monkeypatch):
    declared = fold(opened(), stage(2))
    landed = fold(opened(), stage(2), commissioned(3),
                  event(4, "finish.done", stage="B1"))
    switch = SimpleNamespace(id="N1", stage="B1")
    monkeypatch.setattr(notice_timer.next_step, "switch_steps",
                        lambda _state, **_kwargs: ((switch, SimpleNamespace(by="lead")),))
    world = World(monkeypatch)
    world.add("proj-a/open", declared, check("B1", step="switch N1", then="mark it"))
    early = FakeComms()
    quiet(early, drive(world, early))

    world.states.pop("proj-a/open")
    world.add(NAME, landed, check("B1", step="switch N1", then="mark it"))
    comms = FakeComms()
    drive(world, comms)
    told(comms, "mark it")
    subjects = [call[5].get("heads_up") for call in comms.calls]
    assert "proj-a/work B1 stuck at switch N1" in subjects


def test_an_open_job_a_launch_and_a_queued_member_hold_it_and_a_handed_back_member_does_not(
        monkeypatch):
    built = fold(opened(), stage(2), commissioned(3, worktree="/tmp/stall-wt"))
    world = World(monkeypatch)
    world.add(NAME, built, check(then="moxi rounds check proj-a/work B1"))
    world.jobs.append(job())
    busy = FakeComms()
    quiet(busy, drive(world, busy))

    world.jobs.clear()
    world.launches.append({"cwd": "/tmp/stall-wt"})
    launched = FakeComms()
    drive(world, launched)
    quiet(launched, [drive(world, launched)[-1]])

    world.launches.clear()
    world.queues["proj-a"] = SimpleNamespace(
        member=lambda _name, _stage: SimpleNamespace(state=queue_file.IN_BATCH),
        events=[])
    queued = FakeComms()
    quiet(queued, drive(world, queued))

    world.queues["proj-a"] = SimpleNamespace(
        member=lambda _name, _stage: SimpleNamespace(state=queue_file.LEFT), events=[])
    comms = FakeComms()
    drive(world, comms)
    told(comms, f"{NAME} B1")


def test_a_build_commissioned_on_another_machine_is_not_told(monkeypatch):
    away = fold(opened(), stage(2), commissioned(3, host="not-this-machine"))
    world = World(monkeypatch)
    world.add(NAME, away, check())
    comms = FakeComms()
    quiet(comms, drive(world, comms))
    assert notices.book().free == {}


def test_an_after_a_need_and_a_hold_keep_it_quiet_until_they_lift_and_then_the_wait_restarts(
        monkeypatch):
    held = fold(opened(), stage(2, after=("B0",)), stage(3, "B0"), commissioned(4))
    world = World(monkeypatch)
    world.add(NAME, held, check())
    comms = FakeComms()
    quiet(comms, drive(world, comms))
    world.states[NAME] = fold(opened(), stage(2, after=("B0",)), stage(3, "B0"),
                              commissioned(4), event(5, "finish.done", stage="B0"))
    drive(world, comms, until=WAIT + WAIT, start=WAIT + STEP)
    assert comms.calls == []
    drive(world, comms, until=WAIT + WAIT + WAIT, start=WAIT + WAIT)
    told(comms, f"{NAME} B1")

    needing = fold(opened(), stage(2, needs_=("other/round:B1",)), commissioned(3))
    world.add("proj-a/need", needing, check())
    monkeypatch.setattr(notice_timer.needs, "read",
                        lambda _need, **_kwargs: needs.WAITING)
    waiting = FakeComms()
    quiet(waiting, drive(world, waiting))
    monkeypatch.setattr(notice_timer.needs, "read",
                        lambda _need, **_kwargs: needs.FINISHED)
    drive(world, waiting, until=WAIT + WAIT, start=WAIT + STEP)
    assert waiting.calls == []
    drive(world, waiting, until=WAIT + WAIT + WAIT, start=WAIT + WAIT)
    told(waiting, "proj-a/need B1")

    marked = fold(opened(), stage(2), commissioned(3),
                  event(4, "hold.marked", stage="B1", state=states.HELD, record="ptr"))
    world.add("proj-a/held", marked, check())
    on_hold = FakeComms()
    quiet(on_hold, drive(world, on_hold))
    world.states["proj-a/held"] = fold(
        opened(), stage(2), commissioned(3),
        event(4, "hold.marked", stage="B1", state=states.HELD, record="ptr"),
        event(5, "hold.marked", stage="B1", state=states.RELEASED, record="ptr"))
    drive(world, on_hold, until=WAIT + WAIT, start=WAIT + STEP)
    assert on_hold.calls == []
    drive(world, on_hold, until=WAIT + WAIT + WAIT, start=WAIT + WAIT)
    told(on_hold, "proj-a/held B1")


def test_an_open_question_restarts_the_wait_and_the_answer_is_told_only_after_a_full_wait(
        monkeypatch):
    asked = fold(opened(), stage(2), commissioned(3),
                 event(4, "question.asked", id="Q1", text="Choose.", from_="design.md",
                       blocks=["B1"], state="open", asked_by="planner",
                       asked_at=AT))
    # `from` is a keyword; the event field is set below.
    asked = states.fold([
        opened(), stage(2), commissioned(3),
        {"v": 1, "n": 4, "at": AT, "actor": "planner", "type": "question.asked",
         "id": "Q1", "text": "Choose.", "from": "design.md", "blocks": ["B1"],
         "state": "open", "asked_by": "planner", "asked_at": AT}])
    world = World(monkeypatch)
    world.add(NAME, asked, check(causes=[{"kind": "question", "id": "Q1"}]))
    comms = FakeComms()
    drive(world, comms)
    assert comms.calls == []
    world.states[NAME] = states.fold([
        *asked.history,
        {"v": 1, "n": 5, "at": AT, "actor": "planner", "type": "question.answered",
         "id": "Q1", "record": "ptr"}])
    world.groups[NAME] = [check()]
    drive(world, comms, until=WAIT + WAIT - STEP, start=WAIT + STEP)
    assert comms.calls == []
    drive(world, comms, until=WAIT + WAIT + WAIT, start=WAIT + WAIT)
    told(comms, f"{NAME} B1")


def test_open_findings_with_no_fix_job_are_told(monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)),
              check(reason="sent back with 2 open findings",
                    then="queue a fix, or drop the build"))
    comms = FakeComms()
    drive(world, comms)
    told(comms, "sent back with 2 open findings", "queue a fix, or drop the build")


def test_each_kind_of_touch_starts_a_new_wait_and_an_act_does_not(monkeypatch):
    state = fold(opened(), stage(2), commissioned(3))
    world = World(monkeypatch)
    world.add(NAME, state, check(then="moxi rounds check proj-a/work B1"))

    def later(type_, **fields):
        state.history.append({"v": 1, "n": 9, "at": log.stamp(100), "actor": "planner",
                              "type": type_, **fields})

    later("act.agent", stage="B1")
    comms = FakeComms()
    drive(world, comms)
    told(comms, f"{NAME} B1")
    assert len(comms.calls) == 2

    later("check.ran", stage="B1")
    again = FakeComms()
    drive(world, again, until=WAIT + WAIT, start=WAIT + STEP)
    assert again.calls == []
    drive(world, again, until=WAIT + WAIT + WAIT, start=WAIT + WAIT)
    assert len(again.calls) == 2

    state.history.append({"v": 1, "n": 10, "at": log.stamp(WAIT + WAIT + 100),
                          "actor": "planner", "type": "finding.marked", "id": "B1." + "L" + "1"})
    third = FakeComms()
    drive(world, third, until=WAIT + WAIT + WAIT + WAIT, start=WAIT + WAIT + WAIT + STEP)
    assert third.calls == []


def test_a_commit_a_finished_job_and_a_queue_row_each_start_a_new_wait(monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    world.commits[("proj-a", "work")] = 50
    comms = FakeComms()
    drive(world, comms)
    assert comms.calls == []
    world.commits[("proj-a", "work")] = None
    drive(world, comms, until=WAIT + WAIT - STEP, start=WAIT + STEP)
    assert comms.calls == []
    drive(world, comms, until=WAIT + WAIT + WAIT, start=WAIT + WAIT)
    assert len(comms.calls) == 2

    world.jobs.append(job("done", ended_at=log.stamp(WAIT + WAIT + WAIT + 10)))
    drive(world, comms, until=WAIT + WAIT + WAIT + WAIT, start=WAIT + WAIT + WAIT + STEP)
    ended = len(comms.calls)
    drive(world, comms, until=2 * (WAIT + WAIT + WAIT), start=WAIT + WAIT + WAIT + WAIT)
    assert len(comms.calls) == ended + 2
    world.jobs.clear()


def test_a_swept_job_or_a_step_change_sends_no_second_notice(monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check(step="check"))
    comms = FakeComms()
    drive(world, comms)
    assert len(comms.calls) == 2
    world.groups[NAME] = [check(step="finish", then="moxi rounds finish proj-a/work B1")]
    drive(world, comms, until=WAIT + WAIT, start=WAIT + STEP)
    assert len(comms.calls) == 2
    assert notices.stalled_rows(NAME)[0]["step"] == "check"


def test_a_gap_with_no_pass_restarts_the_wait(monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    comms = FakeComms()
    world.scan(0, comms)
    drive(world, comms, until=86400, start=86400)
    assert comms.calls == []
    drive(world, comms, until=86400 + WAIT, start=86400 + STEP)
    told(comms, f"{NAME} B1")


def test_an_unreadable_launcher_merge_queue_log_or_git_tells_nothing_and_ends_nothing(
        monkeypatch, capsys):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    plant(confirmed=3500)
    world.queues["proj-a"] = OSError("broken")
    comms = FakeComms()
    world.scan(WAIT, comms)
    assert comms.calls == [] and "free-1" in notices.book().free
    assert "merge queue" in capsys.readouterr().err

    world.queues.clear()
    world.broken.add(NAME)
    world.scan(WAIT, comms)
    assert comms.calls == [] and "free-1" in notices.book().free
    assert "can't be read" in capsys.readouterr().err

    world.broken.clear()
    world.commits[("proj-a", "work")] = OSError("no git")
    world.scan(WAIT, comms)
    assert comms.calls == [] and "free-1" in notices.book().free
    assert "git can't be read" in capsys.readouterr().err


def test_a_project_log_that_cannot_be_read_tells_no_stage_and_ends_no_row(
        monkeypatch, capsys):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    plant()
    world.project_blind.add(NAME)
    comms = FakeComms()
    world.scan(WAIT, comms)
    assert comms.calls == [] and "free-1" in notices.book().free


def test_three_stalls_of_two_leads_are_one_message_to_the_owner_and_one_to_each_lead(
        monkeypatch):
    world = World(monkeypatch)
    for name, lead, stage_id in (("proj-a/one", "lead-a", "B1"),
                                 ("proj-a/two", "lead-a", "B2"),
                                 ("proj-a/three", "lead-b", "B3")):
        world.add(name, fold(opened(lead=lead), stage(2, stage_id),
                             commissioned(3, stage_id)), check(stage_id))
    comms = FakeComms()
    drive(world, comms)
    by_recipient = {}
    for call in comms.calls:
        by_recipient.setdefault(call[3][0], call[4])
    assert set(by_recipient) == {"owner-a", "lead-a", "lead-b"}
    assert by_recipient["owner-a"].count("\n- ") == 3
    assert by_recipient["lead-a"].count("\n- ") == 2
    assert by_recipient["lead-b"].count("\n- ") == 1
    assert "3 stages are stuck" in by_recipient["owner-a"]
    lead_call = next(call for call in comms.calls if call[3] == ("lead-a",))
    assert lead_call[5]["heads_up"] == "2 stages stuck"
    assert "heads_up" not in next(call[5] for call in comms.calls if call[3] == ("owner-a",))


def test_one_lead_who_is_the_owner_is_told_once(monkeypatch):
    world = World(monkeypatch)
    for stage_id in ("B1", "B2", "B3"):
        world.add(NAME, fold(opened(), *(stage(2 + n, stage_id) for n, stage_id in ()),
                             stage(2, "B1"), stage(3, "B2"), stage(4, "B3"),
                             commissioned(5, "B1"), commissioned(6, "B2"),
                             commissioned(7, "B3")),
                  check("B1"), check("B2"), check("B3"))
        break
    comms = FakeComms()
    comms.queue_owner = lambda: "lead-a"
    drive(world, comms)
    assert len(comms.calls) == 1
    assert comms.calls[0][3] == ("lead-a",)
    assert comms.calls[0][4].count("\n- ") == 3
    assert comms.calls[0][5]["heads_up"] == "3 stages stuck"
    assert comms.calls[0][5]["to_queue_owner"] is False


def test_a_pass_that_dies_before_the_send_sends_that_message_once_and_the_next_stall_once(
        monkeypatch):
    _dead_pass(monkeypatch, "die-before")


def test_a_pass_that_dies_after_the_send_records_it_and_does_not_send_it_again(monkeypatch):
    _dead_pass(monkeypatch, "die-after")


def test_comms_raising_sends_nothing_until_the_next_pass(monkeypatch):
    _dead_pass(monkeypatch, "raises")


def _dead_pass(monkeypatch, marker):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check("B1"))
    comms = FakeComms()
    comms.outcome["owner-a"] = marker
    comms.outcome["lead-a"] = marker
    for at in range(0, WAIT + 1, STEP):
        if at == STEP:
            world.add("proj-a/next", fold(opened(), stage(2, "B2"), commissioned(3, "B2")),
                      check("B2"))
        world.scan(at, comms)
    first = [call for call in comms.calls if "B1" in call[4] and "B2" not in call[4]]
    if marker == "die-after":
        assert {call[3] for call in first} == {("owner-a",), ("lead-a",)}
    else:
        assert first == []
        assert {one["recipient"] for one in notices.read() if one["event"] == notices.TOLD
                and any(stall["scope"] == "B1" for stall in one["stalls"])} == {
                    "owner-a", "lead-a"}
    comms.outcome.clear()
    for at in range(WAIT + STEP, WAIT + STEP + WAIT + 1, STEP):
        world.scan(at, comms)
    b1 = [call[3] for call in comms.calls if "B1" in call[4] and "B2" not in call[4]]
    b2 = [call[3] for call in comms.calls if "B2" in call[4]]
    assert sorted(b1) == [("lead-a",), ("owner-a",)]
    assert sorted(b2) == [("lead-a",), ("owner-a",)]


def test_a_stage_whose_only_jobs_are_held_is_not_told_and_is_marked_after_three_days(
        monkeypatch, tmp_path, add_project):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    world.jobs.append(job("held"))
    comms = FakeComms()
    drive(world, comms)
    quiet(comms, [world.scan(WAIT, comms)])
    assert notices.book().held
    assert notices.held_job_rows(NAME, now=log.stamp(notices.HELD_JOB_S - 1)) == []
    assert notices.held_job_rows(NAME, now=log.stamp(notices.HELD_JOB_S))[0]["scope"] == "B1"
    monkeypatch.undo()

    add_project("proj-a", notes_root=tmp_path / "notes")
    name = "proj-a/listed"
    opening.open_round(name, description="a round", by="planner", flow="fix")
    notices.append({"event": notices.JOB_HELD, "id": "held-listed", "name": name,
                    "scope": "B4"}, now=0)
    [listed] = [one for one in listing.rounds().rounds if one.name == name]
    assert listed.held_jobs[0]["scope"] == "B4"
    assert "B4 job held since" in listing.rounds_as_text(listing.rounds())


def test_no_launcher_still_tells_and_an_old_or_raising_one_tells_nothing_and_ends_nothing(
        monkeypatch, capsys):
    absent = World(monkeypatch, launcher="absent")
    absent.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    comms = FakeComms()
    drive(absent, comms)
    told(comms, f"{NAME} B1")

    old = World(monkeypatch, launcher="old")
    old.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    plant(identity="old-free")
    quiet_comms = FakeComms()
    old.scan(WAIT, quiet_comms)
    assert quiet_comms.calls == [] and "old-free" in notices.book().free
    assert "launcher" in capsys.readouterr().err

    raising = World(monkeypatch, launcher="raises")
    raising.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    plant(identity="raise-free", at=1)
    raising.scan(WAIT, quiet_comms)
    assert "raise-free" in notices.book().free
    assert quiet_comms.calls == []


def test_next_is_read_only_for_a_round_that_has_waited(monkeypatch):
    world = World(monkeypatch)
    world.add("proj-a/closed", fold(opened(), stage(2), commissioned(3),
                                    event(4, "round.closed")))
    world.add("proj-a/busy", fold(opened(), stage(2), commissioned(3)), check())
    world.add("proj-a/young", fold(opened(), stage(2), commissioned(3)), check())
    world.add("proj-a/stuck", fold(opened(), stage(2), commissioned(3)), check())
    world.jobs.append(job(name="proj-a/busy"))
    plant(name="proj-a/closed", identity="closed-free")
    plant(name="proj-a/busy", identity="busy-free")
    plant(name="proj-a/young", identity="young-free", at=3500, confirmed=3500)
    plant(name="proj-a/stuck", identity="stuck-free")
    world.scan(WAIT, FakeComms())
    assert world.next_reads == ["proj-a/stuck"]


def test_a_heads_up_is_left_off_when_comms_has_no_room_for_one_or_the_round_has_no_lead(
        monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(lead=None), stage(2), commissioned(3)), check())
    comms = FakeComms()
    drive(world, comms)
    assert len(comms.calls) == 1 and "heads_up" not in comms.calls[0][5]

    world.states[NAME] = fold(opened(), stage(2), commissioned(3))
    short = FakeComms()
    notices.append({"event": notices.ENDED, "id": next(iter(notices.book().free))}, now=0)
    for at in range(0, WAIT + 1, STEP):
        world.scan(at, short, interface=5)
    assert short.calls and all("heads_up" not in call[5] for call in short.calls)


class Killed(BaseException):
    """A pass killed outright, not a comms error the pass catches."""


@pytest.mark.parametrize("point", ["before-owner-send", "after-owner-send",
                                   "before-lead-told-row", "before-owner-sent-row"])
def test_a_pass_killed_at_any_point_of_the_sending_tells_owner_and_lead_once_each(
        monkeypatch, point):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check("B1"))
    comms = FakeComms()
    real_append, real_tell = notices.append, comms.tell
    armed = {"on": True}

    def kill():
        armed["on"] = False
        raise Killed()

    def append(event, **kwargs):
        if armed["on"] and point == "before-lead-told-row" and (
                event.get("event") == notices.TOLD and event.get("recipient") == "lead-a"):
            kill()
        if armed["on"] and point == "before-owner-sent-row" and (
                event.get("event") == notices.SENT):
            kill()
        return real_append(event, **kwargs)

    def tell(module, sender, key, to, text, **options):
        if armed["on"] and point == "before-owner-send" and to == ["owner-a"]:
            kill()
        found = real_tell(module, sender, key, to, text, **options)
        if armed["on"] and point == "after-owner-send" and to == ["owner-a"]:
            kill()
        return found

    monkeypatch.setattr(notice_timer.notices, "append", append)
    comms.tell = tell
    for at in range(0, 4 * WAIT + 1, STEP):
        try:
            world.scan(at, comms)
        except Killed:
            pass
    assert not armed["on"]
    assert sorted(call[3] for call in comms.calls) == [("lead-a",), ("owner-a",)]


def test_every_told_row_of_a_pass_is_written_before_the_first_send(monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check("B1"))
    comms = FakeComms()
    real_tell = comms.tell
    written_first = []

    def tell(module, sender, key, to, text, **options):
        written_first.append(sorted(one["recipient"] for one in notices.read()
                                    if one["event"] == notices.TOLD))
        return real_tell(module, sender, key, to, text, **options)

    comms.tell = tell
    drive(world, comms)
    assert written_first == [["lead-a", "owner-a"], ["lead-a", "owner-a"]]


def test_a_pass_writes_no_confirm_row_for_a_row_whose_step_is_unchanged(monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    comms = FakeComms()
    drive(world, comms, until=WAIT - STEP)
    assert comms.calls == []
    frees = [one for one in notices.read() if one["event"] == notices.FREE]
    assert len(frees) == 1
    [row] = notices.book().free.values()
    assert row.confirmed == log.stamp(WAIT - STEP)


def test_a_round_that_cannot_be_read_for_the_confirm_gap_restarts_its_wait(monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    plant(at=0, confirmed=0)
    world.broken.add(NAME)
    comms = FakeComms()
    for at in range(STEP, notices.CONFIRM_S + 1, STEP):
        world.scan(at, comms)
    assert notices.book().free["free-1"].confirmed == log.stamp(0)
    world.broken.clear()
    world.scan(notices.CONFIRM_S + STEP, comms)
    assert comms.calls == []
    assert "free-1" not in notices.book().free and len(notices.book().free) == 1


def test_a_pass_folds_the_stall_record_once(monkeypatch):
    world = World(monkeypatch)
    for name, stage_id in ((NAME, "B1"), ("proj-a/two", "B2")):
        world.add(name, fold(opened(), stage(2, stage_id), commissioned(3, stage_id)),
                  check(stage_id))
    comms = FakeComms()
    drive(world, comms, until=WAIT - STEP)
    reads = []
    real_read = notices.read
    monkeypatch.setattr(notices, "read", lambda **kwargs: reads.append(1) or real_read(**kwargs))
    world.scan(WAIT, comms)
    assert comms.calls and len(reads) == 1


def test_the_list_folds_the_stall_record_once(monkeypatch, tmp_path, add_project):
    add_project("proj-a", notes_root=tmp_path / "notes")
    for slug in ("one", "two", "three"):
        opening.open_round(f"proj-a/{slug}", description="a round", by="planner", flow="fix")
    reads = []
    real_read = notices.read
    monkeypatch.setattr(notices, "read", lambda **kwargs: reads.append(1) or real_read(**kwargs))
    assert len(listing.rounds().rounds) == 3
    assert len(reads) == 1


def test_a_job_or_launch_in_the_worktree_spelled_in_another_case_holds_it_where_case_folds(
        monkeypatch):
    monkeypatch.setattr(queue_read.accounts, "_CASELESS", True)
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3, worktree="/work/Proj-A")),
              check())
    world.jobs.append(job(name=None, stage=None, work_dir="/WORK/proj-a"))
    comms = FakeComms()
    quiet(comms, drive(world, comms, until=2 * WAIT))

    world.jobs.clear()
    world.launches.append({"cwd": "/work/PROJ-A"})
    quiet(comms, drive(world, comms, until=4 * WAIT, start=2 * WAIT + STEP))


def test_a_job_held_row_ends_when_its_round_ends(monkeypatch):
    world = World(monkeypatch)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    world.jobs.append(job("held"))
    comms = FakeComms()
    world.scan(0, comms)
    assert notices.book().held
    world.states[NAME] = fold(opened(), stage(2), commissioned(3), event(4, "round.closed"))
    world.scan(STEP, comms)
    assert notices.book().held == {}


def test_rows_of_a_round_no_longer_listed_end_and_rows_of_an_unreadable_listing_stay(
        monkeypatch):
    world = World(monkeypatch)
    world.add("proj-a/kept", fold(opened(), stage(2)), check())
    world.add("proj-a/broken", fold(opened(), stage(2), commissioned(3)), check())
    world.broken.add("proj-a/broken")
    plant(name=NAME, identity="gone-free")
    plant(name="proj-a/broken", identity="broken-free")
    plant(name="proj-z/elsewhere", identity="elsewhere-free")
    notices.append({"event": notices.JOB_HELD, "id": "held-gone", "name": NAME,
                    "scope": "B1"}, now=0)
    world.scan(STEP, FakeComms())
    folded = notices.book()
    assert set(folded.free) == {"broken-free", "elsewhere-free"}
    assert folded.held == {}


def installs_of(monkeypatch, current):
    """Stub `switch_steps` to give each round's install steps from `current`."""
    def switch_steps(state, **_kwargs):
        name = next(name for name, one in world_states.items() if one is state)
        return tuple((one, SimpleNamespace(by="director")) for one in current.get(name, ()))

    world_states = {}
    monkeypatch.setattr(notice_timer.next_step, "switch_steps", switch_steps)
    return world_states


def switch_id(n):
    return "N" + str(n)


def install_step(switch_one, stage_id, *, prefix="/opt/app", host="build-host",
                 at="2026-12-20T00:00:00Z", raised=1):
    return SimpleNamespace(id=switch_one, stage=stage_id, kind="install", prefix=prefix,
                           host=host, at=at, raised=raised,
                           how="update the install with the runbook")


class Installs:
    """Open rounds whose install steps come from `current`, by round name."""

    def __init__(self, monkeypatch, current, *, directors=None):
        self.current = current
        self.world = World(monkeypatch)
        self.states = installs_of(monkeypatch, current)
        self.settings = settings()
        self.settings["projects"] = {project: {"director": name}
                                     for project, name in (directors or {}).items()}
        self.add("proj-a/plain")

    def add(self, name, *steps_owed):
        state = fold(opened(lead=f"{name.rsplit('/', 1)[1]}-lead"))
        self.states[name] = state
        self.world.add(name, state)
        if steps_owed:
            self.current[name] = list(steps_owed)

    def scan(self, at, comms):
        return notice_timer.scan(settings=self.settings, comms=comms, clock=lambda: at)


def kinds(written, kind):
    return [one for one in written if one["event"] == kind]


def test_each_behind_install_gets_one_notice_until_it_is_current(monkeypatch):
    current = {}
    rounds = Installs(monkeypatch, current, directors={"proj-a": "director-a"})
    rounds.add("proj-a/one", install_step("N1", "B1", raised=1))
    rounds.add("proj-a/two", install_step("N2", "B2", raised=2))
    rounds.add("proj-a/three", install_step("N3", "B3", raised=3))
    rounds.add("proj-a/other", install_step("N1", "B4", prefix="/srv/moxi", raised=1))
    comms = FakeComms()

    assert len(kinds(rounds.scan(0, comms), notices.BEHIND)) == 2
    rounds.scan(3600, comms)
    assert len(comms.calls) == 2
    main_call = next(one for one in comms.calls if "/opt/app" in one[4])
    assert main_call[3] == ("director-a", "owner-a")
    assert main_call[5]["to_queue_owner"] is True
    assert all(words in main_call[4] for words in (
        "The install at /opt/app on build-host has been behind for 60 minutes",
        *(f"proj-a/{name} B{n} ({switch_id(n)})"
          for n, name in ((1, "one"), (2, "two"), (3, "three"))),
        "update the install with the runbook", "moxi rounds installed")), main_call[4]
    assert all("stuck" not in one[4] for one in comms.calls)
    assert notices.stalled_rows("proj-a/one") == []

    rounds.add("proj-a/four", install_step("N4", "B4", at="2026-12-20T01:00:00Z", raised=4))
    assert kinds(rounds.scan(3660, comms), notices.BEHIND) == []
    assert len(comms.calls) == 2

    current.clear()
    for name in ("proj-a/one", "proj-a/two", "proj-a/three", "proj-a/other", "proj-a/four"):
        rounds.world.states.pop(name)
    assert len(kinds(rounds.scan(3720, comms), notices.ENDED)) == 2

    rounds.add("proj-a/new", install_step("N1", "B5", at="2026-12-21T00:00:00Z", raised=5))
    assert len(kinds(rounds.scan(4000, comms), notices.BEHIND)) == 1
    rounds.scan(7600, comms)
    assert len(comms.calls) == 3


def test_a_behind_install_tells_each_owner_of_its_steps_once(monkeypatch):
    current = {}
    rounds = Installs(monkeypatch, current, directors={
        "proj-a": "director-a", "proj-b": "director-b", "proj-c": "director-c"})
    rounds.add("proj-a/one", install_step("N1", "B1", raised=1))
    rounds.add("proj-b/two", install_step("N1", "B1", raised=2))
    comms = FakeComms()

    assert len(kinds(rounds.scan(0, comms), notices.BEHIND)) == 2
    rounds.scan(3600, comms)
    assert sorted(one[3] for one in comms.calls) == [
        ("director-a", "owner-a"), ("director-b", "owner-a")]
    assert len({one[2] for one in comms.calls}) == 2
    (text,) = {one[4] for one in comms.calls}
    assert "proj-a/one B1 (N1, owed by director-a)" in text
    assert "proj-b/two B1 (N1, owed by director-b)" in text

    rounds.add("proj-a/three", install_step("N2", "B2", at="2026-12-20T01:00:00Z", raised=3))
    assert kinds(rounds.scan(3660, comms), notices.BEHIND) == []
    rounds.scan(7300, comms)
    assert len(comms.calls) == 2

    rounds.add("proj-c/four", install_step("N1", "B1", at="2026-12-20T02:00:00Z", raised=4))
    assert len(kinds(rounds.scan(7400, comms), notices.BEHIND)) == 1
    rounds.scan(11000, comms)
    rounds.scan(14700, comms)
    assert len(comms.calls) == 3
    told_c = comms.calls[2]
    assert told_c[3] == ("director-c", "owner-a")
    assert "proj-c/four B1 (N1, owed by director-c)" in told_c[4]
    assert "proj-a/three B2 (N2, owed by director-a)" in told_c[4]


def test_an_install_step_with_no_director_tells_its_own_round_lead(monkeypatch):
    current = {}
    rounds = Installs(monkeypatch, current)
    rounds.add("proj-a/one", install_step("N1", "B1", raised=1))
    rounds.add("proj-a/two", install_step("N1", "B2", raised=2))
    comms = FakeComms()
    rounds.scan(0, comms)
    rounds.scan(3600, comms)
    assert sorted(one[3] for one in comms.calls) == [
        ("one-lead", "owner-a"), ("two-lead", "owner-a")]
    assert all(one[5]["heads_up"] == "install at /opt/app on build-host behind"
               for one in comms.calls)


def test_an_install_notice_that_was_not_sent_is_sent_once_by_a_later_pass(monkeypatch):
    current = {}
    rounds = Installs(monkeypatch, current, directors={"proj-a": "director-a"})
    rounds.add("proj-a/one", install_step("N1", "B1"))
    comms = FakeComms()
    comms.outcome["director-a"] = "raises"
    rounds.scan(0, comms)
    rounds.scan(3600, comms)
    assert comms.calls == []
    comms.outcome.clear()
    rounds.scan(4500, comms)
    rounds.scan(5400, comms)
    assert [one[3] for one in comms.calls] == [("director-a", "owner-a")]
