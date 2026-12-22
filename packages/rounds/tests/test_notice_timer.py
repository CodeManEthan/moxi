"""The rounds timer's independent obligation clocks and durable stall floor."""

from types import SimpleNamespace

import pytest
from test_switch_shown import finished as switch_stage_finished
from test_switch_shown import folded as switch_state
from test_switch_shown import install as install_switch

from moxi_rounds import (decisions, install_steps, next_step, notice_timer, notices, starting,
                         state, steps, switches)
from moxi_rounds.errors import Unmet


class FakeComms:
    def __init__(self):
        self.calls = []
        self.outcome = {}
        self.told = {}

    def retry_told(self, _module, *, prefix):
        touched = []
        for key, told in self.told.items():
            if key[:len(prefix)] != tuple(prefix) or told.state != "trying":
                continue
            scope = told.fields.get("scope")
            if self.outcome.get(scope) == "live":
                told.sends = tuple(SimpleNamespace(
                    to=send.to, state="sent", tries=send.tries,
                    deliveries={send.to[0]: "live"}, why="", message_id="m-retry")
                    for send in told.sends)
                told.state = "told"
            touched.append(told)
        return tuple(touched)

    def told_records(self, _module, *, prefix):
        lead = tuple(prefix)
        return tuple(told for key, told in self.told.items()
                     if key[:len(lead)] == lead)

    def queue_owner(self):
        return "owner-a"

    def tell(self, module, sender, key, to, text, **options):
        scope = options["fields"]["scope"]
        if self.outcome.get(scope) == "raises":
            raise OSError(f"{scope} sender broke")
        names = list(dict.fromkeys([*to, "owner-a"]))
        self.calls.append((module, sender, tuple(key), tuple(names), text, options))
        outcome = self.outcome.get(scope, "live")
        sends = tuple(SimpleNamespace(
            to=(name,), state="trying" if outcome == "error" else "sent",
            tries=((SimpleNamespace(outcome="error", why="socket broke",
                                    message_id=None),) if outcome == "error" else ()),
            deliveries={} if outcome == "error" else {name: "live"},
            why="socket broke" if outcome == "error" else "",
            message_id=None if outcome == "error" else f"m-{len(self.calls)}")
            for name in names)
        told = SimpleNamespace(key=tuple(key), sends=sends, why="", text=text,
                               fields=options["fields"],
                               state="trying" if outcome == "error" else "told")
        self.told[tuple(key)] = told
        return told


def settings(minutes=60, *, tell_stalls=True):
    return {"defaults.stall_notice_minutes": minutes, "notices.tell_stalls": tell_stalls,
            "defaults.director": "", "projects": {}, "models": {}}


def group(stage="B1", *, state="waiting", reason="a check is owed"):
    return {"step": "check", "stage": stage, "state": state, "by": "checker",
            "questions": [], "waits": [{"reason": reason, "fix": "run it"}]}


