"""The self-start: with `start_when_ready` on, a stage whose waits have finished is
commissioned by rounds, queued when its lead gave a brief ahead, and its lead told
once; and a stage's `needs`, the builds of other rounds it waits for."""

from __future__ import annotations

import shutil
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import design_kit
import pytest

from moxi_rounds import (board, commissioning, finishing, freezing, log, marking, needs,
                         notice_timer, opening, parked, ruling, showing, starting,
                         step_workers, steps)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

ROUND = "proj-a/a-round"
OTHER = "proj-a/b-round"
PTR = "comms:1234567"
LEAD = "lead-1"
#: Who parks a build the self-start commissioned to the lead: a builder parks no build of
#: its own by name.
OPERATOR = "operator"
ON = "[defaults]\nstart_when_ready = true\n"
#: The end of the line told for a build of the shipped start kind.
#: With no builder given ahead the lead is the builder, so the mark names who runs it.
GOES_IN = ("; it goes in at normal, kind work: the configured start kind; change it (as "
           f"NAME: the operator or a lead other than {LEAD}, its builder) with "
           f"moxi rounds mark {ROUND} B2 --kind KIND --reason TEXT --as NAME")


class FakeComms:
    """comms' teller as the self-start uses it: one send per key, recorded.
    `identity_state` takes the real function's arguments and raises what it
    raises (`ValueError`, and `DaemonError` here) when `raises` is set."""

    class DaemonError(Exception):
        pass

    def __init__(self, held=(LEAD,), raises=None):
        self.told: dict[tuple, SimpleNamespace] = {}
        self.calls: list[tuple] = []
        self.held = set(held)
        self.raises = raises

    def identity_state(self, name, scope=None, **more):
        if self.raises is not None:
            raised, self.raises = self.raises, None
            raise raised
        return SimpleNamespace(state="held" if name in self.held else "unbound")

    def owner(self, session, **more):
        return SimpleNamespace(identity=getattr(self, "owner_identity", None))

    def queue_owner(self, **more):
        return getattr(self, "queue_owner_name", "")

    def tell(self, module, name, key, to, text, **more):
        key = tuple(key)
        self.calls.append(key)
        if key not in self.told:
            self.told[key] = SimpleNamespace(module=module, name=name, to=list(to),
                                             text=text, more=more)
        return self.told[key]


@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def comms():
    return FakeComms()


def round_dir(tmp_path, name=ROUND) -> Path:
    return tmp_path / "notes" / "rounds" / name.split("/")[1]


def stage_rows(*, b2_after=("B1",), b2_needs=(), question=False, repo="proj-a",
               b1_branch="work", b2_branch="other") -> str:
    rows = ['[[stage]]', 'id = "B1"', f'repo = "{repo}"',
            f'branch = "{b1_branch}"', 'done_when = "tests"', "after = []",
            "",
            '[[stage]]', 'id = "B2"', f'repo = "{repo}"', f'branch = "{b2_branch}"',
            'done_when = "tests"',
            "after = [" + ", ".join(f'"{one}"' for one in b2_after) + "]",
            'why = "it lands on its own"']
    if b2_needs:
        rows.append("needs = [" + ", ".join(f'"{one}"' for one in b2_needs) + "]")
    if question:
        rows += ["", "[[question]]", 'id = "Q1"', 'text = "Which way?"',
                 'blocks = ["B2"]']
    return "\n".join(rows)


@pytest.fixture
def planned(repo, tmp_path, capsys, write_config):
    """`planned(**rows)`: the round opened in the full flow with `LEAD` as its lead,
    its design of two stages frozen and its verification skipped; returns its
    own_dir."""

    def plan(*, on=True, name=ROUND, **rows):
        write_config(ON if on else "")
        opening.open_round(name, description="a placeholder round", by="planner",
                           flow="full", lead=LEAD)
        own_dir = round_dir(tmp_path, name)
        (own_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
            "# A design\n\n```toml rounds\n" + stage_rows(**rows) + "\n```\n")),
            encoding="utf-8")
        freezing.freeze(name, by="scout")
        ruling.rule(name, item="skip:verify-design", record=PTR, by="planner")
        capsys.readouterr()
        return own_dir

    return plan


def folded(own_dir: Path) -> states.State:
    return states.fold(log.read(log.round_log(own_dir)))


def finished(own_dir: Path, stage: str = "B1") -> None:
    log.append(log.round_log(own_dir), "finish.done", {"stage": stage, "tip": "0" * 40},
               by="coder")


def events(own_dir: Path, kind: str) -> list[dict]:
    return [one for one in log.read(log.round_log(own_dir)) if one["type"] == kind]


def body_file(tmp_path, stage="B2", name="body.md") -> Path:
    path = tmp_path / name
    path.write_text(f'# The brief\n\nDo the work.\n\n```toml rounds\nstage = "{stage}"\n'
                    "```\n", encoding="utf-8")
    return path


def start(comms, name=ROUND, stage="B1"):
    return starting.after_finish(name, stage, by="finisher", comms=comms)


# -- the start ----------------------------------------------------------------------------

def test_a_stage_whose_after_finished_is_commissioned_once_and_its_lead_told(
        planned, comms):
    own_dir = planned()
    finished(own_dir)

    [done] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    assert (made["stage"], made["builder"], made["actor"]) == ("B2", LEAD, "finisher")
    assert done.outcome == starting.READY and done.build == made["build"]
    block = Path(places_expand(made["scratch"])) / starting.BLOCK_FILE
    assert done.block == block and block.read_text(encoding="utf-8").startswith(
        f"round {ROUND}   stage B2")
    [key] = comms.told
    assert key == (starting.STARTED, ROUND, "B2", made["build"])
    told = comms.told[key]
    assert told.to == [LEAD]
    assert told.text == (f"{ROUND} B2 is commissioned and ready to start: its commission "
                         f"block is in {block}; start its builder, or queue it with mark "
                         "--step build --queued --brief" + GOES_IN)
    assert not events(own_dir, step_workers.EVENT)
    assert start(comms) == []
    assert len(events(own_dir, "build.commissioned")) == 1
    assert len(comms.calls) == 1


def places_expand(recorded: str) -> str:
    from moxi_rounds import places

    return places.expand_home(recorded)


def test_the_builder_named_ahead_is_the_one_commissioned(planned, comms, capsys):
    own_dir = planned()
    assert main(["mark", ROUND, "B2", "--start-builder", "coder-9", "--as", LEAD]) == 0
    assert "self-start: builder coder-9, not queued" in capsys.readouterr().out
    finished(own_dir)

    start(comms)

    assert events(own_dir, "build.commissioned")[0]["builder"] == "coder-9"


def test_a_body_given_ahead_is_queued_after_the_commission_with_the_block_first(
        planned, comms, tmp_path):
    own_dir = planned()
    body = body_file(tmp_path)
    starting.set_start(ROUND, "B2", queued=True, brief=body, harness="claude", by=LEAD)
    finished(own_dir)

    [done] = start(comms)

    assert done.outcome == starting.QUEUED
    written = done.brief.read_text(encoding="utf-8")
    block = done.block.read_text(encoding="utf-8")
    assert written == block + "\n" + body.read_text(encoding="utf-8")
    assert written.startswith(f"round {ROUND}   stage B2")
    kinds = [one["type"] for one in log.read(log.round_log(own_dir))]
    assert kinds.index("build.commissioned") < kinds.index(step_workers.EVENT)
    [marked] = events(own_dir, step_workers.EVENT)
    assert (marked["step"], marked["stage"], marked["queued"], marked["harness"]) == (
        "build", "B2", True, "claude")
    assert Path(places_expand(marked["brief"])) == done.brief
    [key] = comms.told
    assert comms.told[key].text == (f"{ROUND} B2 is commissioned and queued: brief "
                                    f"{done.brief}{GOES_IN}")


