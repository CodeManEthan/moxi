"""What the notice pass treats as stuck: started, free, and untouched for the set time."""

from types import SimpleNamespace

import pytest
from test_notice_timer import FakeComms, settings

from moxi_rounds import flows, listing, log, needs, notice_timer, notices, opening, queue_file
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
        monkeypatch.setattr(notice_timer.next_step, "read", self._next)
        monkeypatch.setattr(notice_timer.queue_file, "read", self._queue)
        monkeypatch.setattr(notice_timer, "_commit_time", self._commit)
        if launcher == "stub":
            monkeypatch.setattr(notice_timer, "_read_launcher",
                                lambda _since: (tuple(self.jobs), tuple(self.launches)))
        elif launcher == "absent":
            monkeypatch.setattr(notice_timer.modules, "available", lambda _name: False)
        elif launcher == "old":
            monkeypatch.setattr(notice_timer.modules, "available", lambda _name: True)
            monkeypatch.setattr(notice_timer.modules, "load", lambda *_args, **_kwargs:
                                SimpleNamespace(ok=False, reason="older than interface 7"))
        else:
            def stage_jobs(_since):
                raise OSError("busy")

            api = SimpleNamespace(stage_jobs=stage_jobs, running=lambda: ())
            monkeypatch.setattr(notice_timer.modules, "available", lambda _name: True)
            monkeypatch.setattr(notice_timer.modules, "load", lambda *_args, **_kwargs:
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

    def _next(self, name, **_kwargs):
        self.next_reads.append(name)
        if name in self.broken:
            return {"groups": [], "unreadable": "the log can't be read"}
        return {"groups": self.groups.get(name, [])}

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
                          "actor": "planner", "type": "finding.marked", "id": "B1.L1"})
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