def install_round(monkeypatch, groups):
    home = SimpleNamespace(project="proj-a", rounds_dir=SimpleNamespace())
    folded = SimpleNamespace(history=[])
    monkeypatch.setattr(notice_timer.folders, "homes", lambda _settings: ([home], []))
    monkeypatch.setattr(notice_timer.folders, "slugs", lambda _rounds_dir: ["work"])
    monkeypatch.setattr(notice_timer.showing, "show", lambda *_args, **_kwargs:
                        SimpleNamespace(state=folded, project_lead="lead-a"))
    monkeypatch.setattr(notice_timer.next_step, "read", lambda *_args, **_kwargs:
                        {"groups": groups()})
    monkeypatch.setattr(notice_timer.checking, "seen_of", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(notice_timer, "_lead", lambda *_args: "lead-a")
    monkeypatch.setattr(notice_timer, "_lander_retries", lambda **_kwargs: None)
    return folded


def install_group(switch_id, stage, *, prefix="/opt/app", host="build-host",
                  recorded_at="2026-12-20T00:00:00Z", recorded_n=1):
    return {"step": f"switch {switch_id}", "stage": stage, "state": "ready",
            "by": "director-a", "questions": [], "waits": [], "causes": [],
            "switch": {"id": switch_id, "line": "the install carries it",
                       "how": "update the install with the runbook", "turns": "on",
                       "kind": "install", "prefix": prefix, "host": host,
                       "stage": stage,
                       "recorded_at": recorded_at, "recorded_n": recorded_n}}


def install_rounds(monkeypatch, current):
    states = {name: SimpleNamespace(history=[], lead=None) for name in current}

    def homes(_settings):
        projects = dict.fromkeys(name.split("/", 1)[0] for name in current)
        return [SimpleNamespace(project=project,
                                rounds_dir=SimpleNamespace(project=project))
                for project in projects or ("proj-a",)], []

    monkeypatch.setattr(notice_timer.folders, "homes", homes)
    monkeypatch.setattr(notice_timer.folders, "slugs", lambda rounds_dir: [
        name.split("/", 1)[1] for name in current
        if name.split("/", 1)[0] == rounds_dir.project])

    def shown(name, **_kwargs):
        return SimpleNamespace(state=states.setdefault(
                                   name, SimpleNamespace(history=[], lead=None)),
                               project_lead=f"{name.rsplit('/', 1)[1]}-lead")

    monkeypatch.setattr(notice_timer.showing, "show", shown)
    monkeypatch.setattr(notice_timer.next_step, "read",
                        lambda name, **_kwargs: {"groups": current[name]})
    monkeypatch.setattr(notice_timer.checking, "seen_of", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(notice_timer, "_lander_retries", lambda **_kwargs: None)
    monkeypatch.setattr(notice_timer, "_close_installed", lambda **_kwargs: None)
    monkeypatch.setattr(notice_timer, "_start_ready", lambda **_kwargs: None)


def test_unchanged_obligation_is_told_once_after_its_threshold(monkeypatch):
    current = [group()]
    install_round(monkeypatch, lambda: current)
    comms = FakeComms()

    assert [one["event"] for one in notice_timer.scan(
        settings=settings(), comms=comms, clock=lambda: 0)] == [notices.SEEN]
    assert notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3599) == []
    written = notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3600)
    assert [one["event"] for one in written] == [notices.DUE, notices.SENT]
    assert comms.calls[0][3] == ("lead-a", "owner-a")
    assert notices.stalled_rows("proj-a/work") == [{
        "name": "proj-a/work", "scope": "B1", "step": "check",
        "since": "1970-01-01T00:00:00Z",
        "delivery": [
            {"to": "lead-a", "delivery": "live", "owner": False, "why": "",
             "message_id": "m-1"},
            {"to": "owner-a", "delivery": "live", "owner": True, "why": "",
             "message_id": "m-1"}] }]
    assert notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 7200) == []


def test_each_behind_install_gets_one_notice_until_it_is_current(monkeypatch):
    first_id, second_id, third_id, fourth_id = ("N" + str(one) for one in range(1, 5))
    current = {
        "proj-a/one": [install_group(first_id, "B1", recorded_n=1)],
        "proj-a/two": [install_group(second_id, "B2", recorded_n=2)],
        "proj-a/three": [install_group(third_id, "B3", recorded_n=3)],
        "proj-a/other": [install_group(first_id, "B4", prefix="/srv/moxi",
                                         recorded_n=1)],
    }
    install_rounds(monkeypatch, current)
    comms = FakeComms()
    configured = settings()
    configured["projects"] = {"proj-a": {"director": "director-a"}}

    seen = notice_timer.scan(settings=configured, comms=comms, clock=lambda: 0)
    assert [one["event"] for one in seen] == [notices.SEEN, notices.SEEN]
    notice_timer.scan(settings=configured, comms=comms, clock=lambda: 3600)

    assert len(comms.calls) == 2
    main_call = next(one for one in comms.calls if "/opt/app" in one[4])
    assert main_call[3] == ("director-a", "owner-a")
    assert all(words in main_call[4] for words in (
        f"proj-a/one B1 ({first_id})", f"proj-a/two B2 ({second_id})",
        f"proj-a/three B3 ({third_id})", "moxi rounds installed")), main_call[4]

    current["proj-a/four"] = [install_group(
        fourth_id, "B4", recorded_at="2026-12-20T01:00:00Z", recorded_n=4)]
    assert notice_timer.scan(settings=configured, comms=comms, clock=lambda: 3660) == []
    assert len(comms.calls) == 2

    current.clear()
    cleared = notice_timer.scan(settings=configured, comms=comms, clock=lambda: 3720)
    assert [one["event"] for one in cleared] == [notices.CLEARED, notices.CLEARED]

    current["proj-a/new"] = [install_group(
        first_id, "B5", recorded_at="2026-12-21T00:00:00Z", recorded_n=5)]
    assert [one["event"] for one in notice_timer.scan(
        settings=configured, comms=comms, clock=lambda: 4000)] == [notices.SEEN]
    notice_timer.scan(settings=configured, comms=comms, clock=lambda: 7600)
    assert len(comms.calls) == 3