def test_mark_queued_is_never_called_before_the_commission(planned, comms, tmp_path,
                                                            monkeypatch):
    own_dir = planned()
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)
    finished(own_dir)
    seen = []
    real = step_workers.mark

    def mark(*args, **kwargs):
        seen.append([one["type"] for one in log.read(log.round_log(own_dir))])
        return real(*args, **kwargs)

    monkeypatch.setattr(step_workers, "mark", mark)
    start(comms)

    assert len(seen) == 1 and "build.commissioned" in seen[0]


def test_a_body_gone_tells_the_lead_once_and_leaves_the_stage_commissioned(
        planned, comms, tmp_path):
    own_dir = planned()
    body = body_file(tmp_path)
    starting.set_start(ROUND, "B2", queued=True, brief=body, by=LEAD)
    body.unlink()
    finished(own_dir)

    [done] = start(comms)
    assert start(comms) == []

    assert (done.outcome, done.step, done.code) == (starting.NOT_STARTED, starting.BRIEF,
                                                    "body-gone")
    assert len(events(own_dir, "build.commissioned")) == 1
    assert not events(own_dir, step_workers.EVENT)
    [key] = comms.told
    assert key == (starting.REFUSED, ROUND, "B2", starting.BRIEF, "body-gone")
    assert "stays commissioned" in comms.told[key].text
    assert starting.given(folded(own_dir), "B2").brief is not None


def test_a_joined_brief_that_sizing_refuses_is_told_once(planned, comms, tmp_path):
    own_dir = planned()
    body = body_file(tmp_path)
    starting.set_start(ROUND, "B2", queued=True, brief=body, by=LEAD)
    body_file(tmp_path, stage="B1")
    finished(own_dir)

    [done] = start(comms)

    assert (done.outcome, done.step) == (starting.NOT_STARTED, starting.MARK)
    assert len(events(own_dir, "build.commissioned")) == 1
    assert not events(own_dir, step_workers.EVENT)
    assert [key[:4] for key in comms.told] == [(starting.REFUSED, ROUND, "B2",
                                                starting.MARK)]


def test_a_branch_taken_tells_the_lead_once_per_step_and_code(planned, comms, repo):
    own_dir = planned()
    repo.git("branch", "other")
    finished(own_dir)

    [one] = start(comms)
    [two] = starting.start_ready(by="timer", comms=comms)

    assert one.outcome == two.outcome == starting.NOT_STARTED
    assert one.code == two.code and one.step == starting.COMMISSION
    assert not events(own_dir, "build.commissioned")
    assert list(comms.told) == [(starting.REFUSED, ROUND, "B2", starting.COMMISSION,
                                 one.code)]
    assert "the branch other is in proj-a already" in comms.told[
        next(iter(comms.told))].text


@pytest.mark.parametrize("held", ["after", "question", "need"])
def test_a_stage_that_waits_is_not_touched_and_nothing_is_told(planned, comms, held):
    rows = {"after": {}, "question": {"question": True},
            "need": {"b2_needs": (f"{OTHER}:B1",)}}[held]
    own_dir = planned(**rows)
    if held != "after":
        finished(own_dir)
    if held == "need":
        opening.open_round(OTHER, description="another round", by="planner", flow="fix")

    done = starting.start_ready(by="timer", comms=comms)

    assert [one for one in done if one.stage == "B2"] == []
    assert "B2" not in [one["stage"] for one in events(own_dir, "build.commissioned")]
    assert [key for key in comms.told if "B2" in key] == []


def test_a_parked_stage_is_not_started_or_told(planned, comms):
    own_dir = planned()
    starting.set_start(ROUND, "B2", builder="coder-9", by=LEAD)
    finished(own_dir)
    marking.set_hold(ROUND, "B2", held=True, record=PTR, by=LEAD)
    before = log.round_log(own_dir).read_bytes()
    said = []

    [done] = starting.start_ready(by="timer", comms=comms, say=said.append)

    assert done.outcome == starting.PASSED_OVER
    assert done.line == f"{ROUND} B2 is parked: own mark, record {PTR}"
    assert said == [done.line]
    assert log.round_log(own_dir).read_bytes() == before
    assert not events(own_dir, "build.commissioned")
    assert comms.told == {}


def test_a_stage_under_its_projects_hold_is_not_started(planned, comms):
    own_dir = planned()
    starting.set_start(ROUND, "B2", builder="coder-9", by=LEAD)
    finished(own_dir)
    marking.set_hold("proj-a", None, held=True, record=PTR, by=LEAD)

    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.line == f"{ROUND} B2 is parked: project's mark, record {PTR}"
    assert not events(own_dir, "build.commissioned")
    assert comms.told == {}


def test_a_hold_marked_after_the_pass_read_is_refused_by_commission(
        planned, comms, monkeypatch):
    own_dir = planned()
    finished(own_dir)
    real = commissioning.commission

    def raced(name, stage, **kwargs):
        marking.set_hold(ROUND, "B2", held=True, record=PTR, by=LEAD)
        return real(name, stage, **kwargs)

    monkeypatch.setattr(commissioning, "commission", raced)

    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.outcome == starting.PASSED_OVER
    assert done.line == f"{ROUND} B2 is parked: own mark, record {PTR}"
    assert not events(own_dir, "build.commissioned")
    assert comms.told == {}


@pytest.mark.parametrize("broken", ["malformed", "unopenable"])
def test_an_unreadable_project_log_stops_only_that_projects_starts(
        planned, comms, repo, tmp_path, capsys, monkeypatch, broken):
    own_dir = planned()
    finished(own_dir)
    from moxi import cli

    other_root = tmp_path / "repo-b"
    shutil.copytree(repo.root, other_root, symlinks=True)
    assert cli.main(["projects", "add", "proj-b", "--root", str(other_root)]) == 0
    assert cli.main(["projects", "set", "proj-b", "--notes-root",
                     str(tmp_path / "notes-b")]) == 0
    other = "proj-b/b-round"
    opening.open_round(other, description="another placeholder round", by="planner",
                       flow="full", lead=LEAD)
    other_dir = tmp_path / "notes-b" / "rounds" / "b-round"
    (other_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
        "# A design\n\n```toml rounds\n"
        + stage_rows(repo="proj-b", b1_branch="work-b", b2_branch="other-b")
        + "\n```\n")), encoding="utf-8")
    freezing.freeze(other, by="scout")
    ruling.rule(other, item="skip:verify-design", record=PTR, by="planner")
    finished(other_dir)
    capsys.readouterr()
    project_log = log.project_log(tmp_path / "notes" / "rounds")
    if broken == "malformed":
        project_log.write_text("not an event\n", encoding="utf-8")
    else:
        real_open = Path.open

        def unreadable(path, *args, **kwargs):
            if path == project_log:
                raise PermissionError(13, "Permission denied", str(path))
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr(Path, "open", unreadable)

    done = starting.start_ready(by="timer", comms=comms)

    [unread] = [one for one in done if one.name == ROUND]
    assert unread.stage == "B2" and "the project's log could not be read" in unread.line
    assert not events(own_dir, "build.commissioned")
    [made] = events(other_dir, "build.commissioned")
    assert made["stage"] == "B2" and made["repo"] == "proj-b"
    assert not [key for key in comms.told if key[1] == ROUND]


