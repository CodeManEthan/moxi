"""The ready list: a stage that has read ready with nobody on it for the set days is
named once, in a list sent at most once a day, and shown by `moxi rounds list`; and
`moxi-rounds-notices --ready-list` prints what a pass would send, writing nothing."""

from types import SimpleNamespace

import pytest
from moxi import times as moxi_times
from test_notice_timer import FakeComms, settings
from test_stall_scan import NAME, World, check, commissioned, event, fold, job, opened, stage

from moxi_rounds import (commissioning, finished, listing, log, module, next_step,
                         notice_timer, notices, opening, places, queue_read, starting,
                         steps)
from moxi_rounds import settings as own
from moxi_rounds import state as states
from moxi_rounds.errors import RoundsError

DAY = 86400
HOUR = 3600
STEP = 15 * 60
OTHER = "proj-a/other"
THIRD = "proj-a/third"
PTR = "comms:40"


def conf(days=7, *, tell_stalls=True, timer=True, projects=None, worktree_dir=None):
    """The settings a pass reads, with `ready_notice_days` at `days`."""
    found = settings(tell_stalls=tell_stalls)
    found.update({"defaults.ready_notice_days": days, "notices.timer": timer,
                  "projects": projects or {}, "worktree_dir": worktree_dir})
    return found


def at(n, type_, when, **fields):
    """An event `n` of the type `type_` written at `when`, seconds since the epoch."""
    return {**event(n, type_, **fields), "at": log.stamp(when)}


def hold(n, stage_id="B1", *, state=states.HELD, when=0):
    fields = {"state": state, "record": PTR}
    if stage_id is not None:
        fields["stage"] = stage_id
    return at(n, "hold.marked", when, **fields)


class Ready(World):
    """`World` with a project's own log per project (`registers`) and projects whose
    rounds can't be listed (`unlisted`)."""

    def __init__(self, monkeypatch, **kwargs):
        super().__init__(monkeypatch, **kwargs)
        self.registers = {}
        self.unlisted = set()
        self.launcher_reads = 0
        if kwargs.get("launcher", "stub") == "stub":
            monkeypatch.setattr(notice_timer, "_read_launcher", self._launcher)

    def _launcher(self, _since):
        self.launcher_reads += 1
        return tuple(self.jobs), tuple(self.launches)

    def _slugs(self, rounds_dir):
        if rounds_dir.project in self.unlisted:
            raise RoundsError(f"{rounds_dir.project}: the rounds folder can't be listed")
        return super()._slugs(rounds_dir)

    def _show(self, name, **kwargs):
        found = super()._show(name, **kwargs)
        found.register = self.registers.get(name.split("/", 1)[0])
        return found

    def run(self, when, comms, setting=None, **kwargs):
        return notice_timer.scan(settings=conf() if setting is None else setting,
                                 comms=comms, clock=lambda: when, **kwargs)


def ready_calls(comms):
    """Each ready list sent: `(recipients, text, options)`."""
    return [(call[3], call[4], call[5]) for call in comms.calls
            if call[2][:2] == ("stalls", "ready")]


def named(comms, recipient="owner-a"):
    """Every `(round, stage)` the ready lists sent to `recipient` named, in order."""
    found = []
    for to, text, _options in ready_calls(comms):
        if to == (recipient,):
            found += [tuple(line[2:].split(":", 1)[0].split(" "))
                      for line in text.splitlines() if line.startswith("- ")]
    return found


def line(name, scope, since, days, lead, kind="--kind KIND", *, first=True):
    """A stage's line of the ready list; `first` for a round's first commission with no
    finished line, which the typed command takes with the option."""
    who = f"lead {lead}" if lead else "no lead"
    option = " --finished-line TEXT" if first else ""
    return (f"- {name} {scope}: ready since {moxi_times.moment(log.stamp(since))} "
            f"({days} {'day' if days == 1 else 'days'}), {who}. Next: moxi rounds "
            f"commission {name} {scope} --builder NAME {kind}{option}")


HINT = "If one waits on purpose: moxi rounds mark ROUND STAGE --park --record PTR"


# -- when a stage is named ---------------------------------------------------------------