def test_a_behind_install_tells_each_owner_of_its_steps_once(monkeypatch):
    first_id, second_id = ("N" + str(one) for one in range(1, 3))
    current = {
        "proj-a/one": [install_group(first_id, "B1", recorded_n=1)],
        "proj-b/two": [install_group(first_id, "B1", recorded_n=2)],
    }
    install_rounds(monkeypatch, current)
    comms = FakeComms()
    configured = settings()
    configured["projects"] = {"proj-a": {"director": "director-a"},
                              "proj-b": {"director": "director-b"},
                              "proj-c": {"director": "director-c"}}

    seen = notice_timer.scan(settings=configured, comms=comms, clock=lambda: 0)
    assert [one["event"] for one in seen] == [notices.SEEN, notices.SEEN]
    notice_timer.scan(settings=configured, comms=comms, clock=lambda: 3600)

    assert sorted(one[3] for one in comms.calls) == [
        ("director-a", "owner-a"), ("director-b", "owner-a")]
    assert len({one[2] for one in comms.calls}) == 2
    (text,) = {one[4] for one in comms.calls}
    assert all(words in text for words in (
        f"proj-a/one B1 ({first_id}, owed by director-a)",
        f"proj-b/two B1 ({first_id}, owed by director-b)",
        "moxi rounds installed")), text

    current["proj-a/three"] = [install_group(
        second_id, "B2", recorded_at="2026-12-20T01:00:00Z", recorded_n=3)]
    assert notice_timer.scan(settings=configured, comms=comms, clock=lambda: 3660) == []
    notice_timer.scan(settings=configured, comms=comms, clock=lambda: 7300)
    assert len(comms.calls) == 2

    current["proj-c/four"] = [install_group(
        first_id, "B1", recorded_at="2026-12-20T02:00:00Z", recorded_n=4)]
    assert [one["event"] for one in notice_timer.scan(
        settings=configured, comms=comms, clock=lambda: 7400)] == [notices.SEEN]
    notice_timer.scan(settings=configured, comms=comms, clock=lambda: 11000)
    notice_timer.scan(settings=configured, comms=comms, clock=lambda: 14700)

    assert len(comms.calls) == 3
    told = comms.calls[2]
    assert told[3] == ("director-c", "owner-a")
    assert f"proj-c/four B1 ({first_id}, owed by director-c)" in told[4]
    assert f"proj-a/three B2 ({second_id}, owed by director-a)" in told[4]


def test_an_install_step_with_no_director_tells_its_own_round_lead(monkeypatch):
    switch_id = "N" + "1"
    current = {"proj-a/one": [install_group(switch_id, "B1", recorded_n=1)],
               "proj-a/two": [install_group(switch_id, "B2", recorded_n=2)]}
    install_rounds(monkeypatch, current)
    comms = FakeComms()

    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3600)

    assert sorted(one[3] for one in comms.calls) == [
        ("one-lead", "owner-a"), ("two-lead", "owner-a")]


def test_two_stages_keep_independent_revisions(monkeypatch):
    current = [group("B1"), group("B2")]
    folded = install_round(monkeypatch, lambda: current)
    comms = FakeComms()
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)

    folded.history.append({"n": 1, "type": "check.ran", "stage": "B2",
                           "step": "check.local"})
    changed = notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 1800)
    assert [one["obligation"][1] for one in changed] == ["B2"]
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3600)
    assert len(comms.calls) == 1 and comms.calls[0][2][2] == "B1"
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 5400)
    assert len(comms.calls) == 2 and comms.calls[1][2][2] == "B2"


def test_disappearing_obligation_is_cleared(monkeypatch):
    current = [group()]
    install_round(monkeypatch, lambda: current)
    notice_timer.scan(settings=settings(), comms=None, clock=lambda: 0)
    current.clear()
    written = notice_timer.scan(settings=settings(), comms=None, clock=lambda: 60)
    assert [one["event"] for one in written] == [notices.CLEARED]
    assert notices.open_rows() == []