def test_a_stage_released_by_name_under_its_projects_hold_is_started(planned, comms):
    own_dir = planned()
    starting.set_start(ROUND, "B2", builder="coder-9", by=LEAD)
    finished(own_dir)
    marking.set_hold("proj-a", None, held=True, record=PTR, by=LEAD)
    marking.set_hold(ROUND, "B2", held=False, record=PTR, by=LEAD)

    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.outcome == starting.READY
    assert events(own_dir, "build.commissioned")[0]["builder"] == "coder-9"


def test_a_held_stage_is_started_by_the_pass_after_its_release(planned, comms):
    own_dir = planned()
    starting.set_start(ROUND, "B2", builder="coder-9", by=LEAD)
    finished(own_dir)
    marking.set_hold(ROUND, "B2", held=True, record=PTR, by=LEAD)
    [held] = starting.start_ready(by="timer", comms=comms)
    marking.set_hold(ROUND, "B2", held=False, record=PTR, by=LEAD)

    [started] = starting.start_ready(by="timer", comms=comms)

    assert held.outcome == starting.PASSED_OVER and started.outcome == starting.READY
    assert events(own_dir, "build.commissioned")[0]["builder"] == "coder-9"


def test_a_hand_commission_still_releases_a_held_stage_with_a_self_start_set(
        planned, comms):
    own_dir = planned()
    starting.set_start(ROUND, "B2", builder="coder-9", by=LEAD)
    finished(own_dir)
    marking.set_hold(ROUND, "B2", held=True, record=PTR, by=LEAD)

    made = commissioning.commission(ROUND, "B2", builder="by-hand", by=LEAD)

    assert made.event["builder"] == "by-hand" and "self_start" not in made.event
    assert parked.of(folded(own_dir), states.State(), "B2") is None
    assert starting.start_ready(by="timer", comms=comms) == []


def test_a_stage_commissioned_by_hand_meanwhile_tells_nothing(planned, comms,
                                                               monkeypatch):
    own_dir = planned()
    finished(own_dir)
    real = commissioning.commission

    def raced(name, stage, **kwargs):
        real(name, stage, builder="by-hand", by="planner")
        return real(name, stage, **kwargs)

    monkeypatch.setattr(commissioning, "commission", raced)
    [done] = start(comms)

    assert done.outcome == starting.TAKEN
    assert [one["builder"] for one in events(own_dir, "build.commissioned")] == ["by-hand"]
    assert comms.told == {}


class Killed(BaseException):
    """The process ended there."""


def kill_once(monkeypatch, module, attr):
    """The first call of `module.attr` ends the process; later ones run."""
    real = getattr(module, attr)
    calls = []

    def once(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise Killed
        return real(*args, **kwargs)

    monkeypatch.setattr(module, attr, once)


def test_a_start_cut_off_after_its_commission_is_told_by_the_next_pass(
        planned, comms, monkeypatch):
    own_dir = planned()
    finished(own_dir)
    kill_once(monkeypatch, starting, "_write")
    with pytest.raises(Killed):
        start(comms)
    [made] = events(own_dir, "build.commissioned")
    assert made["self_start"] is True and comms.told == {}

    [done] = starting.start_ready(by="timer", comms=comms)

    block = Path(places_expand(made["scratch"])) / starting.BLOCK_FILE
    assert (done.outcome, done.build, done.block) == (starting.READY, made["build"], block)
    assert block.read_text(encoding="utf-8").startswith(f"round {ROUND}   stage B2")
    assert list(comms.told) == [(starting.STARTED, ROUND, "B2", made["build"])]
    assert starting.start_ready(by="timer", comms=comms) == []
    assert len(comms.calls) == 1


def test_a_start_cut_off_before_its_brief_stays_cut_off_while_parked(
        planned, comms, monkeypatch):
    own_dir = planned()
    finished(own_dir)
    kill_once(monkeypatch, starting, "_write")
    with pytest.raises(Killed):
        start(comms)
    [made] = events(own_dir, "build.commissioned")
    marking.set_hold(ROUND, "B2", held=True, record=PTR, by=OPERATOR)
    before = log.round_log(own_dir).read_bytes()

    [held] = starting.start_ready(by="timer", comms=comms)

    assert held.outcome == starting.PASSED_OVER
    assert log.round_log(own_dir).read_bytes() == before
    assert not (Path(places_expand(made["scratch"])) / starting.BLOCK_FILE).exists()
    assert comms.told == {}


def cut_off(planned, comms, monkeypatch) -> tuple[Path, Path]:
    """B2 commissioned by a self-start that ended there: the round's folder and the
    build's scratch folder."""
    own_dir = planned()
    finished(own_dir)
    kill_once(monkeypatch, starting, "_write")
    with pytest.raises(Killed):
        start(comms)
    [made] = events(own_dir, "build.commissioned")
    return own_dir, Path(places_expand(made["scratch"]))


@pytest.mark.parametrize("target, stage", [(ROUND, "B2"), ("proj-a", None)])
def test_a_hold_marked_after_the_pass_read_stops_a_start_taken_up_again(
        planned, comms, monkeypatch, target, stage):
    own_dir, scratch = cut_off(planned, comms, monkeypatch)
    real = starting._cut_off

    def raced(state, stage_id):
        found = real(state, stage_id)
        marking.set_hold(target, stage, held=True, record=PTR, by=OPERATOR)
        return found

    monkeypatch.setattr(starting, "_cut_off", raced)

    [held] = starting.start_ready(by="timer", comms=comms)

    assert held.outcome == starting.PASSED_OVER
    assert not (scratch / starting.BLOCK_FILE).exists()
    assert not (scratch / starting.DONE_FILE).exists()
    assert not events(own_dir, step_workers.EVENT)
    assert comms.told == {}


def test_a_start_cut_off_waits_while_its_projects_log_cannot_be_read(
        planned, comms, monkeypatch, tmp_path):
    _own_dir, scratch = cut_off(planned, comms, monkeypatch)
    project_log = log.project_log(tmp_path / "notes" / "rounds")
    project_log.write_text("not an event\n", encoding="utf-8")

    [waits] = starting.start_ready(by="timer", comms=comms)

    assert "the project's log could not be read" in waits.line
    assert not (scratch / starting.DONE_FILE).exists() and comms.told == {}

    project_log.unlink()
    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.outcome == starting.READY


def test_a_project_log_damaged_after_the_pass_read_is_refused_by_commission(
        planned, comms, monkeypatch, tmp_path):
    own_dir = planned()
    finished(own_dir)
    real = commissioning.commission

    def raced(name, stage, **kwargs):
        log.project_log(tmp_path / "notes" / "rounds").write_text(
            "not an event\n", encoding="utf-8")
        return real(name, stage, **kwargs)

    monkeypatch.setattr(commissioning, "commission", raced)

    [done] = starting.start_ready(by="timer", comms=comms)

    assert "the project's log could not be read" in done.line
    assert not events(own_dir, "build.commissioned")
    assert comms.told == {}


def test_a_project_log_damaged_inside_the_queued_mark_waits_for_the_next_pass(
        planned, comms, tmp_path, monkeypatch):
    own_dir = planned()
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)
    finished(own_dir)
    project_log = log.project_log(tmp_path / "notes" / "rounds")
    real_mark = step_workers.mark

    def raced(*args, **kwargs):
        project_log.write_text("not an event\n", encoding="utf-8")
        return real_mark(*args, **kwargs)

    monkeypatch.setattr(step_workers, "mark", raced)

    [waits] = start(comms)

    [made] = events(own_dir, "build.commissioned")
    scratch = Path(places_expand(made["scratch"]))
    assert "the project's log could not be read" in waits.line
    assert not events(own_dir, step_workers.EVENT)
    assert not (scratch / starting.DONE_FILE).exists()
    assert comms.told == {}

    monkeypatch.setattr(step_workers, "mark", real_mark)
    project_log.unlink()
    [queued] = starting.start_ready(by="timer", comms=comms)

    assert queued.outcome == starting.QUEUED
    assert events(own_dir, step_workers.EVENT)[0]["queued"] is True
    assert (scratch / starting.DONE_FILE).is_file()