def test_a_stage_ready_for_six_days_is_not_named_and_one_ready_for_eight_is_named_once(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.run(6 * DAY, comms)
    assert comms.calls == []
    world.run(8 * DAY, comms)
    assert sorted(to for to, _text, _options in ready_calls(comms)) == [
        ("lead-a",), ("owner-a",)]
    for when in (8 * DAY + STEP, 9 * DAY, 10 * DAY, 30 * DAY):
        world.run(when, comms)
    assert len(comms.calls) == 2
    assert named(comms) == [(NAME, "B1")] and named(comms, "lead-a") == [(NAME, "B1")]


def test_three_passes_on_one_day_send_one_list_and_the_next_day_names_only_what_is_new(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(lead=None), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.add(OTHER, fold(opened(lead=None), stage(2, "B2")))
    world.run(DAY, comms)
    for when in (7 * DAY, 7 * DAY + HOUR, 7 * DAY + 2 * HOUR):
        world.run(when, comms)
    assert named(comms) == [(NAME, "B1")]
    world.run(8 * DAY, comms)
    assert named(comms) == [(NAME, "B1"), (OTHER, "B2")]
    world.run(9 * DAY, comms)
    world.run(10 * DAY, comms)
    assert len(comms.calls) == 2


def test_a_stage_due_23_hours_after_a_list_waits_and_is_told_at_24(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(lead=None), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.add(OTHER, fold(opened(lead=None), stage(2, "B2")))
    world.run(23 * HOUR, comms)
    world.run(7 * DAY, comms)
    world.run(7 * DAY + 23 * HOUR, comms)
    assert named(comms) == [(NAME, "B1")]
    world.run(8 * DAY - STEP, comms)
    assert len(comms.calls) == 1
    world.run(8 * DAY, comms)
    assert named(comms) == [(NAME, "B1"), (OTHER, "B2")]


# -- what holds a stage out --------------------------------------------------------------

def test_a_stage_on_hold_is_never_named_by_its_own_mark_or_its_projects(monkeypatch):
    world = Ready(monkeypatch)
    world.add("proj-a/own", fold(opened(), stage(2), hold(3)))
    world.registers["proj-b"] = fold(hold(1, None))
    world.add("proj-b/held", fold(opened(), stage(2)))
    world.add("proj-b/later", fold(opened(), at(2, "stage.declared", 10,
                                                  id="B1", repo="proj-b", branch="w")))
    world.add("proj-b/freed", fold(opened(), stage(2), hold(3, state=states.RELEASED)))
    comms = FakeComms()
    for when in (0, 8 * DAY, 9 * DAY, 20 * DAY):
        world.run(when, comms)
    assert named(comms) == [("proj-b/freed", "B1")]
    assert {(row.name, row.scope) for row in notices.book().ready.values()} == {
        ("proj-b/freed", "B1")}


def test_a_hold_after_five_days_ends_the_row_and_its_release_starts_a_full_wait(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.add(NAME, fold(opened(), stage(2), hold(3, when=5 * DAY)))
    world.run(5 * DAY, comms)
    assert notices.book().ready == {}
    world.add(NAME, fold(opened(), stage(2), hold(3, when=5 * DAY),
                         hold(4, state=states.RELEASED, when=6 * DAY)))
    world.run(6 * DAY, comms)
    world.run(12 * DAY + 23 * HOUR, comms)
    assert comms.calls == []
    world.run(13 * DAY, comms)
    assert named(comms) == [(NAME, "B1")]


def asked(n, stage_id="B1"):
    return event(n, "question.asked", id="Q1", text="Which way?", blocks=[stage_id],
                 state="open", asked_by="planner", asked_at=log.stamp(0), **{"from": "x"})


NOT_LISTED = {
    "an after": lambda: fold(opened(), stage(2, "B2"), stage(3, "B1", after=["B2"]),
                             commissioned(4, "B2")),
    "a need": lambda: fold(opened(), stage(2, needs_=["proj-z/gone:B1"])),
    "an open question": lambda: fold(opened(), stage(2), asked(3)),
    "a design not frozen": lambda: fold(opened(flow="full"), stage(2)),
    "a design not verified": lambda: fold(
        opened(flow="full"), stage(2), event(3, "design.frozen", version=1, digest="d" * 64)),
    "an open build": lambda: fold(opened(), stage(2), commissioned(3)),
    "a finished build": lambda: fold(opened(), stage(2), commissioned(3),
                                     event(4, "finish.done", stage="B1")),
    "a recorded start": lambda: fold(opened(), stage(2),
                                     event(3, "stage.start_set", stage="B1", builder="coder")),
    "a child round": lambda: fold(opened(), event(2, "stage.declared", id="B1",
                                                   round="proj-a/child")),
    "a stage that left the plan": lambda: fold(
        opened(), stage(2), event(3, "ruling.recorded", id="C1", text="Out.", record=PTR,
                                  rules="unstage:B1")),
    "a round with no stage": lambda: fold(opened()),
    "a round that ended": lambda: fold(opened(), stage(2), event(3, "round.closed")),
}


@pytest.mark.parametrize("case", sorted(NOT_LISTED))
def test_a_stage_that_does_not_read_ready_with_nobody_on_it_is_not_listed(monkeypatch, case):
    world = Ready(monkeypatch)
    world.add(NAME, NOT_LISTED[case]())
    comms = FakeComms()
    for when in (0, 8 * DAY, 9 * DAY):
        world.run(when, comms)
    assert (NAME, "B1") not in named(comms)
    assert not any(row.scope == "B1" for row in notices.book().ready.values())


@pytest.mark.parametrize("kind", ["running", "waiting", "held", "by-folder"])
def test_an_open_queue_job_of_the_stage_keeps_it_off_the_list(monkeypatch, tmp_path, kind):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    setting = conf(worktree_dir=str(tmp_path / "trees"))
    if kind == "by-folder":
        place = places.worktree_place(setting, "proj-a", "work")
        world.jobs.append(job("running", name=None, stage=None, work_dir=str(place)))
    else:
        world.jobs.append(job(kind))
    comms = FakeComms()
    for when in (0, 8 * DAY):
        world.run(when, comms, setting)
    assert ready_calls(comms) == [] and notices.book().ready == {}
    world.jobs[0]["state"] = "done"
    world.run(8 * DAY + STEP, comms, setting)
    assert len(notices.book().ready) == 1 and ready_calls(comms) == []


# -- when the wait starts over -----------------------------------------------------------

def test_a_stage_commissioned_and_dropped_between_two_passes_starts_its_wait_over(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.add(NAME, fold(opened(), stage(2),
                         at(3, "build.commissioned", 3 * DAY, stage="B1", repo="proj-a",
                            branch="work", base="b" * 40, target="main", builder="coder"),
                         at(4, "build.dropped", 3 * DAY + HOUR, stage="B1")))
    world.run(4 * DAY, comms)
    [row] = notices.book().ready.values()
    assert row.at == log.stamp(4 * DAY)
    world.run(8 * DAY, comms)
    assert comms.calls == []
    world.run(11 * DAY, comms)
    assert named(comms) == [(NAME, "B1")]


def test_a_gap_of_a_night_or_of_three_days_with_no_pass_does_not_start_the_wait_over(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    comms = FakeComms()
    for when in (0, 10 * HOUR, 2 * DAY, 5 * DAY):
        world.run(when, comms)
    [row] = notices.book().ready.values()
    assert row.at == log.stamp(0)
    world.run(7 * DAY, comms)
    assert named(comms) == [(NAME, "B1")]
    assert notices.book().ready[row.id].at == log.stamp(0)


# -- the messages ------------------------------------------------------------------------

def test_the_owner_gets_every_stage_with_its_lead_and_each_lead_its_own(monkeypatch):
    world = Ready(monkeypatch)
    world.add("proj-a/one", fold(opened(lead="lead-a"), stage(2)))
    world.add("proj-a/two", fold(opened(lead="lead-b"), stage(2)))
    world.add("proj-a/three", fold(opened(lead="owner-a"), stage(2)))
    world.add("proj-a/four", fold(opened(lead=None), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.run(7 * DAY, comms)
    calls = {to: (text, options) for to, text, options in ready_calls(comms)}
    assert sorted(calls) == [("lead-a",), ("lead-b",), ("owner-a",)]
    owner_text = calls[("owner-a",)][0]
    assert owner_text == "\n".join([
        "4 stages are ready and nobody has started them.",
        line("proj-a/four", "B1", 0, 7, None),
        line("proj-a/one", "B1", 0, 7, "lead-a"),
        line("proj-a/three", "B1", 0, 7, "owner-a"),
        line("proj-a/two", "B1", 0, 7, "lead-b"),
        HINT])
    assert calls[("lead-a",)][0] == "\n".join([
        "1 stage is ready and nobody has started it.",
        line("proj-a/one", "B1", 0, 7, "lead-a"), HINT])
    assert named(comms, "lead-b") == [("proj-a/two", "B1")]
    assert all(options.get("heads_up") is None for _text, options in calls.values())
    told = [one for one in notices.read() if one["event"] == notices.TOLD]
    assert all(one["heads_up"] is None and one["stalls"] == [] for one in told)
    assert all(one["key"][:2] == ["stalls", "ready"] for one in told)


def test_a_stage_line_prints_the_commission_next_prints_and_the_finished_line_where_due(
        monkeypatch):
    world = Ready(monkeypatch)
    rounds = {
        # A first commission with no finished line: the typed command takes the option.
        "proj-a/first": ("B1", fold(opened(lead="lead-a"), stage(2))),
        # Its line is on record already.
        "proj-a/said": ("B1", fold(opened(lead="lead-a"), stage(2),
                                   event(3, finished.EVENT, line="quiet", by="lead-a",
                                         source=finished.COMMISSION))),
        # Commissioned before: B1's first build is on record, dropped since.
        "proj-a/later": ("B1", fold(opened(lead="lead-a"), stage(2), commissioned(3),
                                    event(4, "build.dropped", stage="B1", by="lead"))),
    }
    for name, (_stage_id, state) in rounds.items():
        world.add(name, state)
    comms = FakeComms()
    world.run(0, comms)
    world.run(7 * DAY, comms)
    [text] = [text for to, text, _options in ready_calls(comms) if to == ("owner-a",)]
    shown = {one[2:].split(":", 1)[0]: one for one in text.splitlines()
             if one.startswith("- ")}
    assert sorted(shown) == ["proj-a/first B1", "proj-a/later B1", "proj-a/said B1"]

    for name, (stage_id, state) in rounds.items():
        step = steps.one(state, steps.COMMISSION, stage_id, name=name)
        found = SimpleNamespace(name=name, state=state, settings=conf())
        [printed, *_kinds] = next_step._commission(found, step)["then"]
        assert shown[f"{name} {stage_id}"].endswith(f"Next: {printed}")
    assert shown["proj-a/first B1"].endswith("--kind KIND --finished-line TEXT")
    assert "--finished-line" not in shown["proj-a/said B1"]
    assert "--finished-line" not in shown["proj-a/later B1"]


def test_a_stage_named_once_is_not_named_again_after_a_new_wait_and_is_still_listed(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.run(7 * DAY, comms)
    assert len(comms.calls) == 2
    world.add(NAME, fold(opened(), stage(2),
                         at(3, "build.commissioned", 8 * DAY, stage="B1", repo="proj-a",
                            branch="work", base="b" * 40, target="main", builder="coder"),
                         at(4, "build.dropped", 8 * DAY + HOUR, stage="B1")))
    for when in (9 * DAY, 16 * DAY, 17 * DAY, 30 * DAY):
        world.run(when, comms)
    assert len(comms.calls) == 2
    [shown] = notices.ready_stage_rows(NAME, now=log.stamp(30 * DAY), settings=conf())
    assert shown == {"name": NAME, "scope": "B1", "since": log.stamp(9 * DAY)}


class Killed(BaseException):
    """A pass killed outright, not a comms error the pass catches."""


@pytest.mark.parametrize("point", ["before-first-send", "after-first-send",
                                   "between-told-rows"])
def test_a_pass_killed_at_any_point_tells_each_recipient_each_stage_once(monkeypatch, point):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    world.add(OTHER, fold(opened(lead="lead-b"), stage(2, "B2")))
    comms = FakeComms()
    world.run(0, comms)
    real_append, real_tell = notices.append, comms.tell
    armed = {"on": True}

    def kill():
        armed["on"] = False
        raise Killed()

    def append(one, **kwargs):
        if armed["on"] and point == "between-told-rows" and one.get("event") == notices.TOLD \
                and not one.get("owner"):
            kill()
        return real_append(one, **kwargs)

    def tell(module_name, sender, key, to, text, **options):
        if armed["on"] and point == "before-first-send":
            kill()
        found = real_tell(module_name, sender, key, to, text, **options)
        if armed["on"] and point == "after-first-send":
            kill()
        return found

    monkeypatch.setattr(notice_timer.notices, "append", append)
    comms.tell = tell
    for when in range(7 * DAY, 9 * DAY, 6 * HOUR):
        try:
            world.run(when, comms)
        except Killed:
            pass
    assert not armed["on"]
    assert sorted(named(comms)) == sorted([(NAME, "B1"), (OTHER, "B2")])
    assert named(comms, "lead-a") == [(NAME, "B1")]
    assert named(comms, "lead-b") == [(OTHER, "B2")]


def test_a_list_and_a_stall_in_one_pass_are_two_messages_and_the_list_is_no_stall(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add(OTHER, fold(opened(), stage(2, "B2")))
    comms = FakeComms()
    world.run(0, comms)
    world.add(NAME, fold(opened(), stage(2), commissioned(3)), check())
    notices.append({"event": notices.FREE, "id": "free-1", "name": NAME, "scope": "B1",
                    "step": "build", "confirmed": log.stamp(7 * DAY - STEP)},
                   now=7 * DAY - HOUR)
    world.run(7 * DAY, comms)
    owner = [call for call in comms.calls if call[3] == ("owner-a",)]
    assert len(owner) == 2 and len({call[2] for call in owner}) == 2
    assert any(call[4].startswith("1 stage is stuck") for call in owner)
    assert named(comms) == [(OTHER, "B2")]
    stalled = notices.stalled_rows(settings=conf())
    assert [(one["name"], one["scope"]) for one in stalled] == [(NAME, "B1")]
    assert notices.stalled_rows(OTHER, settings=conf()) == []
    assert sorted(call[3] for call in comms.calls if call[2][1] != "ready") == [
        ("lead-a",), ("owner-a",)]


# -- the setting -------------------------------------------------------------------------

def test_zero_days_sends_nothing_and_the_list_still_shows_the_stage(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    comms = FakeComms()
    for when in (0, 8 * DAY, 30 * DAY):
        world.run(when, comms, conf(0))
    assert comms.calls == []
    assert [one["scope"] for one in notices.ready_stage_rows(
        NAME, now=log.stamp(HOUR), settings=conf(0))] == ["B1"]
    assert notices.ready_stage_rows(NAME, now=log.stamp(HOUR), settings=conf(7)) == []
    world.run(31 * DAY, comms, conf(7))
    assert named(comms) == [(NAME, "B1")]


def test_a_projects_own_number_wins_over_the_default(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(lead=None), stage(2)))
    world.add("proj-b/work", fold(opened(lead=None), stage(2)))
    comms = FakeComms()
    setting = conf(0, projects={"proj-a": {"ready_notice_days": 3}})
    world.run(0, comms, setting)
    world.run(3 * DAY, comms, setting)
    world.run(30 * DAY, comms, setting)
    assert named(comms) == [(NAME, "B1")]


def test_tell_stalls_false_writes_sends_and_shows_nothing(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    comms = FakeComms()
    for when in (0, 8 * DAY):
        world.run(when, comms, conf(tell_stalls=False))
    assert notices.read() == [] and comms.calls == []
    notices.append({"event": notices.READY, "id": "ready-1", "name": NAME, "scope": "B1"},
                   now=0)
    assert notices.ready_stage_rows(NAME, now=log.stamp(8 * DAY),
                                    settings=conf(tell_stalls=False)) == []


# -- what can't be read ------------------------------------------------------------------

def plant(name=NAME, scope="B1", identity="ready-1", when=0):
    notices.append({"event": notices.READY, "id": identity, "name": name, "scope": scope},
                   now=when)


@pytest.mark.parametrize("launcher", ["old", "raises"])
def test_a_launcher_that_cannot_be_read_tells_and_ends_nothing(monkeypatch, capsys, launcher):
    world = Ready(monkeypatch, launcher=launcher)
    world.add(NAME, fold(opened(), stage(2)))
    world.add(OTHER, fold(opened(), stage(2), commissioned(3)))
    plant()
    plant(OTHER, identity="ready-2")
    comms = FakeComms()
    world.run(8 * DAY, comms)
    assert comms.calls == [] and set(notices.book().ready) == {"ready-1", "ready-2"}
    assert "launcher" in capsys.readouterr().err


def test_no_launcher_at_all_keeps_the_rule(monkeypatch):
    world = Ready(monkeypatch, launcher="absent")
    world.add(NAME, fold(opened(), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.run(7 * DAY, comms)
    assert named(comms) == [(NAME, "B1")]


def test_what_cannot_be_read_is_neither_told_nor_ended_and_the_others_are(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    world.add("proj-a/broken", fold(opened(), stage(2)))
    world.add("proj-b/blind", fold(opened(), stage(2), commissioned(3)))
    world.add("proj-c/unlisted", fold(opened(), stage(2), commissioned(3)))
    world.broken.add("proj-a/broken")
    world.project_blind.add("proj-b/blind")
    world.unlisted.add("proj-c")
    plant("proj-a/broken", identity="ready-broken")
    plant("proj-b/blind", identity="ready-blind")
    plant("proj-c/unlisted", identity="ready-unlisted")
    comms = FakeComms()
    world.run(0, comms)
    world.run(8 * DAY, comms)
    assert named(comms) == [(NAME, "B1")]
    assert {"ready-broken", "ready-blind", "ready-unlisted"} <= set(notices.book().ready)


def test_the_rows_of_a_round_that_ended_or_is_no_longer_listed_end(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    world.add(OTHER, fold(opened(), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    assert len(notices.book().ready) == 2
    world.add(NAME, fold(opened(), stage(2), event(3, "round.closed")))
    world.states.pop(OTHER)
    world.run(STEP, comms)
    assert notices.book().ready == {}


def test_a_pass_folds_the_record_once_and_reads_the_launcher_once(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    world.add(OTHER, fold(opened(), stage(2), commissioned(3)), check())
    comms = FakeComms()
    world.run(0, comms)
    reads = []
    real_read = notices.read
    monkeypatch.setattr(notices, "read", lambda **kwargs: reads.append(1) or real_read(**kwargs))
    world.launcher_reads = 0
    world.run(7 * DAY, comms)
    assert named(comms) == [(NAME, "B1")]
    assert len(reads) == 1 and world.launcher_reads == 1


# -- the record --------------------------------------------------------------------------

def old_kinds():
    """One row of each kind the record held before the ready list, as a pass writes
    them."""
    return [
        {"at": log.stamp(0), "event": notices.FREE, "id": "free-1", "name": NAME,
         "scope": "B1", "step": "build", "confirmed": log.stamp(0)},
        {"at": log.stamp(10), "event": notices.FREE, "id": "free-2", "name": OTHER,
         "scope": "B2", "step": "build", "confirmed": log.stamp(10)},
        {"at": log.stamp(20), "event": notices.TOLD, "id": "told-1", "recipient": "owner-a",
         "owner": True, "text": "1 stage is stuck", "key": ["stalls", "owner-a", "told-1"],
         "heads_up": None, "stalls": [{"name": NAME, "scope": "B1", "step": "build",
                                       "free": "free-1", "since": log.stamp(0)}]},
        {"at": log.stamp(30), "event": notices.SENT, "told": "told-1",
         "delivery": [{"to": "owner-a", "delivery": "live", "owner": True, "why": "",
                       "message_id": "m-1"}]},
        {"at": log.stamp(40), "event": notices.ENDED, "id": "free-2"},
        {"at": log.stamp(50), "event": notices.PASS, "unconfirmed": []},
        {"at": log.stamp(60), "event": notices.JOB_HELD, "id": "held-1", "name": THIRD,
         "scope": "B3"},
        {"at": log.stamp(70), "event": notices.BEHIND, "id": "behind-1", "prefix": "/opt/app",
         "host": "build-host", "owner": "director-a", "rounds": [NAME]},
    ]


def ready_kinds():
    """A ready row, one ended, and a list's told row with its sent row."""
    return [
        {"at": log.stamp(15), "event": notices.READY, "id": "ready-1", "name": OTHER,
         "scope": "B4"},
        {"at": log.stamp(16), "event": notices.READY, "id": "ready-2", "name": NAME,
         "scope": "B5"},
        {"at": log.stamp(25), "event": notices.TOLD, "id": "told-2", "recipient": "owner-a",
         "owner": True, "text": "1 stage is ready", "stalls": [],
         "ready": [{"name": OTHER, "scope": "B4", "row": "ready-1",
                    "since": log.stamp(15)}],
         "key": ["stalls", "ready", "told-2"], "heads_up": None},
        {"at": log.stamp(26), "event": notices.SENT, "told": "told-2",
         "delivery": [{"to": "owner-a", "delivery": "live", "owner": True, "why": "",
                       "message_id": "m-2"}]},
        {"at": log.stamp(45), "event": notices.ENDED, "id": "ready-2"},
    ]


def folded(rows):
    found = notices.Book({}, {}, {}, set(), [], {}, {})
    for one in sorted(rows, key=lambda row: row["at"]):
        found.add(one)
    return found


def test_the_old_kinds_of_row_fold_as_before_and_ready_rows_change_none_of_them():
    before = folded(old_kinds())
    assert list(before.free) == ["free-1"] and before.free["free-1"].confirmed == log.stamp(50)
    assert list(before.held) == ["held-1"] and list(before.behind) == ["behind-1"]
    assert before.ready == {}
    after = folded(old_kinds() + ready_kinds())
    assert (after.free, after.held, after.behind) == (before.free, before.held,
                                                       before.behind)
    assert list(after.ready) == ["ready-1"]
    assert after.told["told-2"].ready[0]["row"] == "ready-1"
    assert after.told["told-2"].stalls == ()
    assert notices.stalled_rows(settings=conf(), folded=after) == notices.stalled_rows(
        settings=conf(), folded=before)
    when = log.stamp(5 * notices.HELD_JOB_S)
    assert notices.held_job_rows(now=when, settings=conf(), folded=after) == (
        notices.held_job_rows(now=when, settings=conf(), folded=before))


# -- the dry run -------------------------------------------------------------------------

def dry(world, when, *, comms=None, setting=None, owner="owner-a"):
    """What `ready_list` prints at `when`, and its exit code."""
    lines = []
    if comms is None:
        comms = FakeComms()
    if owner != "owner-a":
        comms.queue_owner = lambda: owner
    code = notice_timer.ready_list(settings=conf() if setting is None else setting,
                                   comms=comms, clock=lambda: when, say=lines.append)
    return code, "\n".join(lines)


PASS_PARTS = ("_start_ready", "_close_installed", "_lander_retries")


def no_side_effects(monkeypatch, *, allow=False):
    """Make the parts of a pass that start, close or retry anything refuse to run, or
    with `allow` run as the world's no-ops again."""
    def refuse(**_kwargs):
        raise AssertionError("the dry run must not start, close or retry anything")

    for name in PASS_PARTS:
        monkeypatch.setattr(notice_timer, name, (lambda **_kwargs: None) if allow else refuse)


def test_a_list_due_now_is_printed_as_the_next_pass_sends_it(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    world.add(OTHER, fold(opened(lead="lead-b"), stage(2, "B2")))
    comms = FakeComms()
    world.run(0, comms)
    record = notices.read()
    no_side_effects(monkeypatch)
    quiet = FakeComms()
    code, printed = dry(world, 7 * DAY, comms=quiet)
    assert code == 0 and quiet.calls == [] and notices.read() == record
    no_side_effects(monkeypatch, allow=True)
    world.run(7 * DAY, comms)
    sent = {to[0]: text for to, text, _options in ready_calls(comms)}
    assert printed == "\n".join([
        "A pass now would send:",
        "To owner-a, the queue owner:", sent["owner-a"], "",
        "To lead-b:", sent["lead-b"], "",
        "To lead-a:", sent["lead-a"], ""])


def test_with_none_due_the_next_list_and_its_moment_are_printed(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(lead=None), stage(2)))
    comms = FakeComms()
    world.run(0, comms)
    world.add(OTHER, fold(opened(lead=None), stage(2, "B2")))
    world.run(2 * DAY, comms)
    code, printed = dry(world, 3 * DAY)
    assert code == 0
    world.run(7 * DAY, comms)
    [(_to, text, _options)] = ready_calls(comms)
    assert printed == "\n".join([
        "Nothing is due now. The next list would go out at the first pass from "
        f"{moxi_times.moment(log.stamp(7 * DAY))}, if nothing changes:",
        "To owner-a, the queue owner:", text, "", "1 later list would follow."])


def test_an_empty_record_with_ready_stages_gives_the_first_list(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    code, printed = dry(world, 0)
    assert code == 0 and notices.read() == []
    comms = FakeComms()
    world.run(0, comms)
    world.run(7 * DAY, comms)
    sent = {to[0]: text for to, text, _options in ready_calls(comms)}
    assert printed.startswith("Nothing is due now. The next list would go out at the "
                              f"first pass from {moxi_times.moment(log.stamp(7 * DAY))}")
    assert f"To owner-a, the queue owner:\n{sent['owner-a']}\n" in printed
    assert f"To lead-a:\n{sent['lead-a']}\n" in printed


def test_the_dry_run_says_why_nothing_would_be_sent(monkeypatch):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    world.add("proj-b/work", fold(opened(), stage(2)))
    plant()
    _code, nobody = dry(world, 8 * DAY, owner="")
    assert "no queue owner is set, so nothing would be sent" in nobody
    assert "To the queue owner:\n1 stage is ready" in nobody and "To lead-a" not in nobody
    _code, off = dry(world, 8 * DAY, setting=conf(tell_stalls=False))
    assert off == "notices.tell_stalls is false: no stage is listed, told or shown as ready."
    _code, no_timer = dry(world, 8 * DAY, setting=conf(timer=False))
    assert no_timer.startswith("notices.timer is false: no pass runs")
    _code, zero = dry(world, 8 * DAY,
                      setting=conf(projects={"proj-b": {"ready_notice_days": 0}}))
    assert "proj-b: ready_notice_days is 0, so no list names its stages." in zero
    assert "proj-a: ready_notice_days" not in zero


def test_with_no_comms_the_dry_run_says_so_and_prints_the_owners_list(monkeypatch, capsys):
    world = Ready(monkeypatch)
    world.add(NAME, fold(opened(), stage(2)))
    plant()
    lines = []
    assert notice_timer.ready_list(settings=conf(), comms=None, clock=lambda: 8 * DAY,
                                   say=lines.append) == 0
    printed = "\n".join(lines)
    assert printed.startswith("comms is not available, so nothing would be sent.")
    assert "To the queue owner:\n1 stage is ready and nobody has started it." in printed


def test_an_unreadable_launcher_prints_no_list_and_exits_1(monkeypatch, capsys):
    world = Ready(monkeypatch, launcher="raises")
    world.add(NAME, fold(opened(), stage(2)))
    plant()
    code, printed = dry(world, 8 * DAY)
    assert code == 1 and "To " not in printed
    assert "the launcher can't be read" in capsys.readouterr().err


def test_main_refuses_an_unknown_argument_takes_help_and_runs_the_pass_with_none(
        monkeypatch, capsys):
    with pytest.raises(SystemExit) as refused:
        notice_timer.main(["--ready"])
    assert refused.value.code == 2
    with pytest.raises(SystemExit) as helped:
        notice_timer.main(["--help"])
    assert helped.value.code == 0 and "--ready-list" in capsys.readouterr().out
    passes, lists = [], []
    monkeypatch.setattr(notice_timer, "scan", lambda **kwargs: passes.append(kwargs))
    monkeypatch.setattr(notice_timer, "ready_list", lambda **kwargs: lists.append(1) or 0)
    assert notice_timer.main([]) == 0 and passes == [{}] and lists == []
    assert notice_timer.main(["--ready-list"]) == 0 and lists == [1]
    assert module.TIMERS == {"notices": {
        "command": "moxi-rounds-notices", "args": [], "every": "15m",
        "switch": "notices.timer",
        "doc": "retry queue notices and tell the owner about stalled rounds",
        "title": "Rounds notices",
        "purpose": "Advances rounds when their next step is due, retries queue notices and reports stalls."}}


# -- on real rounds ----------------------------------------------------------------------

@pytest.fixture
def real(tmp_path, add_project, monkeypatch):
    """`proj-a` with the round `a-round` in the fix flow and its stages B1, B2 and B3,
    B3 on hold; no launcher. Returns the rounds folder."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    opening.open_round("proj-a/a-round", description="a round", by="planner", flow="fix")
    rounds_dir = tmp_path / "notes" / "rounds"
    path = log.round_log(rounds_dir / "a-round")
    for stage_id in ("B1", "B2", "B3"):
        log.append(path, "stage.declared", {"id": stage_id, "repo": "proj-a",
                                             "branch": f"work-{stage_id.lower()}"},
                   by="planner")
    log.append(path, "hold.marked", {"stage": "B3", "state": states.HELD, "record": PTR},
               by="planner")
    monkeypatch.setattr(queue_read.modules, "available", lambda _name: False)
    return rounds_dir


def tree(root):
    return {str(one.relative_to(root)): one.read_bytes() for one in sorted(root.rglob("*"))
            if one.is_file()}


def test_the_dry_run_writes_nothing_and_starts_sends_and_closes_nothing(
        real, tmp_path, monkeypatch):
    comms = FakeComms()
    notice_timer.scan(comms=comms, clock=lambda: 0)
    assert {row.scope for row in notices.book().ready.values()} == {"B1", "B2"}
    before = tree(tmp_path)
    tells = []
    comms.tell = lambda *args, **kwargs: tells.append(args)
    monkeypatch.setattr(starting, "start_ready", lambda **_kwargs: tells.append("start"))
    monkeypatch.setattr(notice_timer, "_close_installed",
                        lambda **_kwargs: tells.append("close"))
    lines = []
    for when in (0, 7 * DAY):
        assert notice_timer.ready_list(comms=comms, clock=lambda when=when: when,
                                       say=lines.append) == 0
    assert tree(tmp_path) == before and tells == []
    printed = "\n".join(lines)
    assert printed.startswith("notices.timer is false")
    assert "proj-a/a-round B1" in printed and "B3" not in printed


def test_the_list_shows_ready_stages_from_the_last_pass_and_folds_the_record_once(
        real, monkeypatch):
    notice_timer.scan(comms=None, clock=lambda: 0)
    reads = []
    real_read = notices.read
    monkeypatch.setattr(notices, "read", lambda **kwargs: reads.append(1) or real_read(**kwargs))
    [one] = listing.rounds(now=log.stamp(8 * DAY)).rounds
    assert [row["scope"] for row in one.ready_stages] == ["B1", "B2"]
    assert len(reads) == 1


def _with_shipped_kinds(days=7):
    shipped = own.load()
    setting = conf(days)
    setting.update({"kinds": shipped["kinds"], "levels": shipped["levels"]})
    return setting


def test_the_ready_list_with_shipped_kinds_prints_the_kinds_sentence_once_under_the_list(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add("proj-a/one", fold(opened(lead="lead-a"), stage(2, "B1")))
    world.add("proj-a/two", fold(opened(lead="lead-a"), stage(2, "B2")))
    setting = _with_shipped_kinds()
    told = commissioning.printed_kind(states.State(), settings=setting)
    assert told.kinds is not None and told.kinds.startswith("the kinds are: red-main")
    kinds_line = f"{told.kinds[0].upper()}{told.kinds[1:]}"
    comms = FakeComms()
    world.run(0, comms, setting)
    world.run(7 * DAY, comms, setting)
    calls = {to: text for to, text, _options in ready_calls(comms)}
    expected = "\n".join([
        "2 stages are ready and nobody has started them.",
        line("proj-a/one", "B1", 0, 7, "lead-a"),
        line("proj-a/two", "B2", 0, 7, "lead-a"),
        kinds_line,
        HINT])
    assert calls[("owner-a",)] == expected
    assert calls[("lead-a",)] == expected
    stage_lines = [one for one in expected.splitlines() if one.startswith("- ")]
    assert all(one.endswith("--builder NAME --kind KIND --finished-line TEXT") for one in stage_lines)
    assert expected.lower().count("the kinds are:") == 1


def test_the_ready_list_names_a_rounds_kind_and_omits_the_kinds_sentence_when_none_is_kind(
        monkeypatch):
    world = Ready(monkeypatch)
    world.add("proj-a/work", fold(
        opened(lead="lead-work"), stage(2, "B1"),
        event(3, "ruling.recorded", id="C1", text="Plain work.", record=PTR,
              build_kind="work")))
    world.add("proj-a/unblocks", fold(
        opened(lead="lead-work"), stage(2, "B1"),
        event(3, "ruling.recorded", id="C1", text="Unblocks work.", record=PTR,
              build_kind="unblocks")))
    world.add("proj-a/plain", fold(opened(lead="lead-plain"), stage(2, "B1")))
    world.add("proj-a/unruled", fold(
        opened(lead="lead-plain"), stage(2, "B1"),
        event(3, "ruling.recorded", id="C1", text="Priority work.", record=PTR,
              build_kind="ruled")))
    setting = _with_shipped_kinds()
    told = commissioning.printed_kind(states.State(), settings=setting)
    kinds_line = f"{told.kinds[0].upper()}{told.kinds[1:]}"
    comms = FakeComms()
    world.run(0, comms, setting)
    world.run(7 * DAY, comms, setting)
    calls = {to: text for to, text, _options in ready_calls(comms)}
    assert calls[("lead-work",)] == "\n".join([
        "2 stages are ready and nobody has started them.",
        line("proj-a/unblocks", "B1", 0, 7, "lead-work", "--kind unblocks --unblocks REF"),
        line("proj-a/work", "B1", 0, 7, "lead-work", "--kind work"),
        HINT])
    assert "kinds are:" not in calls[("lead-work",)].lower()
    assert calls[("lead-plain",)] == "\n".join([
        "2 stages are ready and nobody has started them.",
        line("proj-a/plain", "B1", 0, 7, "lead-plain"),
        line("proj-a/unruled", "B1", 0, 7, "lead-plain"),
        kinds_line,
        HINT])
    assert calls[("owner-a",)] == "\n".join([
        "4 stages are ready and nobody has started them.",
        line("proj-a/plain", "B1", 0, 7, "lead-plain"),
        line("proj-a/unblocks", "B1", 0, 7, "lead-work", "--kind unblocks --unblocks REF"),
        line("proj-a/unruled", "B1", 0, 7, "lead-plain"),
        line("proj-a/work", "B1", 0, 7, "lead-work", "--kind work"),
        kinds_line,
        HINT])
    assert calls[("owner-a",)].lower().count("the kinds are:") == 1