def test_only_durable_operator_work_is_exempt():
    asked = state.fold([{
        "n": 1, "type": "question.asked", "id": "Q1", "text": "Choose.",
        "from": "design.md", "blocks": ["B1"], "state": "open",
        "asked_by": "planner", "asked_at": "2026-01-01T00:00:00Z",
        "actor": "planner", "at": "2026-01-01T00:00:00Z"}])
    question = {"kind": "question", "id": "Q1", "state": "open", "event": 1}
    found = SimpleNamespace(state=asked, name="proj-a/work", on_closed=lambda _name: False,
                            settings=settings(), project="proj-a")
    ready = next_step.group(
        found, steps.Step(steps.QUESTIONS, steps.READY, questions=("Q1",)), {},
        fill=False)
    held = steps.held_by(asked, "B1", name="proj-a/work",
                         on_closed=found.on_closed)
    blocked = next_step.group(
        found, steps.Step(steps.COMMISSION, steps.WAITING, stage="B1", waits=held), {},
        fill=False)
    assert ready["causes"] == [question]
    assert blocked["causes"] == [question]
    assert notices.operator_wait(ready, asked)
    assert notices.operator_wait(blocked, asked)
    assert not notices.operator_wait(blocked, state.State())
    mixed = next_step.group(
        found, steps.Step(steps.COMMISSION, steps.WAITING, stage="B1",
                          waits=(*held, Unmet("trace is owed", "fold it"))), {},
        fill=False)
    assert not notices.operator_wait(mixed, asked)
    unasked = next_step.group(
        found, steps.Step(steps.QUESTIONS, steps.READY, questions=("Q2",)), {},
        fill=False)
    assert unasked["causes"] == [
        {"kind": "question", "id": "Q2", "state": None, "event": 0}]
    assert not notices.operator_wait(unasked, asked)


def test_an_install_step_is_not_operator_work():
    folded = switch_state(install_switch(), switch_stage_finished("B1"))
    one = switches.find(folded, "N1")
    assert one is not None
    group_ = {"causes": [{"kind": "switch", "id": one.id}]}

    assert not notices.operator_wait(group_, folded)


def test_ready_ratification_and_recorded_waits_use_exact_authoritative_sets(monkeypatch):
    decision = SimpleNamespace(key="B1.M1", state="open", raised=4, ruled=None,
                               weight="major", text="Keep it.")
    folded = state.State()
    monkeypatch.setattr(notices.decisions, "to_rule",
                        lambda found, setting: (decision,) if setting == "majors" else ())
    found = SimpleNamespace(state=folded, name="proj-a/work", on_closed=lambda _name: False,
                            settings=settings(), project="proj-a")
    wait = Unmet("decision B1.M1, major and not yet ruled: Keep it.",
                 decisions.rule_line(found.name, decision.key))
    ready = next_step.group(
        found, steps.Step(steps.RATIFY, steps.READY, waits=(wait,)), {},
        seen={None: SimpleNamespace(ratify="majors")}, fill=False)
    assert ready["causes"] == [{"kind": "decision", "id": "B1.M1",
                                 "state": "open", "raised": 4, "ruled": None,
                                 "ratify": "majors"}]
    assert notices.operator_wait(ready, folded)

    blocked = next_step.group(
        found, steps.Step(steps.RATIFY, steps.WAITING, waits=(wait,)), {},
        seen={None: SimpleNamespace(ratify="off")}, fill=False)
    assert blocked["causes"] == [{"kind": "internal", "slot": 0}]
    assert not notices.operator_wait(blocked, folded)

    recorded = SimpleNamespace(key="B1.W1", state="open", raised=7, set_by=None)
    monkeypatch.setattr(next_step.waiting_items, "open_of", lambda _state: (recorded,))
    monkeypatch.setattr(next_step.closing, "waits_before_retro",
                        lambda _state, ratify: ("waiting item B1.W1, open",))
    retro = next_step.group(
        found, steps.Step(steps.RETRO, steps.NOT_DUE), {},
        seen={None: SimpleNamespace(ratify="majors")}, fill=False)
    assert retro["causes"] == [{"kind": "wait", "id": "B1.W1", "state": "open",
                                 "raised": 7, "set_by": None}]
    assert notices.operator_wait(retro, folded)

    rejected = {**retro, "causes": [{**retro["causes"][0], "id": "B1.M1"}]}
    assert not notices.operator_wait(rejected, folded)
    mixed = {**retro, "causes": [*retro["causes"],
                                  {"kind": "internal", "slot": 0}]}
    assert not notices.operator_wait(mixed, folded)