@pytest.mark.parametrize("resume", [False, True], ids=["fresh", "resume"])
@pytest.mark.parametrize("target, stage", [(ROUND, "B2"), ("proj-a", None)],
                         ids=["stage-hold", "project-hold"])
def test_a_hold_marked_inside_the_queued_mark_waits_for_a_release(
        planned, comms, tmp_path, monkeypatch, resume, target, stage):
    own_dir = planned()
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)
    finished(own_dir)
    if resume:
        kill_once(monkeypatch, step_workers, "mark")
        with pytest.raises(Killed):
            start(comms)
    real_mark = step_workers.mark

    def raced(*args, **kwargs):
        marking.set_hold(target, stage, held=True, record=PTR, by=OPERATOR)
        return real_mark(*args, **kwargs)

    monkeypatch.setattr(step_workers, "mark", raced)

    [held] = starting.start_ready(by="timer", comms=comms) if resume else start(comms)

    [made] = events(own_dir, "build.commissioned")
    scratch = Path(places_expand(made["scratch"]))
    register = (states.fold(log.read(log.project_log(tmp_path / "notes" / "rounds")))
                if stage is None else states.State())
    assert held.outcome == starting.PASSED_OVER
    assert parked.of(folded(own_dir), register, "B2") is not None
    assert not events(own_dir, step_workers.EVENT)
    assert not (scratch / starting.DONE_FILE).exists()
    assert comms.told == {}

    monkeypatch.setattr(step_workers, "mark", real_mark)
    marking.set_hold(target, stage, held=False, record=PTR, by=OPERATOR)
    [queued] = starting.start_ready(by="timer", comms=comms)

    assert queued.outcome == starting.QUEUED
    assert events(own_dir, step_workers.EVENT)[0]["queued"] is True
    assert (scratch / starting.DONE_FILE).is_file()


def test_a_queued_start_cut_off_at_its_tell_is_told_and_not_queued_twice(
        planned, comms, tmp_path, monkeypatch):
    own_dir = planned()
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)
    finished(own_dir)
    kill_once(monkeypatch, starting, "_tell")
    with pytest.raises(Killed):
        start(comms)
    assert len(events(own_dir, step_workers.EVENT)) == 1

    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.outcome == starting.QUEUED
    assert len(events(own_dir, step_workers.EVENT)) == 1
    [key] = comms.told
    assert comms.told[key].text == (f"{ROUND} B2 is commissioned and queued: brief "
                                    f"{done.brief}{GOES_IN}")
    assert starting.start_ready(by="timer", comms=comms) == []


def test_a_queued_start_cut_off_before_its_mark_is_queued_by_the_next_pass(
        planned, comms, tmp_path, monkeypatch):
    own_dir = planned()
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)
    finished(own_dir)
    kill_once(monkeypatch, step_workers, "mark")
    with pytest.raises(Killed):
        start(comms)
    assert not events(own_dir, step_workers.EVENT)

    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.outcome == starting.QUEUED
    [marked] = events(own_dir, step_workers.EVENT)
    assert marked["queued"] is True and Path(places_expand(marked["brief"])) == done.brief


def test_a_start_cut_off_whose_build_was_given_a_worker_by_hand_tells_nothing(
        planned, comms, monkeypatch):
    own_dir = planned()
    finished(own_dir)
    kill_once(monkeypatch, starting, "_write")
    with pytest.raises(Killed):
        start(comms)
    step_workers.mark(ROUND, "build", stage="B2", worker="by-hand", by=LEAD)

    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.outcome == starting.TAKEN and comms.told == {}
    assert starting.start_ready(by="timer", comms=comms) == []


def test_a_build_commissioned_by_hand_is_never_taken_up(planned, comms):
    own_dir = planned()
    finished(own_dir)
    commissioning.commission(ROUND, "B2", builder="by-hand", by="planner")

    assert starting.start_ready(by="timer", comms=comms) == []
    assert "self_start" not in events(own_dir, "build.commissioned")[0]
    assert comms.told == {}


def test_the_timer_pass_starts_a_stage_a_ruling_freed(planned, comms):
    own_dir = planned(question=True)
    finished(own_dir)
    assert starting.start_ready(by="timer", comms=comms) == []

    ruling.rule(ROUND, item="Q1", record=PTR, by="planner", text="This way.",
                said="the operator's words")
    [done] = starting.start_ready(by="timer", comms=comms)

    assert done.outcome == starting.READY
    assert events(own_dir, "build.commissioned")[0]["actor"] == "timer"


def test_the_notice_timer_runs_the_self_start_in_its_pass(monkeypatch):
    seen = []
    monkeypatch.setattr(starting, "start_ready", lambda **kwargs: seen.append(kwargs))
    monkeypatch.setattr(notice_timer, "_lander_retries", lambda **_kwargs: None)
    monkeypatch.setattr(notice_timer, "_retry_stalls", lambda *_args, **_kwargs: [])
    settings = {"defaults.stall_notice_minutes": 60, "notices.tell_stalls": True,
                "projects": {}, "models": {}}

    notice_timer.scan(settings=settings, comms=None)

    assert len(seen) == 1 and seen[0]["by"] == "rounds" and seen[0]["comms"] is None


def test_a_finish_that_records_its_done_runs_the_self_start(monkeypatch):
    seen = []
    monkeypatch.setattr(starting, "after_finish",
                        lambda name, stage, **kwargs: seen.append((name, stage)) or ["x"])
    done = SimpleNamespace(events=[{"type": "finish.done"}])

    assert finishing._start_next(ROUND, "B1", done, by="f", settings=None,
                                 env=None) == ("x",)
    assert finishing._start_next(ROUND, "B1", SimpleNamespace(events=[]), by="f",
                                 settings=None, env=None) == ()
    assert seen == [(ROUND, "B1")]


def test_a_self_start_that_fails_leaves_the_finish_standing(monkeypatch):
    def broken(*_args, **_kwargs):
        raise OSError("disk gone")

    monkeypatch.setattr(starting, "after_finish", broken)
    done = SimpleNamespace(events=[{"type": "finish.done"}])

    assert finishing._start_next(ROUND, "B1", done, by="f", settings=None, env=None) == ()


def test_with_the_switch_off_nothing_is_commissioned(planned, comms):
    own_dir = planned(on=False)
    finished(own_dir)

    assert start(comms) == []
    assert starting.start_ready(by="timer", comms=comms) == []
    assert not events(own_dir, "build.commissioned")


def test_a_project_table_turns_the_switch_on_for_its_rounds(planned, comms,
                                                             write_config):
    own_dir = planned(on=False)
    write_config("[projects.proj-a]\nstart_when_ready = true\n")
    finished(own_dir)

    [done] = start(comms)

    assert done.outcome == starting.READY


