"""The rounds timer's independent obligation clocks and durable stall floor."""

from types import SimpleNamespace

from moxi_rounds import notice_timer, notices


class FakeComms:
    def __init__(self):
        self.calls = []

    def retry_told(self, _module, *, prefix):
        return ()

    def queue_owner(self):
        return "owner-a"

    def tell(self, module, sender, key, to, text, **options):
        names = list(dict.fromkeys([*to, "owner-a"]))
        self.calls.append((module, sender, tuple(key), tuple(names), text, options))
        sends = tuple(SimpleNamespace(
            to=(name,), state="sent", tries=(), deliveries={name: "live"},
            why="", message_id=f"m-{len(self.calls)}") for name in names)
        return SimpleNamespace(sends=sends, why="")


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
    assert [one["event"] for one in written] == [notices.SENT]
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
    state = SimpleNamespace(history=[])
    ready = {**group(state="ready"), "by": "operator"}
    assert notices.operator_wait(ready, state)
    assert not notices.operator_wait(group(reason="trace is owed"), state)