def test_revision_tracks_scoped_events_build_head_and_queue_without_rendered_words(
        monkeypatch):
    group_ = {**group(state="waiting"), "step": "finish", "queue": {"position": 9},
              "causes": [{"kind": "internal", "slot": 0}]}
    history = [
        {"n": 1, "type": "design.frozen"},
        {"n": 2, "type": "verdict.recorded", "kind": "build", "stage": "B1"},
        {"n": 3, "type": "check.ran", "step": "check.local", "stage": "B1"},
        {"n": 4, "type": "finish.action", "stage": "B1"},
    ]
    folded = SimpleNamespace(history=history)
    build = SimpleNamespace(n=10, repo="repo-a")
    monkeypatch.setattr(notices.builds, "current", lambda _state, _stage: build)
    member = SimpleNamespace(state="in batch", tip="tip-a", batch="batch-1")
    batch = SimpleNamespace(id="batch-1", candidate="candidate-a", ended=False,
                            why=None, run={"event": "run", "id": "run-a"},
                            runs=[{"event": "run", "id": "run-a"}])
    queue = SimpleNamespace(paused=None, waiting_on=None,
                            member=lambda _name, _stage: member,
                            batch=lambda _id: batch)
    monkeypatch.setattr(notices.queue_file, "read", lambda _repo, env=None: queue)

    def rev(*, head="head-a"):
        return notices.revision(group_, folded, name="proj-a/work",
                                seen=SimpleNamespace(head=head), env={})

    revisions = [rev()]
    build.n = 11
    revisions.append(rev())
    revisions.append(rev(head="head-b"))
    history[0]["n"] = 11
    revisions.append(rev(head="head-b"))
    history[1]["n"] = 12
    revisions.append(rev(head="head-b"))
    history[2]["n"] = 13
    revisions.append(rev(head="head-b"))
    history[3]["n"] = 14
    revisions.append(rev(head="head-b"))
    member.tip = "tip-b"
    revisions.append(rev(head="head-b"))
    batch.candidate = "candidate-b"
    revisions.append(rev(head="head-b"))
    batch.runs.append({"event": "run", "id": "run-b"})
    revisions.append(rev(head="head-b"))
    queue.paused = "maintenance"
    revisions.append(rev(head="head-b"))
    queue.waiting_on = {"batch": "batch-1", "reason": "lower batch"}
    revisions.append(rev(head="head-b"))
    assert len(set(revisions)) == len(revisions)

    unchanged = rev(head="head-b")
    history.extend([
        {"n": 90, "type": "check.ran", "step": "check.local", "stage": "B2"},
        {"n": 91, "type": "question.asked", "id": "Q9", "stage": "B1"},
    ])
    group_["queue"]["position"] = 1
    queue.unrelated_member = {"state": "landed", "position": 3}
    assert rev(head="head-b") == unchanged


def test_revision_tracks_ratify_question_decision_and_wait_lifecycles():
    folded = SimpleNamespace(history=[])
    ratify = {"step": "ratify", "stage": None, "state": "ready", "causes": []}
    first = notices.revision(ratify, folded,
                             seen=SimpleNamespace(head=None, ratify="majors"))
    setting = notices.revision(ratify, folded,
                               seen=SimpleNamespace(head=None, ratify="off"))
    question = notices.revision(
        {**ratify, "causes": [{"kind": "question", "id": "Q1", "state": "open",
                                "event": 2}]}, folded)
    question_changed = notices.revision(
        {**ratify, "causes": [{"kind": "question", "id": "Q1", "state": "open",
                                "event": 3}]}, folded)
    decision = notices.revision(
        {**ratify, "causes": [{"kind": "decision", "id": "B1.M1",
                                "state": "open", "raised": 4, "ruled": None,
                                "ratify": "majors"}]}, folded)
    decision_changed = notices.revision(
        {**ratify, "causes": [{"kind": "decision", "id": "B1.M1",
                                "state": "ruled", "raised": 4, "ruled": 8,
                                "ratify": "majors"}]}, folded)
    waiting = notices.revision(
        {**ratify, "causes": [{"kind": "wait", "id": "B1.W1", "state": "open",
                                "raised": 5, "set_by": None}]}, folded)
    marked = notices.revision(
        {**ratify, "causes": [{"kind": "wait", "id": "B1.W1", "state": "done",
                                "raised": 5, "set_by": 9}]}, folded)
    assert len({first, setting, question, question_changed, decision,
                decision_changed, waiting, marked}) == 8


def test_revision_tracks_ci_settings_and_ci_read_progress():
    from moxi_rounds import ci as ci_reads

    folded = SimpleNamespace(history=[])
    check = {"step": "check", "stage": "B1", "state": "waiting",
             "causes": [{"kind": "internal", "slot": 0}], "waits": []}
    finish = {**check, "step": "finish", "queue": {}}

    def seen(workflow):
        return SimpleNamespace(
            head="head-a", check=("check",), full_check=None, land="queue",
            ci=ci_reads.Now((ci_reads.Workflow(workflow),), None))

    first = notices.revision(check, folded, name="proj-a/work", seen=seen("ci.yml"))
    changed_setting = notices.revision(
        check, folded, name="proj-a/work", seen=seen("other.yml"))
    assert changed_setting != first
    assert notices.revision(
        finish, folded, name="proj-a/work", seen=seen("other.yml")) != notices.revision(
            finish, folded, name="proj-a/work", seen=seen("ci.yml"))

    folded.history.append({"n": 5, "type": "ci.read", "stage": "B1",
                           "commit": "head-a", "reading": "pending"})
    with_read = notices.revision(check, folded, name="proj-a/work",
                                 seen=seen("other.yml"))
    assert with_read != changed_setting

    folded.history.append({"n": 6, "type": "ci.read", "stage": "B2",
                           "commit": "head-a", "reading": "pending"})
    assert notices.revision(check, folded, name="proj-a/work",
                            seen=seen("other.yml")) == with_read