def test_a_lead_with_no_session_is_not_named_and_nothing_is_commissioned(planned):
    own_dir = planned()
    finished(own_dir)

    [done] = start(FakeComms(held=()))

    assert done.outcome == starting.NOBODY
    assert done.line == f"{ROUND} B2 is ready, nobody on it"
    assert not events(own_dir, "build.commissioned")


def test_in_a_go_round_the_self_start_writes_and_queues_the_builders_brief(
        planned, comms):
    own_dir = planned(on=False)
    finished(own_dir)
    state = folded(own_dir)
    state.started = {"said": "Yes, go.", "record": PTR}
    ctx = starting._Context(name=ROUND, stage="B2", lead=LEAD, by="driver",
                            settings=starting.own.load(), api=comms, env=None,
                            say=None, state=state)

    done = starting._start(ctx, None)

    assert done.outcome == starting.QUEUED and done.brief is not None
    text = done.brief.read_text(encoding="utf-8")
    assert 'stage = "B2"' in text and "## Done when" in text and "tests" in text
    assert (own_dir / "brief-build-B2.md").is_file()
    queued = step_workers.queued_steps(folded(own_dir))
    assert [one.step for one in queued] == [steps.BUILD]
    assert queued[0].worker is None
    # No seat's name is used in a round with a go: the commission records the
    # queue as its builder, as a queued step's holder is named elsewhere.
    assert events(own_dir, "build.commissioned")[-1]["builder"] == (
        starting.QUEUED_BUILDER)


def test_the_queue_as_builder_reads_queued_in_show_and_on_the_board(planned, comms):
    own_dir = planned(on=False)
    finished(own_dir)
    state = folded(own_dir)
    state.started = {"said": "Yes, go.", "record": PTR}
    ctx = starting._Context(name=ROUND, stage="B2", lead=LEAD, by="driver",
                            settings=starting.own.load(), api=comms, env=None,
                            say=None, state=state)
    starting._start(ctx, None)

    shown = showing.as_text(showing.show(ROUND, refresh=False))
    [line] = [one for one in shown.splitlines() if one.strip().startswith("B2:")]
    assert "queued" in line and "builder the queue" not in line
    assert "the queue" not in shown
    found = showing.show(ROUND, refresh=False)
    made = board.part(found, {}, models=starting.own.load()["models"])
    record = board.record(made, "commission", "B2", board.Items())
    facts = {one["key"]: one["value"] for one in record["facts"]}
    assert facts.get("builder") != starting.QUEUED_BUILDER
    assert "the queue" not in str(record)


def _go_ctx(own_dir, comms, *, stage="B2"):
    state = folded(own_dir)
    state.started = {"said": "Yes, go.", "record": PTR}
    return starting._Context(name=ROUND, stage=stage, lead=LEAD, by="driver",
                             settings=starting.own.load(), api=comms, env=None,
                             say=None, state=state)


@pytest.mark.parametrize("raises", [ValueError("not a name"),
                                    FakeComms.DaemonError("the daemon refused")])
def test_a_read_that_raises_names_nobody_and_commissions_nothing(planned, raises):
    own_dir = planned()
    finished(own_dir)

    [done] = start(FakeComms(held=(), raises=raises))

    assert done.outcome == starting.NOBODY
    assert not events(own_dir, "build.commissioned")


def test_a_builder_given_ahead_in_a_go_round_with_a_session_is_not_queued(
        planned, tmp_path):
    own_dir = planned(on=False)
    finished(own_dir)
    starting.set_start(ROUND, "B2", builder="coder-9", by=LEAD)
    comms = FakeComms(held=(LEAD, "coder-9"))

    done = starting._start(_go_ctx(own_dir, comms), starting.given(folded(own_dir), "B2"))

    assert done.outcome == starting.READY
    assert events(own_dir, "build.commissioned")[-1]["builder"] == "coder-9"
    assert step_workers.queued_steps(folded(own_dir)) == []
    assert not (own_dir / "brief-build-B2.md").exists()


def test_a_builder_given_ahead_in_a_go_round_without_a_session_gets_the_brief(
        planned, comms):
    own_dir = planned(on=False)
    finished(own_dir)
    starting.set_start(ROUND, "B2", builder="coder-9", by=LEAD)

    done = starting._start(_go_ctx(own_dir, comms), starting.given(folded(own_dir), "B2"))

    assert done.outcome == starting.QUEUED and done.brief is not None
    assert events(own_dir, "build.commissioned")[-1]["builder"] == (
        starting.QUEUED_BUILDER)
    assert [one.step for one in step_workers.queued_steps(folded(own_dir))] == [
        steps.BUILD]


def test_the_written_brief_carries_the_stages_files_and_its_design_prose(
        planned, comms):
    own_dir = planned(on=False)
    finished(own_dir)
    design = own_dir / "design.md"
    text = design.read_text(encoding="utf-8")
    design.write_text(text.replace('id = "B2"', 'id = "B2"\nfiles = 3\n'
                                   'packages = ["rounds"]', 1)
                      + "\n## B2\n\nB2 prose for its builder.\n", encoding="utf-8")

    given = starting._written_brief(_go_ctx(own_dir, comms))

    assert given is not None and given.brief == "brief-build-B2.md"
    brief = (own_dir / "brief-build-B2.md").read_text(encoding="utf-8")
    assert "Files: 3" in brief and "Packages: rounds" in brief
    assert "B2 prose for its builder." in brief


def test_nobody_is_told_by_the_go_order_not_to_the_empty_seat(planned):
    own_dir = planned()
    finished(own_dir)
    comms = FakeComms(held=("owner-1",))
    comms.queue_owner_name = "owner-1"
    ctx = _go_ctx(own_dir, comms)

    done = starting._nobody(ctx)

    assert done.outcome == starting.NOBODY
    [told] = comms.told.values()
    assert told.to == ["owner-1"]


def test_a_go_turns_the_self_start_on_for_its_round_alone(planned, write_config):
    own_dir = planned(on=False)
    state = folded(own_dir)
    settings = starting.own.load()

    assert starting.is_on_for(settings, "proj-a", state) is False
    state.started = {"said": "Yes, go.", "record": PTR}
    assert starting.is_on_for(settings, "proj-a", state) is True
    assert starting.start_off_written(settings, "proj-a") is False


def test_a_go_leaves_an_off_the_person_wrote_off(planned, write_config):
    own_dir = planned(on=False)
    write_config("[projects.proj-a]\nstart_when_ready = false\n")
    state = folded(own_dir)
    state.started = {"said": "Yes, go.", "record": PTR}
    settings = starting.own.load()

    assert starting.start_off_written(settings, "proj-a") is True
    assert starting.is_on_for(settings, "proj-a", state) is False


def test_without_comms_the_start_is_said_and_returned(planned):
    own_dir = planned()
    finished(own_dir)
    said = []

    [done] = starting.after_finish(ROUND, "B1", by="finisher", comms=None,
                                   say=said.append)

    # Without comms nobody vouches for the lead's session, so the name is not
    # filled in and the stage stays uncommissioned, said and returned as such.
    assert said == [done.line] and done.outcome == starting.NOBODY
    assert not events(own_dir, "build.commissioned")


# -- what the lead gives ahead ------------------------------------------------------------

