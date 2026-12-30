"""The driver's row 7: a hand-in reading `state: done` at a build's tip starts its
pictures through the queue, once per tip, with `drive` off, only where the project sets
`render.command`; what `next` and the hand-in say where it can't start them."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_queue_read import Launcher
from test_queue_read import job as queue_job
from test_queue_read import stand_in as launcher_in
from test_render_step import (ROUND, command, config, opened, repo, shoot,  # noqa: F401
                              stand_in, work)
from test_self_start import FakeComms

from moxi_rounds import (checking, driving, hand_in, log, next_step, places, step_launch,
                         step_workers)
from moxi_rounds import settings as own
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused, Unmet


def events(path: Path, kind: str) -> list[dict]:
    return [one for one in log.read_round(path) if one["type"] == kind]


def handed_in(path: Path, state: str = "done", *, verb: bool = False) -> None:
    """B1's hand-in of `state` at its tip: through the verb with `verb`, which wakes the
    driver, else through the API, which does not."""
    report = path.parent / "b1-build.md"
    report.write_text(f"# B1 build\n\n## Hand-in\n\nstate: {state}\n", encoding="utf-8")
    if verb:
        assert main(["hand-in", ROUND, "B1", str(report)]) == 0
    else:
        hand_in.hand_in(ROUND, "B1", report, by="coder")


def pictures(driven) -> driving.Decision:
    [one] = [d for d in driven.decisions if d.step == "render"]
    return one


def render_marks(path: Path) -> list[dict]:
    return [e for e in events(path, step_workers.EVENT) if e["step"] == "render"]


def next_then(name: str = ROUND) -> list[str]:
    said = next_step.read(name, settings=own.load(), run_trial=False)
    [group] = [g for g in said["groups"] if g["step"] == "render"]
    return group["then"]


def test_a_hand_in_done_at_the_tip_queues_the_pictures_once_with_drive_off(
        opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    comms = FakeComms()

    one = pictures(driving.drive(ROUND, comms=comms))

    assert (one.row, one.act, one.brief) == (7, driving.QUEUED, None), one.why
    assert one.key == ("B1", "render", work.rev())
    [marked] = render_marks(opened)
    assert (marked["queued"], marked["brief"], marked["actor"]) == (True, None,
                                                                    driving.ACTOR)
    [row] = [r for r in step_launch.queue_work() if r["step"] == "render"]
    assert row["brief"] is None and row["tip"] == work.rev()
    assert row["command"] == ["moxi", "rounds", "render", ROUND, "B1", "--tip", work.rev()]

    again = pictures(driving.drive(ROUND, comms=comms))
    assert again.act == driving.DECLINED and "the driver queued it" in again.why
    assert len(render_marks(opened)) == 1 and len(events(opened, driving.DID)) == 1
    assert comms.told == {}


def test_the_hand_in_verb_wakes_row_seven(opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())

    handed_in(opened, verb=True)

    [did] = events(opened, driving.DID)
    assert (did["row"], did["stage"], did["step"], did["result"]) == (
        7, "B1", "render", driving.MARKED)


def test_a_hand_in_recorded_twice_at_one_tip_queues_once(opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())

    handed_in(opened, verb=True)
    handed_in(opened, verb=True)

    assert len(events(opened, driving.DID)) == 1 and len(render_marks(opened)) == 1


def test_a_project_with_no_render_command_sees_no_change(opened, work, write_config,
                                                        command, monkeypatch):
    write_config(config(command, render=False))
    launcher_in(monkeypatch, Launcher())

    handed_in(opened, verb=True)

    assert not events(opened, driving.DID) and not render_marks(opened)
    with pytest.raises(Refused):
        driving.drive(ROUND, comms=FakeComms())


def test_start_at_hand_in_set_false_starts_nothing(opened, work, write_config, command,
                                                  monkeypatch):
    write_config(config(command, needs="start_at_hand_in = false\n"))
    launcher_in(monkeypatch, Launcher())

    handed_in(opened, verb=True)

    assert not events(opened, driving.DID) and not render_marks(opened)


@pytest.mark.parametrize("state", ["left", "blocked: no room"])
def test_a_hand_in_that_is_not_done_starts_nothing(opened, work, monkeypatch, state):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened, state)

    one = pictures(driving.drive(ROUND, comms=FakeComms()))

    assert one.act == driving.DECLINED and "state: done" in one.why
    assert not render_marks(opened)


def test_a_hand_in_of_an_older_tip_starts_nothing(opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    work.commit("page.html", "<p>a page, again</p>")

    one = pictures(driving.drive(ROUND, comms=FakeComms()))

    assert one.act == driving.DECLINED and "state: done" in one.why
    assert not render_marks(opened)


def test_a_set_that_serves_the_tip_starts_nothing(opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    shoot()
    handed_in(opened)

    one = pictures(driving.drive(ROUND, comms=FakeComms()))

    assert one.act == driving.DECLINED and "serves the tip" in one.why
    assert not render_marks(opened)


def test_a_step_a_person_marked_or_an_open_job_carries_is_left_alone(opened, work,
                                                                    monkeypatch):
    launcher_in(monkeypatch, Launcher([queue_job("pics-1", "waiting", name=ROUND,
                                                 step="render")]))
    handed_in(opened)

    one = pictures(driving.drive(ROUND, comms=FakeComms()))

    assert one.act == driving.DECLINED and "job pics-1" in one.why
    launcher_in(monkeypatch, Launcher())
    step_workers.mark(ROUND, "render", stage="B1", worker="someone", by="planner")
    one = pictures(driving.drive(ROUND, comms=FakeComms()))
    assert one.act == driving.DECLINED and "marked render" in one.why
    assert not events(opened, driving.DID)


def test_a_worktree_made_on_another_machine_marks_nothing_and_next_names_it(
        opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    monkeypatch.setattr(places, "host", lambda: "another-machine")
    host = checking.commission_of(*_state_build(opened)).get("host")

    driven = driving.drive(ROUND, comms=FakeComms())

    assert all(one.act == driving.DECLINED for one in driven.decisions
               if one.step == "render")
    assert not render_marks(opened) and not events(opened, driving.DID)
    [said, *_] = next_then()
    assert said == (f"the worktree of B1 was made on {host}, so the pictures are not "
                    f"started here: run on {host}: moxi rounds render {ROUND} B1")


def test_with_no_launcher_nothing_is_marked_and_the_hand_in_prints_the_command(
        opened, work, monkeypatch, capsys):
    launcher_in(monkeypatch, installed=False)
    comms = FakeComms()
    monkeypatch.setattr(driving.telling, "comms_api", lambda: comms)
    capsys.readouterr()

    handed_in(opened, verb=True)

    out = capsys.readouterr().out
    assert (f"pictures: no launcher is installed to run the queue, so nothing is marked; "
            f"run: moxi rounds render {ROUND} B1") in out
    assert not render_marks(opened) and not events(opened, driving.DID)
    one = pictures(driving.drive(ROUND, comms=comms))
    assert (one.act, one.code) == (driving.DECLINED, driving.NO_LAUNCHER)
    assert comms.told == {}


def test_with_a_launcher_the_hand_in_prints_no_pictures_line(opened, work, monkeypatch,
                                                            capsys):
    launcher_in(monkeypatch, Launcher())
    capsys.readouterr()

    handed_in(opened, verb=True)

    assert "pictures:" not in capsys.readouterr().out


@pytest.mark.parametrize("ended", ["failed", "removed"])
def test_a_failed_job_shows_in_next_and_is_not_started_again_at_that_tip(
        opened, work, monkeypatch, ended):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    driving.record_ended(render_end("pics-1", ended, work.rev()), settings=own.load())

    one = pictures(driving.drive(ROUND, comms=FakeComms()))

    assert one.act == driving.DECLINED and f"job pics-1 ended {ended}" in one.why
    assert len(render_marks(opened)) == 1
    tip = work.rev()
    assert next_then()[0] == (f"the picture job pics-1 at {tip[:7]} ended {ended}, and "
                              "is not started again at this tip by itself: moxi rounds "
                              f"render {ROUND} B1")
    assert not [r for r in step_launch.queue_work() if r["step"] == "render"]


def test_a_refused_mark_shows_in_next_and_is_not_tried_again_at_that_tip(
        opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    real = step_workers.mark

    def refuse(*args, **kwargs):
        raise Refused([Unmet("the step can't be marked now", "try later")])

    monkeypatch.setattr(step_workers, "mark", refuse)
    one = pictures(driving.drive(ROUND, comms=FakeComms()))
    monkeypatch.setattr(step_workers, "mark", real)
    again = pictures(driving.drive(ROUND, comms=FakeComms()))

    assert one.act == driving.REFUSED
    assert again.act == driving.DECLINED and "refused at" in again.why
    assert not render_marks(opened)
    assert next_then()[0].startswith(f"the driver could not queue the pictures at "
                                     f"{work.rev()[:7]}")
    assert "the step can't be marked now" in next_then()[0]


def render_end(job: str, state: str, tip: str | None) -> dict:
    """A render job's end as the launcher hands it over, `tip` the tip its command was
    queued for (None: a launcher that gives none)."""
    row = {"round": ROUND, "stage": "B1", "step": "render", "job": job, "run": 1,
           "state": state}
    return row if tip is None else {**row, "tip": tip}


def render_rows() -> list[dict]:
    return [r for r in step_launch.queue_work() if r["step"] == "render"]


@pytest.mark.parametrize("ended", ["done", "failed", "removed"])
def test_a_job_queued_for_one_tip_whose_end_is_recorded_after_a_newer_mark_spends_its_own(
        opened, work, monkeypatch, ended):
    """The job queued at tip one ends; before its end is recorded the branch moves and
    the driver marks a render at tip two. The end spends tip one alone, and tip two's
    render is still given to the queue, once."""
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    tip_one = work.rev()
    work.commit("page.html", "<p>a page, again</p>")
    handed_in(opened)
    two = pictures(driving.drive(ROUND, comms=FakeComms()))
    tip_two = work.rev()
    assert two.act == driving.QUEUED and two.key == ("B1", "render", tip_two)

    driving.record_ended(render_end("pics-1", ended, tip_one), settings=own.load())

    [end] = events(opened, driving.ENDED)
    assert end["key"] == ["B1", "render", tip_one] and "why" not in end
    state, build = _state_build(opened)
    assert driving.spent_by(state, build, ("B1", "render", tip_one)) is not None
    assert driving.queued_line(state, "B1", "render", tip_two) == {"driver": True}
    [row] = render_rows()
    assert row["tip"] == tip_two and row["command"][-1] == tip_two
    again = pictures(driving.drive(ROUND, comms=FakeComms()))
    assert again.act == driving.DECLINED and "the driver queued it" in again.why
    assert len([d for d in events(opened, driving.DID) if d["key"][2] == tip_two]) == 1


@pytest.mark.parametrize("first", ["one", "two"])
def test_two_jobs_ends_recorded_in_either_order_each_spend_their_own_tip(
        opened, work, monkeypatch, first):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    tip_one = work.rev()
    work.commit("page.html", "<p>a page, again</p>")
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    tip_two = work.rev()
    ends = {"one": render_end("pics-1", "failed", tip_one),
            "two": render_end("pics-2", "done", tip_two)}

    for name in (first, {"one": "two", "two": "one"}[first]):
        driving.record_ended(ends[name], settings=own.load())

    keyed = {end["job"]: end["key"] for end in events(opened, driving.ENDED)}
    assert keyed == {"pics-1": ["B1", "render", tip_one],
                     "pics-2": ["B1", "render", tip_two]}
    assert not render_rows()


def test_a_render_end_whose_tip_is_not_told_spends_no_tip_and_says_so(opened, work,
                                                                    monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    tip_one = work.rev()
    work.commit("page.html", "<p>a page, again</p>")
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    tip_two = work.rev()

    driving.record_ended(render_end("pics-1", "failed", None), settings=own.load())

    [end] = events(opened, driving.ENDED)
    assert end["key"] is None and end["why"] == driving._UNTOLD
    state, build = _state_build(opened)
    assert driving.queued_line(state, "B1", "render", tip_two) == {"driver": True}
    # Tip one stays spent by the driver's own act.
    assert driving.spent_by(state, build, ("B1", "render", tip_one)) == \
        "the driver queued it"


def test_a_persons_render_end_takes_the_tip_read_at_the_end(opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    step_workers.mark(ROUND, "render", stage="B1", queued=True, by="planner")
    told = work.rev()
    work.commit("page.html", "<p>a page, again</p>")

    driving.record_ended(render_end("pics-1", "failed", told), settings=own.load())

    [end] = events(opened, driving.ENDED)
    assert end["key"] == ["B1", "render", work.rev()] and "why" not in end


def test_a_failed_jobs_reason_shows_in_next(opened, work, monkeypatch):
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).isoformat()
    launcher_in(monkeypatch, Launcher([queue_job(
        "pics-1", "failed", name=ROUND, step="render", ended_at=now,
        reason="the command exited 2")]))
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    driving.record_ended(render_end("pics-1", "failed", work.rev()), settings=own.load())

    assert next_then()[0].startswith(f"the picture job pics-1 at {work.rev()[:7]} ended "
                                     "failed (the command exited 2), and is not started")


def test_a_hand_in_left_after_the_done_one_gives_the_queue_no_command(opened, work,
                                                                     monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    assert [r for r in step_launch.queue_work() if r["step"] == "render"]

    handed_in(opened, "left")

    assert not [r for r in step_launch.queue_work() if r["step"] == "render"]


def test_with_the_switch_turned_off_after_the_mark_the_queue_gets_no_command(
        opened, work, write_config, command, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())

    write_config(config(command, needs="start_at_hand_in = false\n"))

    assert not [r for r in step_launch.queue_work() if r["step"] == "render"]
    # Where `next` lists the render group already, the row is read by `_render_row`
    # alone, which reads the switch too.
    state, _build = _state_build(opened)
    [item] = [one for one in step_workers.queued_steps(state) if one.step == "render"]
    assert step_launch._render_row(state, ROUND, item, own.load()) is None


def test_a_persons_queued_render_runs_the_plain_command(opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    step_workers.mark(ROUND, "render", stage="B1", queued=True, by="planner")

    [row] = [r for r in step_launch.queue_work() if r["step"] == "render"]

    assert row["command"] == ["moxi", "rounds", "render", ROUND, "B1"]


def test_the_queued_command_shoots_nothing_once_the_branch_has_moved(opened, work):
    queued_at = work.rev()
    work.commit("page.html", "<p>a page, again</p>")

    with pytest.raises(Refused) as refused:
        shoot(tip=queued_at)

    assert f"bound to {queued_at[:12]}" in str(refused.value.unmet[0].reason)
    assert not [one for one in log.read_round(opened) if one["type"] == "render.ran"]
    assert shoot(tip=work.rev()).tip == work.rev()


def test_a_worktree_on_another_machine_whose_branch_cant_be_read_here_names_it(
        opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    monkeypatch.setattr(places, "host", lambda: "another-machine")
    host = checking.commission_of(*_state_build(opened)).get("host")
    real = checking.seen_of

    def unread(state, name, **options):
        found = real(state, name, **options)
        return {stage: _without_tip(one) for stage, one in found.items()}

    monkeypatch.setattr(checking, "seen_of", unread)

    [said, *_] = next_then()

    assert said == (f"the worktree of B1 was made on {host}, so the pictures are not "
                    f"started here: run on {host}: moxi rounds render {ROUND} B1")


def _without_tip(one):
    """A stage's reading as it is where git can't read the build's branch."""
    import dataclasses

    return dataclasses.replace(one, tip=None, render=None)