def test_target_commits_do_not_restart_steps_that_do_not_read_drift():
    from moxi_rounds import builds, ci as ci_reads, drift

    folded = state.State(steps=(
        {"step": "build", "by": "builder"},
        {"step": "smoke", "does": "command", "argv": ["smoke"], "by": "tester"},
        {"step": "audit", "does": "report", "by": "checker"},
        {"step": "verify-build", "by": "checker"},
        {"step": "finish", "by": "builder"},
    ))

    def drift_at(moved, tip, *, covered=()):
        return drift.Drift(rule=1, owed=False, head="v" * 40, merge_base="b" * 40,
                           tip=tip, target_before=f"p{moved}" * 20, moved=moved,
                           covered=covered)

    def seen_at(moved, tip, *, report_moved=1, report_since=("a" * 40,),
                report_covered=(), workflow="ci.yml", shares=()):
        return steps.Seen(
            state="building", tip="a" * 40, head="a" * 40, clean=True,
            check=("check",), values={"stage": "B1"}, commands={"smoke": ("smoke",)},
            ci=ci_reads.Now((ci_reads.Workflow(workflow),), None),
            drift=drift_at(moved, tip),
            reported={"audit": (report_since,
                                drift_at(report_moved, tip, covered=report_covered))},
            target_before=f"p{moved}" * 20, holds_target=False, shares=shares)

    first = seen_at(1, "c" * 40)
    target_moved = seen_at(
        2, "d" * 40, report_moved=2,
        shares=(builds.Share("proj-a/other", "B1", "disjoint", merged=False),))

    for step in ("build", "check", "smoke", "audit"):
        obligation = {"step": step, "stage": "B1", "state": "waiting",
                      "causes": [{"kind": "internal", "slot": 0}], "waits": []}
        assert notices.revision(
            obligation, folded, name="proj-a/work", seen=first
        ) == notices.revision(
            obligation, folded, name="proj-a/work", seen=target_moved)

    check = {"step": "check", "stage": "B1", "state": "waiting",
             "causes": [{"kind": "internal", "slot": 0}], "waits": []}
    assert notices.revision(
        check, folded, name="proj-a/work", seen=first
    ) != notices.revision(
        check, folded, name="proj-a/work", seen=seen_at(1, "c" * 40, workflow="other.yml"))

    for step in ("verify-build", "finish"):
        obligation = {"step": step, "stage": "B1", "state": "waiting",
                      "causes": [{"kind": "internal", "slot": 0}], "waits": []}
        assert notices.revision(
            obligation, folded, name="proj-a/work", seen=first
        ) != notices.revision(
            obligation, folded, name="proj-a/work", seen=target_moved)

    audit = {"step": "audit", "stage": "B1", "state": "waiting",
             "causes": [{"kind": "internal", "slot": 0}], "waits": []}
    assert notices.revision(
        audit, folded, name="proj-a/work", seen=first
    ) != notices.revision(
        audit, folded, name="proj-a/work",
        seen=seen_at(1, "c" * 40, report_since=("a" * 40, "e" * 40)))
    assert notices.revision(
        audit, folded, name="proj-a/work", seen=first
    ) != notices.revision(
        audit, folded, name="proj-a/work",
        seen=seen_at(1, "c" * 40, report_covered=("m" * 40,)))