def test_start_clear_takes_back_what_was_given(planned, tmp_path, capsys):
    own_dir = planned()
    starting.set_start(ROUND, "B2", builder="coder-9", by=LEAD)
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)
    both = starting.given(folded(own_dir), "B2")
    assert (both.builder, both.is_queued) == ("coder-9", True)

    assert main(["mark", ROUND, "B2", "--start-clear", "--as", LEAD]) == 0

    assert starting.given(folded(own_dir), "B2") is None
    assert "self-start: the round's lead, not queued" in capsys.readouterr().out


def test_a_body_is_sized_at_the_mark(planned, tmp_path):
    planned()

    with pytest.raises(Refused) as caught:
        starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path, "B1"),
                           by=LEAD)

    assert "names B1, and the command B2" in caught.value.unmet[0].reason


def test_a_stage_with_a_build_takes_no_start_mark(planned):
    planned()
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    with pytest.raises(Refused) as caught:
        starting.set_start(ROUND, "B1", builder="coder-9", by=LEAD)

    assert "nothing left to start" in caught.value.unmet[0].reason


@pytest.mark.parametrize("given", [{}, {"clear": True, "builder": "x"},
                                   {"queued": True}, {"brief": "body.md"}])
def test_a_start_mark_that_says_nothing_or_too_much_is_refused(given):
    with pytest.raises(BadArgument):
        starting.set_start(ROUND, "B2", by=LEAD, **given)


# -- needs --------------------------------------------------------------------------------

def test_a_need_on_an_unfinished_build_holds_the_stage_by_hand_and_by_itself(
        planned, comms):
    own_dir = planned(b2_after=(), b2_needs=(f"{OTHER}:B1",))
    opening.open_round(OTHER, description="another round", by="planner", flow="fix")
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")

    assert starting.start_ready(by="timer", comms=comms) == []
    with pytest.raises(Refused) as caught:
        commissioning.commission(ROUND, "B2", builder="coder", by="planner")
    step = steps.one(folded(own_dir), steps.COMMISSION, "B2", name=ROUND)

    reason = f"{needs.UNFINISHED}: B2 needs {OTHER} B1, which is not finished"
    assert reason in [one.reason for one in caught.value.unmet]
    assert step.state == steps.WAITING and reason in [one.reason for one in step.waits]
    assert comms.told == {}


def test_the_finish_of_the_build_a_stage_needs_starts_it(planned, comms, tmp_path):
    own_dir = planned(b2_after=(), b2_needs=(f"{OTHER}:B1",))
    opening.open_round(OTHER, description="another round", by="planner", flow="fix")
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    finished(round_dir(tmp_path, OTHER))

    [done] = starting.after_finish(OTHER, "B1", by="finisher", comms=comms)

    assert (done.name, done.stage, done.outcome) == (ROUND, "B2", starting.READY)
    assert [one["stage"] for one in events(own_dir, "build.commissioned")] == ["B1", "B2"]


def test_a_need_written_in_another_case_is_started_by_that_finish(planned, comms,
                                                                    tmp_path):
    own_dir = planned(b2_after=(), b2_needs=("PROJ-A/b-round:B1",))
    opening.open_round(OTHER, description="another round", by="planner", flow="fix")
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    finished(round_dir(tmp_path, OTHER))

    [done] = starting.after_finish(OTHER, "B1", by="finisher", comms=comms)

    assert (done.name, done.stage, done.outcome) == (ROUND, "B2", starting.READY)
    assert [one["stage"] for one in events(own_dir, "build.commissioned")] == ["B1", "B2"]


def test_a_need_whose_stage_left_its_plan_tells_the_lead_once(planned, comms, tmp_path):
    own_dir = planned(b2_after=(), b2_needs=(f"{OTHER}:B1",))
    commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    opening.open_round(OTHER, description="another round", by="planner", flow="fix")
    other = log.round_log(round_dir(tmp_path, OTHER))
    log.append(other, "stage.declared", {"id": "B1", "repo": "proj-a", "branch": "x",
                                         "after": []}, by="planner")
    ruling.rule(OTHER, item="unstage:B1", record=PTR, by="planner")

    [one] = starting.start_ready(by="timer", comms=comms)
    [two] = starting.start_ready(by="timer", comms=comms)

    assert one.outcome == two.outcome == starting.GONE
    assert list(comms.told) == [(starting.NEEDS_GONE, ROUND, "B2", f"{OTHER}:B1")]
    assert f"unafter:B2={OTHER}:B1" in comms.told[next(iter(comms.told))].text
    assert len(events(own_dir, "build.commissioned")) == 1


def test_mark_needs_adds_one_and_the_operator_takes_it_off(planned, capsys):
    own_dir = planned()

    assert main(["mark", ROUND, "B2", "--needs", f"{OTHER}:B3", "--as", LEAD]) == 0
    assert f"B2   needs: {OTHER}:B3   added: {OTHER}:B3" in capsys.readouterr().out
    assert folded(own_dir).stages[1].needs == (f"{OTHER}:B3",)
    with pytest.raises(Refused):
        needs.add(ROUND, "B2", f"{OTHER}:B3", by=LEAD)

    ruling.rule(ROUND, item=f"unafter:B2={OTHER}:B3", record=PTR, by="planner")

    assert folded(own_dir).stages[1].needs == ()
    assert folded(own_dir).stages[1].after == ("B1",)


def test_a_need_on_the_round_itself_is_refused(planned):
    planned()

    with pytest.raises(Refused) as caught:
        needs.add(ROUND, "B2", f"{ROUND}:B1", by=LEAD)

    assert "--after B1" in caught.value.unmet[0].fix


@pytest.mark.parametrize("text", ["", "moxi/x", "moxi/x:B0", "x:B1", "a/b:B1,a/b:B1"])
def test_a_needs_list_that_cant_be_read_is_refused(text):
    with pytest.raises(BadArgument):
        needs.parse(text)


def test_the_design_block_declares_needs_and_a_later_block_only_adds(planned, tmp_path):
    own_dir = planned(b2_needs=(f"{OTHER}:B1",))
    assert folded(own_dir).stages[1].needs == (f"{OTHER}:B1",)

    (own_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
        "# A design\n\n```toml rounds\n" + stage_rows(b2_needs=(f"{OTHER}:B2",))
        + "\n```\n")), encoding="utf-8")
    freezing.freeze(ROUND, by="scout")

    assert folded(own_dir).stages[1].needs == (f"{OTHER}:B1", f"{OTHER}:B2")


def test_a_need_the_operator_took_off_stays_off_when_a_later_block_still_lists_it(
        planned, capsys):
    own_dir = planned(b2_needs=(f"{OTHER}:B1",))
    unneeded = ruling.rule(ROUND, item=f"unafter:B2={OTHER}:B1", record=PTR,
                           by="planner")
    assert folded(own_dir).stages[1].needs == ()

    (own_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
        "# A design\n\n```toml rounds\n" + stage_rows(b2_needs=(f"{OTHER}:B1",))
        + "\n# edited\n```\n")), encoding="utf-8")
    capsys.readouterr()
    assert main(["fold", ROUND, "--as", "scout"]) == 0

    assert folded(own_dir).stages[1].needs == ()
    out = capsys.readouterr().out
    assert f"kept off: B2 still does not need {OTHER}:B1: {unneeded.id} took it off" in out
    assert "a need kept off is held again by mark --needs" in out


def fold_with(own_dir: Path, **rows) -> None:
    """Fold the design of the round at `own_dir`, written again with `rows`."""
    (own_dir / "design.md").write_text(design_kit.with_rows(design_kit.with_round_line(
        "# A design\n\n```toml rounds\n" + stage_rows(**rows) + "\n```\n")),
        encoding="utf-8")
    assert main(["fold", ROUND, "--as", "scout"]) == 0


