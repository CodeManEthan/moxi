"""The rounds timer's independent obligation clocks and durable stall floor."""

from types import SimpleNamespace

from moxi_rounds import decisions, next_step, notice_timer, notices, state, steps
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


def settings(minutes=60):
    return {"defaults.stall_notice_minutes": minutes, "projects": {}, "models": {}}


def group(stage="B1", *, state="waiting", reason="a check is owed"):
    return {"step": "check", "stage": stage, "state": state, "by": "checker",
            "questions": [], "waits": [{"reason": reason, "fix": "run it"}]}


def install_round(monkeypatch, groups):
    home = SimpleNamespace(project="proj-a", rounds_dir=SimpleNamespace())
    state = SimpleNamespace()
    monkeypatch.setattr(notice_timer.folders, "homes", lambda _settings: ([home], []))
    monkeypatch.setattr(notice_timer.folders, "slugs", lambda _rounds_dir: ["work"])
    monkeypatch.setattr(notice_timer.showing, "show", lambda *_args, **_kwargs:
                        SimpleNamespace(state=state, project_lead="lead-a"))
    monkeypatch.setattr(notice_timer.next_step, "read", lambda *_args, **_kwargs:
                        {"groups": groups()})
    monkeypatch.setattr(notice_timer.checking, "seen_of", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(notice_timer, "_lead", lambda *_args: "lead-a")
    monkeypatch.setattr(notice_timer, "_lander_retries", lambda **_kwargs: None)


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


def test_two_stages_keep_independent_revisions(monkeypatch):
    current = [group("B1"), group("B2")]
    install_round(monkeypatch, lambda: current)
    comms = FakeComms()
    notice_timer.scan(settings=settings(), comms=comms, clock=lambda: 0)

    current[1] = group("B2", reason="a different check is owed")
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
    question = {"kind": "question", "id": "Q1", "event": 1}
    found = SimpleNamespace(state=asked, name="proj-a/work", on_closed=lambda _name: False,
                            settings=settings(), project="proj-a")
    ready = next_step.group(
        found, steps.Step(steps.QUESTIONS, steps.READY, questions=("Q1",)), {},
        fill=False)
    held = steps.held_by(asked, "B1", name="proj-a/work",
                         on_closed=found.on_closed)
    blocked = next_step.group(
        found, steps.Step(steps.BUILD, steps.NOT_BUILT, stage="B1", waits=held), {},
        fill=False)
    assert ready["causes"] == [question]
    assert blocked["causes"] == [question]
    assert notices.operator_wait(ready, asked)
    assert notices.operator_wait(blocked, asked)
    assert not notices.operator_wait(blocked, state.State())
    mixed = next_step.group(
        found, steps.Step(steps.BUILD, steps.WAITING, stage="B1",
                          waits=(*held, Unmet("trace is owed", "fold it"))), {},
        fill=False)
    assert not notices.operator_wait(mixed, asked)


def test_ready_ratification_uses_the_authoritative_decision_set(monkeypatch):
    decision = SimpleNamespace(key="B1.M1", raised=4, weight="major", text="Keep it.")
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
    assert ready["causes"] == [{"kind": "decision", "id": "B1.M1", "event": 4,
                                 "ratify": "majors"}]
    assert notices.operator_wait(ready, folded)

    blocked = next_step.group(
        found, steps.Step(steps.RATIFY, steps.READY, waits=(wait,)), {},
        seen={None: SimpleNamespace(ratify="off")}, fill=False)
    assert blocked["causes"] == [{"kind": "internal", "reason": wait.reason,
                                   "fix": wait.fix}]
    assert not notices.operator_wait(blocked, folded)


def test_revision_changes_with_queue_head_and_threshold_while_words_stay_the_same():
    group_ = {**group(), "queue": {"batch": None, "state": "queued"}, "causes": []}
    folded = state.State()
    first = notices.revision(group_, folded, seen=SimpleNamespace(head="a"),
                             stall_notice_minutes=60)
    queued = notices.revision({**group_, "queue": {"batch": "batch-new",
                                                    "state": "queued"}}, folded,
                              seen=SimpleNamespace(head="a"), stall_notice_minutes=60)
    moved = notices.revision(group_, folded, seen=SimpleNamespace(head="b"),
                             stall_notice_minutes=60)
    setting = notices.revision(group_, folded, seen=SimpleNamespace(head="a"),
                               stall_notice_minutes=90)
    assert len({first, queued, moved, setting}) == 4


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
