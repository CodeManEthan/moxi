"""The go records one ruling and asks for the design worker under the round lock."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from moxi_rounds import (acts, build_times, going, ideas, log, opening, queue_read,
                         state, step_workers, steps, timing)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

NAME = "shed/cut-list"
DESCRIPTION = "Write a cut list"
SESSION = "0123456789abcdef"
START = "2026-01-01T12:00:00Z"
GO = "2026-01-02T12:00:00Z"


@pytest.fixture
def run_go(add_project, tmp_path, monkeypatch):
    notes_dir = tmp_path / "notes"
    add_project("shed", notes_root=notes_dir)
    round_dir = notes_dir / "rounds" / "cut-list"
    words = ideas.Words("Yes, go.", "comms:17", typed=False)
    caller = acts.Caller("codex", SESSION, sole=True)
    removed = []
    found = SimpleNamespace(round_dir=round_dir, jobs=(), launches=(), available=True,
                            removed=removed, alive=None)
    monkeypatch.setattr(going, "queue_access", lambda: going.Queue() if found.available
                        else going.Queue("no queue lane takes design work"))
    monkeypatch.setattr(going, "_origin", lambda caller, chat: {})
    monkeypatch.setattr(queue_read, "read", lambda since, *, launches=False:
                        queue_read.Read(queue_read.READ, found.jobs, found.launches))
    load = going.modules.load

    def load_optional(module, **kwargs):
        if module == "launcher":
            return SimpleNamespace(ok=True, api=SimpleNamespace(
                alive=lambda session: found.alive))
        return load(module, **kwargs)

    monkeypatch.setattr(going.modules, "load", load_optional)
    monkeypatch.setattr(acts, "start_settler", lambda **kwargs: None)
    monkeypatch.setattr(acts, "launch_id", lambda: None)
    monkeypatch.setattr(going, "_remove_waiting", lambda name, job: removed.append(job))

    def run(*, said=None, **kwargs):
        args = dict(caller=caller, at=GO)
        args.update(kwargs)
        use = words if said is None else ideas.Words(said, "comms:18", typed=False)
        return going.go(NAME, words_=use, by="designer", **args)

    def events():
        return log.read(log.round_log(round_dir))

    found.run = run
    found.events = events
    return found


def open_idea():
    opening.open_round(NAME, description=DESCRIPTION, by="designer", idea=ideas.PERSON,
                       at=START)


def test_queues_a_brief_and_starts_the_design_clock(run_go):
    open_idea()
    got = run_go.run()
    assert got.lines == (going.queued_line(NAME),)
    found = state.fold(run_go.events())
    brief = (run_go.round_dir / going.BRIEF).read_text(encoding="utf-8")
    assert brief.startswith(f"First command: `moxi rounds claim {NAME} --step design`")
    assert "Yes, go." in brief
    assert step_workers.queued_steps(found)[0].brief == going.BRIEF
    design = steps.one(found, steps.DESIGN)
    assert timing.of(found, [design])[("design", None)].from_at == GO
    assert build_times.spans(found)[0]["from_at"] == GO


def test_the_designers_brief_ends_with_the_fold_and_the_briefs_ahead(run_go):
    open_idea()
    run_go.run()
    brief = (run_go.round_dir / going.BRIEF).read_text(encoding="utf-8")
    assert "## Last step" in brief
    assert f"`moxi rounds fold {NAME}`" in brief
    assert f"`moxi rounds mark {NAME} B<n> --start-queued --brief FILE`" in brief


def test_go_opens_a_new_round_and_records_the_go(run_go):
    run_go.run(description=DESCRIPTION)
    events = run_go.events()
    assert [event["type"] for event in events] == [
        "round.opened", "ruling.recorded", "round.started", "step.worker", "go.tried"]
    assert state.fold(events).status == state.OPEN


def test_go_says_the_build_wont_start_by_itself_when_off_was_written(
        run_go, write_config):
    open_idea()
    write_config("[projects.shed]\nstart_when_ready = false\n")
    got = run_go.run()
    assert ("the build won't start by itself, start_when_ready is off for this "
            "project") in got.lines


def test_go_without_a_lane_says_how_to_claim(run_go):
    open_idea()
    run_go.available = False
    got = run_go.run()
    assert "no queue lane takes design work" in got.lines[0]
    assert got.lines[0].endswith(f"moxi rounds go {NAME} --here")
    assert run_go.events()[-1]["how"] == "none"


def test_here_needs_a_session_before_any_write(run_go):
    open_idea()
    before = run_go.events()
    with pytest.raises(BadArgument, match="needs a session"):
        run_go.run(here=True, caller=acts.NO_SESSION)
    assert run_go.events() == before


@pytest.mark.parametrize("here", [False, True])
@pytest.mark.parametrize("holder", ["session", "running", "waiting", "held", "nobody"])
def test_second_go_uses_the_holder_of_the_step(run_go, here, holder):
    open_idea()
    if holder == "session":
        run_go.run(here=True)
        run_go.alive = True
    elif holder == "nobody":
        run_go.available = False
        run_go.run()
        run_go.available = True
    else:
        run_go.run()
        run_go.jobs = ({"round": NAME, "stage": None, "step": "design", "job_id": "draft-1",
                        "state": holder, "reason": "waiting for review"},)
    before = run_go.events()
    if here and holder in {"running", "held"}:
        with pytest.raises(Refused) as exc:
            run_go.run(here=True, said="Try again.")
        assert "draft-1" in exc.value.unmet[0].reason
        if holder == "held":
            assert exc.value.unmet[0].fix == "moxi launcher queue release draft-1"
            assert "held by hand in the queue" in exc.value.unmet[0].reason
            assert "Reason: waiting for review" in exc.value.unmet[0].reason
        assert run_go.events() == before
        return

    got = run_go.run(here=here, said="Try again.")
    events = run_go.events()
    assert sum(event["type"] == "round.started" for event in events) == 1
    assert sum(event["type"] == "ruling.recorded" for event in events) == 1
    if holder == "nobody" or (here and holder == "waiting"):
        asked = [event for event in events[len(before):] if event["type"] == "go.tried"][0]
        assert asked["said"] == "Try again."
        assert asked["number"] == 1
        assert asked["how"] == ("here" if here else "queue")
        if here:
            assert events[-1]["session"] == SESSION
            assert got.lines[0].startswith("Started:")
        else:
            assert step_workers.queued_steps(state.fold(events))[0].brief != going.BRIEF
    else:
        assert events == before
        expected = {"session": "Started:", "running": "is running",
                    "waiting": "is waiting", "held": "is held"}
        assert expected[holder] in got.lines[0]
        if holder == "held":
            assert got.lines[0] == (
                "Job draft-1 is held by hand in the queue. "
                "Reason: waiting for review. "
                "To lift the hold: moxi launcher queue release draft-1")
    assert run_go.removed == (["draft-1"] if here and holder == "waiting" else [])


def test_here_can_take_an_existing_go_without_repeating_the_words(run_go, monkeypatch,
                                                                capsys):
    open_idea()
    monkeypatch.setattr(acts, "caller", lambda: acts.Caller("codex", SESSION, sole=True))
    assert main(["go", NAME, "--here"]) == 2
    assert "required for the first go" in capsys.readouterr().err
    run_go.available = False
    run_go.run()
    assert main(["go", NAME, "--here"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == f"Started: {DESCRIPTION}. A session is on it."
    assert run_go.events()[-1]["session"] == SESSION


def test_queue_claim_requires_the_running_request_and_its_session(run_go, monkeypatch):
    run_go.run(description=DESCRIPTION)
    monkeypatch.setattr(acts, "launch_id", lambda: "request-1")
    run_go.run(here=True)
    run_go.jobs = ({"round": NAME, "step": "design", "state": "running",
                    "run_ids": ["request-1"]},)
    run_go.alive = True
    run_go.launches = ({"request_id": "request-1", "session_id": "other", "live": True},)
    assert run_go.run().lines[0].startswith("Queue job")
    run_go.launches = ({"request_id": "request-1", "session_id": SESSION, "live": True},)
    assert run_go.run().lines[0].startswith("Started:")
    run_go.launches = ()
    assert run_go.run().lines[0].startswith("Queue job")


def test_quiet_claim_stops_counting_and_an_edited_design_revives_it(run_go):
    import os
    from datetime import datetime

    from moxi_rounds import standing

    run_go.run(description=DESCRIPTION, here=True)
    path = log.round_log(run_go.round_dir)
    log.append(path, "go.told", {"what": "late", "to": [], "message": "Waiting."},
               by="rounds", at="2026-01-02T12:25:00Z")

    def read(now):
        return standing.of(state.fold(run_go.events()), NAME, run_go.round_dir, now=now)

    assert read("2026-01-02T12:29:00Z") == ["started, last sign 29 minutes ago"]
    assert read("2026-01-02T12:30:00Z")[0].startswith("go given, nobody on it (last sign")
    design = run_go.round_dir / "design.md"
    design.write_text("The cut list.", encoding="utf-8")
    at_s = datetime.fromisoformat("2026-01-02T12:29:00Z").timestamp()
    os.utime(design, (at_s, at_s))
    assert read("2026-01-02T12:30:00Z") == ["started, last sign 1 minute ago"]
    run_go.alive = False
    assert read("2026-01-02T12:30:00Z") == [
        "go given, nobody on it (the design session ended)"]


def test_show_and_list_read_the_same_go_standing(run_go, monkeypatch, capsys):
    run_go.run(description=DESCRIPTION, here=True)
    real = log.stamp
    monkeypatch.setattr(log, "stamp", lambda when_s=None: "2026-01-02T12:20:00Z"
                        if when_s is None else real(when_s))
    for command in (["show", NAME], ["list", "shed"]):
        assert main(command) == 0
        assert "started, last sign 20 minutes ago" in capsys.readouterr().out