def test_report_step_revision_tracks_only_since_and_covered():
    from moxi_rounds import drift

    folded = state.State(steps=(
        {"step": "build", "by": "builder"},
        {"step": "audit", "does": "report", "by": "checker"},
        {"step": "finish", "by": "builder"},
    ))
    audit = {"step": "audit", "stage": "B1", "state": "waiting",
             "causes": [{"kind": "internal", "slot": 0}], "waits": []}

    def seen_with(reported):
        return steps.Seen(state="building", tip="a" * 40, head="a" * 40, clean=True,
                          reported=reported)

    before = seen_with({"audit": (("a" * 40,), drift.Drift(
        rule=1, owed=False, head="v" * 40, merge_base="b" * 40,
        tip="c" * 40, target_before="c" * 40, moved=1, covered=()))})
    after_target_commit = seen_with({"audit": (("a" * 40,), drift.Drift(
        rule=2, owed=False, head="v" * 40, merge_base="b" * 40,
        tip="d" * 40, target_before="d" * 40, moved=2, covered=()))})
    since_changed = seen_with({"audit": (("a" * 40, "e" * 40), drift.Drift(
        rule=1, owed=False, head="v" * 40, merge_base="b" * 40,
        tip="c" * 40, target_before="c" * 40, moved=1, covered=()))})
    covered_changed = seen_with({"audit": (("a" * 40,), drift.Drift(
        rule=4, owed=False, head="v" * 40, merge_base="b" * 40,
        tip="c" * 40, target_before="c" * 40, moved=1, covered=("m" * 40,)))})
    absent = seen_with({})
    empty_entry = seen_with({"audit": (None, None)})
    at_head = seen_with({"audit": ((), None)})

    base_rev = notices.revision(audit, folded, name="proj-a/work", seen=before)
    assert notices.revision(
        audit, folded, name="proj-a/work", seen=after_target_commit) == base_rev
    assert notices.revision(
        audit, folded, name="proj-a/work", seen=since_changed) != base_rev
    assert notices.revision(
        audit, folded, name="proj-a/work", seen=covered_changed) != base_rev
    assert notices.revision(
        audit, folded, name="proj-a/work", seen=absent) == notices.revision(
            audit, folded, name="proj-a/work", seen=empty_entry)
    assert notices.revision(
        audit, folded, name="proj-a/work", seen=empty_entry) != notices.revision(
            audit, folded, name="proj-a/work", seen=at_head)


def test_sender_exception_keeps_each_due_obligation_visible_and_scans_the_rest(
        monkeypatch):
    current = [group("B1"), group("B2")]
    install_round(monkeypatch, lambda: current)
    comms = FakeComms()
    comms.outcome["B1"] = "raises"
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)

    written = notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3600)

    assert [one["event"] for one in written] == [notices.DUE, notices.SENT,
                                                  notices.DUE, notices.SENT]
    assert [one["scope"] for one in notices.stalled_rows("proj-a/work")] == ["B1", "B2"]
    assert [one["delivery"][0]["delivery"]
            for one in notices.stalled_rows("proj-a/work")] == ["error", "live"]


def test_a_retry_result_reconciles_the_visible_stall(monkeypatch):
    current = [group("B1")]
    install_round(monkeypatch, lambda: current)
    comms = FakeComms()
    comms.outcome["B1"] = "error"
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3600)
    assert notices.stalled_rows("proj-a/work")[0]["delivery"][0]["delivery"] == "error"

    comms.outcome["B1"] = "live"
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3660)

    assert {one["delivery"] for one in notices.stalled_rows(
        "proj-a/work")[0]["delivery"]} == {"live"}


def test_the_stall_tell_passes_the_heads_up_subject_for_its_lead(monkeypatch):
    install_round(monkeypatch, lambda: [group("B2")])
    comms = FakeComms()
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3600)

    (call,) = comms.calls
    assert call[3] == ("lead-a", "owner-a")
    assert call[5]["heads_up"] == "proj-a/work B2 check ready, not started"
    assert call[5]["to_queue_owner"] is True


def test_a_comms_without_the_heads_up_is_told_with_none(monkeypatch):
    install_round(monkeypatch, lambda: [group()])
    comms = FakeComms()
    notice_timer.scan(settings=settings(), comms=comms, interface=5, clock=lambda: 0)
    notice_timer.scan(settings=settings(), comms=comms, interface=5, clock=lambda: 3600)

    (call,) = comms.calls
    assert "heads_up" not in call[5]


def test_a_stall_with_no_lead_passes_no_heads_up(monkeypatch):
    install_round(monkeypatch, lambda: [group()])
    monkeypatch.setattr(notice_timer, "_lead", lambda *_args: None)
    comms = FakeComms()
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3600)

    (call,) = comms.calls
    assert call[3] == ("owner-a",) and "heads_up" not in call[5]


def test_a_whole_round_step_s_subject_names_no_stage():
    assert notice_timer.subject(("proj-a/work", "whole", "ratify")) == (
        "proj-a/work ratify ready, not started")
    assert notice_timer.subject(("proj-a/work", "B1", "commission")) == (
        "proj-a/work B1 commission ready, not started")


def test_each_pass_retries_the_landed_lines(monkeypatch):
    install_round(monkeypatch, lambda: [])
    comms = FakeComms()
    asked = []
    retry = comms.retry_told
    monkeypatch.setattr(comms, "retry_told", lambda module, *, prefix: (
        asked.append(tuple(prefix)), retry(module, prefix=prefix))[1])

    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)

    assert ("landed",) in asked