def test_a_new_commit_that_owes_pictures_opens_the_key_again(opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)
    driving.drive(ROUND, comms=FakeComms())
    work.commit("page.html", "<p>a page, again</p>")

    stale = [r for r in step_launch.queue_work() if r["step"] == "render"]
    handed_in(opened)
    one = pictures(driving.drive(ROUND, comms=FakeComms()))

    assert stale == []
    assert one.act == driving.QUEUED and one.key[2] == work.rev()
    [row] = [r for r in step_launch.queue_work() if r["step"] == "render"]
    assert row["tip"] == work.rev()


def test_the_notice_sweep_picks_up_a_hand_in_the_wake_missed(opened, work, monkeypatch):
    launcher_in(monkeypatch, Launcher())
    handed_in(opened)

    found = driving.notices_pass(by="timer", settings=own.load(), comms=FakeComms())

    assert (driving.SWEEP_STEP, None) in found
    [did] = events(opened, driving.DID)
    assert (did["row"], did["step"]) == (7, "render")


def test_a_queued_render_takes_no_brief(opened, work):
    marked = step_workers.mark(ROUND, "render", stage="B1", queued=True, by="planner")

    assert marked is not None
    [one] = render_marks(opened)
    assert (one["queued"], one["brief"]) == (True, None)


def _state_build(path: Path):
    from moxi_rounds import builds, state as states

    state = states.fold(log.read_round(path))
    return state, builds.current(state, "B1")