def test_a_need_marked_then_taken_off_stays_off_when_a_block_first_lists_it(
        planned, capsys):
    own_dir = planned()
    assert main(["mark", ROUND, "B2", "--needs", f"{OTHER}:B1", "--as", LEAD]) == 0
    unneeded = ruling.rule(ROUND, item=f"unafter:B2={OTHER}:B1", record=PTR,
                           by="planner")
    capsys.readouterr()

    fold_with(own_dir, b2_needs=(f"{OTHER}:B1",))

    assert folded(own_dir).stages[1].needs == ()
    out = capsys.readouterr().out
    assert f"kept off: B2 still does not need {OTHER}:B1: {unneeded.id} took it off" in out
    assert "added: B2 now needs" not in out


def test_a_need_taken_off_stays_off_when_a_block_leaves_it_out_and_lists_it_again(
        planned, capsys):
    own_dir = planned(b2_needs=(f"{OTHER}:B1",))
    unneeded = ruling.rule(ROUND, item=f"unafter:B2={OTHER}:B1", record=PTR,
                           by="planner")
    fold_with(own_dir, b2_needs=())
    capsys.readouterr()

    fold_with(own_dir, b2_needs=(f"{OTHER}:B1",))

    assert folded(own_dir).stages[1].needs == ()
    assert (f"kept off: B2 still does not need {OTHER}:B1: {unneeded.id} took it off"
            in capsys.readouterr().out)


def test_a_need_marked_again_after_the_ruling_is_no_longer_ruled_off(planned):
    own_dir = planned(b2_needs=(f"{OTHER}:B1",))
    ruling.rule(ROUND, item=f"unafter:B2={OTHER}:B1", record=PTR, by="planner")
    assert freezing._ruled_off(folded(own_dir), "B2", f"{OTHER}:B1") is not None

    needs.add(ROUND, "B2", f"{OTHER}:B1", by=LEAD)

    assert freezing._ruled_off(folded(own_dir), "B2", f"{OTHER}:B1") is None


def test_fold_says_each_need_a_block_adds(planned, capsys):
    own_dir = planned(b2_needs=(f"{OTHER}:B1",))
    capsys.readouterr()

    fold_with(own_dir, b2_needs=(f"{OTHER}:B1", f"{OTHER}:B2"))

    assert f"added: B2 now needs {OTHER}:B2 too" in capsys.readouterr().out


def test_a_need_reads_from_the_other_rounds_log(planned, tmp_path):
    planned()
    opening.open_round(OTHER, description="another round", by="planner", flow="fix")
    other = round_dir(tmp_path, OTHER)

    assert needs.read(f"{OTHER}:B1") == needs.WAITING
    assert needs.read("proj-a/missing:B1") == needs.WAITING
    finished(other)
    assert needs.read(f"{OTHER}:B1") == needs.FINISHED


def test_a_stage_with_no_body_given_is_not_queued(planned, comms):
    own_dir = planned()
    finished(own_dir)

    [done] = start(comms)

    assert done.outcome == starting.READY and done.brief is None
    assert not events(own_dir, step_workers.EVENT)
    assert not (done.block.parent / starting.BRIEF_FILE).exists()


def test_the_refusal_code_is_the_reasons_own_word_else_a_digest():
    assert starting.code_of(["needs-builder: a commissioned build"]) == "needs-builder"
    one = starting.code_of(["the branch other is in proj-a already"])
    assert one == starting.code_of(["the branch other is in proj-a already"])
    assert len(one) == 12 and one != starting.code_of(["something else"])



# -- a stage a put-off item names ---------------------------------------------------------

HERE = "box-a"
THERE = "box-b"


class LookComms(FakeComms):
    """comms' teller as the look and the self-start both use it: every send delivered."""

    def tell(self, module, name, key, to, text, **more):
        super().tell(module, name, key, to, text, **more)
        return SimpleNamespace(state="sent", sends=[], why=None, already_told=False,
                               key=tuple(key))

    def texts(self, first: str) -> list[str]:
        return [one.text for key, one in self.told.items() if key[0] == first]


@pytest.fixture
def named(planned, tmp_path, monkeypatch):
    """`named(**rows)`: the round as `planned` makes it with the switch off, a launcher
    read as installed, comms' queue owner as nobody, and an item of proj-a that starts
    B2 written on this machine; returns the round's own_dir."""
    from moxi_rounds import later

    monkeypatch.setattr(starting, "_launcher_installed", lambda: True)
    monkeypatch.setattr(later, "_queue_owner", lambda: None)
    monkeypatch.setattr("moxi_rounds.places.host", lambda: HERE)

    def make(*, brief=True, **rows):
        own_dir = planned(on=False, **rows)
        if brief:
            starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path),
                               by=LEAD)
        later.add(ROUND, "B2", until=[], by="scout")
        return own_dir

    return make


def item(item_id="D1"):
    from moxi_rounds import later

    return later.read("proj-a")[1].find(item_id)


def tick(comms, monkeypatch=None):
    from moxi_rounds import driving

    return driving.drive_due(comms=comms)


def commissioned(own_dir) -> list[dict]:
    return events(own_dir, "build.commissioned")


def test_planned_reads_the_after_the_brief_the_launcher_the_park_and_the_build(
        planned, tmp_path, monkeypatch):
    installed = [True]
    monkeypatch.setattr(starting, "_launcher_installed", lambda: installed[0])
    own_dir = planned(on=False)

    def how():
        return starting.planned(ROUND, "B2").how

    # What else is missing is said while the after waits too.
    found = starting.planned(ROUND, "B2")
    assert found.how == starting.PLAN_MISSING
    assert [one.code for one in found.missing] == [starting.BRIEF]
    assert "--start-queued --brief FILE" in found.missing[0].fix
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)
    assert how() == starting.PLAN_WAITING
    finished(own_dir)
    assert how() == starting.ALL_PLANNED
    installed[0] = False
    assert [one.code for one in starting.planned(ROUND, "B2").missing] == ["launcher"]
    installed[0] = True
    marking.set_hold(ROUND, "B2", held=True, record=PTR, by=LEAD)
    assert how() == starting.PLAN_PARKED
    marking.set_hold(ROUND, "B2", held=False, record=PTR, by=LEAD)
    assert starting.planned(ROUND, "B9").how == starting.PLAN_NEVER
    commissioning.commission(ROUND, "B2", builder="coder-9", by=LEAD)
    assert how() == starting.PLAN_BUILT


def test_a_question_that_holds_the_stage_is_missing_and_not_silent(planned, tmp_path,
                                                                   monkeypatch):
    monkeypatch.setattr(starting, "_launcher_installed", lambda: True)
    own_dir = planned(on=False, question=True)
    finished(own_dir)
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)
    found = starting.planned(ROUND, "B2")
    assert found.how == starting.PLAN_MISSING
    assert [one.code for one in found.missing] == ["question:Q1"]