def test_a_pass_closes_install_steps_the_record_carries(monkeypatch):
    calls = []

    def record(**kwargs):
        calls.append(kwargs)
        return install_steps.Close(marked=())

    monkeypatch.setattr(install_steps, "installed", record)
    install_round(monkeypatch, lambda: [])
    notice_timer.scan(settings=settings(), comms=None, clock=lambda: 0)
    notice_timer.scan(settings=settings(), comms=None, clock=lambda: 1)

    assert [one["by"] for one in calls] == ["rounds", "rounds"]
    assert calls[0]["settings"]["defaults.stall_notice_minutes"] == 60


# -- a pass that looks for no stall ------------------------------------------------------

def stall_row(name="proj-a/work", *, revision="one"):
    """Record a stall of `name` that was due and told."""
    key = [name, "B1", "check"]
    notices.append({"event": notices.SEEN, "obligation": key, "revision": revision}, now=0)
    notices.append({"event": notices.DUE, "obligation": key, "revision": revision}, now=60)
    notices.append({"event": notices.SENT, "obligation": key, "revision": revision,
                    "delivery": [{"to": "owner-a", "delivery": "error", "owner": True,
                                  "why": "socket broke", "message_id": None}]}, now=60)


def test_without_stalls_a_pass_does_its_other_jobs_and_reads_no_round(monkeypatch):
    install_round(monkeypatch, lambda: [group()])
    done = []

    def read_no_round(*_args, **_kwargs):
        pytest.fail("a pass that looks for no stall read a round")

    for module, name in ((notice_timer.next_step, "read"), (notice_timer.showing, "show"),
                         (notice_timer.checking, "seen_of"),
                         (notice_timer.folders, "slugs")):
        monkeypatch.setattr(module, name, read_no_round)
    monkeypatch.setattr(install_steps, "installed", lambda **_kwargs: done.append("installed"))
    monkeypatch.setattr(starting, "start_ready", lambda **_kwargs: done.append("started"))
    monkeypatch.setattr(notice_timer, "_lander_retries",
                        lambda **_kwargs: done.append("lander"))
    comms = FakeComms()
    retry = comms.retry_told
    monkeypatch.setattr(comms, "retry_told", lambda module, *, prefix: (
        done.append(tuple(prefix)), retry(module, prefix=prefix))[1])

    written = notice_timer.scan(settings=settings(tell_stalls=False), comms=comms,
                                clock=lambda: 7200)

    assert written == [] and comms.calls == []
    assert done == ["installed", "lander", ("stall",), ("lander-handover",), ("landed",),
                    "started"]
    assert not notices.record_file().exists()


def test_without_stalls_one_comms_accepted_is_still_retried(monkeypatch):
    install_round(monkeypatch, lambda: [group()])
    comms = FakeComms()
    comms.outcome["B1"] = "error"
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 3600)
    comms.outcome["B1"] = "live"

    written = notice_timer.scan(settings=settings(tell_stalls=False), comms=comms,
                                clock=lambda: 7200)

    assert [one["event"] for one in written] == [notices.SENT]
    assert {one["delivery"] for one in written[0]["delivery"]} == {"live"}
    assert len(comms.calls) == 1


def test_no_stall_is_given_from_the_record_while_none_are_looked_for(
        monkeypatch, write_config):
    stall_row()
    assert [one["name"] for one in notices.stalled_rows()] == ["proj-a/work"]

    write_config("[notices]\ntell_stalls = false\n")
    monkeypatch.setattr(notices, "read", lambda **_kwargs: pytest.fail("the record was read"))

    assert notices.stalled_rows() == []
    assert notices.stalled_rows("proj-a/work") == []
    assert notices.stalled_rows("proj-a/work", settings=settings(tell_stalls=False)) == []


def test_next_the_list_and_the_page_show_no_old_stall_while_none_are_looked_for(
        tmp_path, add_project, write_config):
    from moxi_rounds import listing, opening, pagehandlers

    name = "proj-a/work"
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round(name, description="a placeholder round", by="planner", flow="fix")
    stall_row(name)

    def shown():
        [listed] = listing.rounds().rounds
        [on_page] = pagehandlers.Board().current()["rounds"]
        return [len(next_step.read(name)["stalls"]), len(listed.stalls),
                len(on_page["stalls"])]

    write_config("[notices]\ntell_stalls = true\n")
    assert shown() == [1, 1, 1]
    write_config("[notices]\ntell_stalls = false\n")
    assert shown() == [0, 0, 0]