def test_only_the_queue_tick_starts_the_stage_an_item_names(named, monkeypatch, tmp_path,
                                                             capsys):
    from moxi_rounds import driving, later
    from moxi_rounds import settings as own

    comms = LookComms()
    own_dir = named(brief=False)
    assert item().stage == f"{ROUND}:B2" and item().until == ()
    finished(own_dir)
    # A finish's own wake sets the look's mark alone.
    driving.after_finish(ROUND, "B1", by="finisher", comms=comms)
    # The command that gives the brief, inside an agent's session, sees it all planned.
    monkeypatch.setenv("CLAUDECODE", "1")
    assert main(["mark", ROUND, "B2", "--start-queued", "--brief",
                 str(body_file(tmp_path))]) == 0
    assert item().state == later.DUE_STATE and not commissioned(own_dir)
    # One outside a session, and the notices pass, start nothing either.
    monkeypatch.delenv("CLAUDECODE")
    assert main(["later", "add", "proj-a", "other work", "--until", "3d"]) == 0
    driving.notices_pass(by="timer", settings=own.load(), comms=comms)
    assert not commissioned(own_dir) and item().state == later.DUE_STATE
    assert comms.told == {}
    capsys.readouterr()

    tick(comms)
    tick(comms)

    [made] = commissioned(own_dir)
    assert made["stage"] == "B2" and made["self_start"] is True
    [marked] = events(own_dir, step_workers.EVENT)
    assert marked["queued"] is True
    [line] = comms.texts(starting.STARTED)
    assert line.startswith(f"{ROUND} B2 is commissioned and queued")
    ended = item()
    assert ended.state == later.ENDED_STATE and ended.ended.how == later.STARTED
    assert ended.ended.record == f"{ROUND}:B2"


def test_a_parked_stage_starts_nothing_is_not_taken_over_and_starts_after_release(
        named, monkeypatch):
    from moxi_rounds import later, later_look

    comms = LookComms()
    own_dir = named()
    marking.set_hold(ROUND, "B2", held=True, record=PTR, by=LEAD)
    finished(own_dir)
    tick(comms)
    tick(comms)
    assert not commissioned(own_dir) and comms.told == {}
    assert item().state == later.DUE_STATE
    for after_days in (0, 2, 4):
        later_look.look(comms=comms, machine=THERE, tick=True,
                        now_s=__import__("time").time() + after_days * 86400)
    assert item().taken_by is None and comms.told == {}

    marking.set_hold(ROUND, "B2", held=False, record=PTR, by=LEAD)
    tick(comms)

    assert len(commissioned(own_dir)) == 1
    assert item().ended.how == later.STARTED


def test_what_is_missing_is_told_once_and_the_tick_after_it_is_given_starts_it(
        named, tmp_path):
    from moxi_rounds import later, later_look

    comms = LookComms()
    own_dir = named(brief=False)
    finished(own_dir)
    for _tick in range(3):
        tick(comms)
    [text] = comms.texts(later_look.KEY)
    assert "no builder's brief was given ahead for B2" in text
    assert f"moxi rounds mark {ROUND} B2 --start-queued --brief FILE" in text
    assert item().was_told(f"{later_look.MISSING_PREFIX}{starting.BRIEF}")
    assert not commissioned(own_dir)
    starting.set_start(ROUND, "B2", queued=True, brief=body_file(tmp_path), by=LEAD)

    tick(comms)

    assert len(commissioned(own_dir)) == 1 and item().ended.how == later.STARTED


def test_a_stage_started_by_hand_ends_its_item_as_started(named):
    from moxi_rounds import later, later_look

    own_dir = named()
    finished(own_dir)
    commissioning.commission(ROUND, "B2", builder="coder-9", by=LEAD)

    later_look.look(comms=None)

    assert item().ended.how == later.STARTED and len(commissioned(own_dir)) == 1


def test_another_machine_never_starts_it_until_it_is_moved_there(named):
    from moxi_rounds import later, later_look

    comms = LookComms()
    own_dir = named()
    finished(own_dir)
    later_look.look(comms=comms, machine=THERE, tick=True)
    assert not commissioned(own_dir)
    later.wait("proj-a", "D1", until=[], here=True, by="scout", machine=THERE)
    assert item().machine == THERE and item().until == ()

    later_look.look(comms=comms, machine=THERE, tick=True)

    assert len(commissioned(own_dir)) == 1 and item().ended.how == later.STARTED


def test_the_writer_starts_once_after_another_machine_sends_the_notice(
        named, monkeypatch, write_config):
    from moxi_rounds import api, later, later_look, places

    presets = pytest.importorskip("moxi_launcher.presets")
    queue_store = pytest.importorskip("moxi_launcher.queue_store")
    round_pull = pytest.importorskip("moxi_launcher.round_pull")
    store = pytest.importorskip("moxi_launcher.store")
    comms = LookComms()
    own_dir = named()
    write_config('[models]\nfirst = "test-model"\nsecond = "test-model"\n')
    rotation = presets.path()
    rotation.parent.mkdir(parents=True, exist_ok=True)
    rotation.write_text('[rotation.test]\nharness = "claude"\nmax_running = 1\n',
                        encoding="utf-8")
    finished(own_dir)
    later_look.look(comms=comms)
    assert item().state == later.DUE_STATE

    future_s = time.time() + 2 * later_look.DAY_S
    monkeypatch.setattr(later_look, "time", SimpleNamespace(time=lambda: future_s))
    with closing(store.connect()) as conn:
        monkeypatch.setattr(places, "host", lambda: THERE)
        tick(comms)
        assert round_pull.pull(conn, api) == []
        assert not commissioned(own_dir) and not queue_store.jobs(conn)
        assert (item().machine, item().taken_by) == (HERE, THERE)
        [notice] = comms.texts(later_look.KEY)
        assert f"waits for {HERE} to start it" in notice

        monkeypatch.setattr(places, "host", lambda: HERE)
        tick(comms)
        [made] = commissioned(own_dir)
        assert made["stage"] == "B2"
        round_pull.pull(conn, api)
        assert item().ended.how == later.STARTED

        monkeypatch.setattr(places, "host", lambda: THERE)
        tick(comms)
        assert round_pull.pull(conn, api) == []
        [job] = queue_store.jobs(conn)
        assert job.state == "waiting"
        assert job.settings["pulled"][:3] == [ROUND, "B2", "build"]
        assert commissioned(own_dir) == [made]
        assert len([key for key in comms.calls if key[0] == later_look.KEY]) == 1


def test_a_tick_starts_at_most_per_tick_and_the_next_tick_the_rest(
        named, tmp_path, write_config, monkeypatch):
    from moxi_rounds import later, later_look

    comms = LookComms()
    own_dir = named(b2_after=())
    starting.set_start(ROUND, "B1", queued=True,
                       brief=body_file(tmp_path, stage="B1", name="b1.md"), by=LEAD)
    later.add(ROUND, "B1", until=[], by="scout")
    write_config("[drive]\nper_tick = 1\n")
    run_pass = later_look._pass
    starts = []

    def look_again(ctx):
        run_pass(ctx)
        starts.append(len(commissioned(own_dir)))
        if len(starts) == 1:
            later_look.mark(ctx.env)

    monkeypatch.setattr(later_look, "_pass", look_again)

    tick(comms)
    assert starts == [1, 1]
    tick(comms)

    assert sorted(one["stage"] for one in commissioned(own_dir)) == ["B1", "B2"]


def test_a_stage_that_leaves_the_plan_tells_its_owner_it_never_will(named):
    from moxi_rounds import later

    comms = LookComms()
    own_dir = named()
    ruling.rule(ROUND, item="unstage:B2", record=PTR, by="planner")

    tick(comms)

    assert item().state == later.DUE_STATE and item().why == later.NEVER
    assert not commissioned(own_dir)
    [text] = [one.text for one in comms.told.values()]
    assert "B2" in text and "never" in text
