"""When a round's finished line is due, the terminal list of ready rounds, the one
request for a missing sentence, historical rounds and their admission."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_finish import (POINTER, ROUND, _make_ready, configure, of_type,  # noqa: F401
                         ready, repo)
from test_install_step import marked_of, write_record

from moxi_rounds import (dropping, finished, finishing, install_steps, log, opening, ruling,
                         switches, telling, verdicts)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

AT = "2026-12-09T03:09:12Z"
LATER = "2026-12-10T03:09:12Z"
LANDING = "c" * 40
SAYS = "Search finds archived notes on the notes page."
DESCRIBED = "the round's description: a placeholder round"


class Comms:
    """comms' teller as the request uses it, with a queue keeper."""

    def __init__(self, owner: str = "keeper"):
        self.owner, self.calls = owner, []

    def queue_owner(self):
        return self.owner

    def tell(self, module_name, name, key, to, text, **options):
        self.calls.append({"key": tuple(key), "to": list(to), "text": text})
        return SimpleNamespace(key=tuple(key), reached=tuple(to), state="told")


@pytest.fixture
def comms(monkeypatch):
    found = Comms()
    monkeypatch.setattr(telling, "comms_api", lambda: found)
    return found


# -- when the line is due ----------------------------------------------------------------

def events(*more: dict) -> list[dict]:
    made = [{"type": "round.opened", "description": "a round", "flow": "full",
             "steps": [{"step": "build"}]},
            {"type": "stage.declared", "id": "B1", "repo": "proj-a", "branch": "b1",
             "after": []},
            {"type": "stage.declared", "id": "B2", "repo": "proj-a", "branch": "b2",
             "after": []},
            *more]
    return [{"v": 1, "n": n, "at": AT, "actor": "lead", **one}
            for n, one in enumerate(made, start=1)]


def commissioned(stage: str, n: int) -> dict:
    return {"type": "build.commissioned", "stage": stage, "n": n, "build": n,
            "repo": "proj-a", "branch": stage.lower(), "base": "a" * 40,
            "target": "main"}


def finished_by_merge(stage: str) -> list[dict]:
    return [{"type": "finish.action", "stage": stage, "tip": "b" * 40, "id": "merge",
             "kind": "merge", "state": "ok", "landing": LANDING,
             "target_before": "a" * 40},
            {"type": "finish.done", "stage": stage, "tip": "b" * 40}]


def fold(*more: dict) -> states.State:
    made = events(*more)
    for one in made:
        if one["type"] == "build.commissioned":
            one["n"] = one["build"]
    return states.fold(made)


def test_a_round_with_no_landing_of_its_own_is_never_ready():
    assert finished.ready(fold()) is None
    assert finished.ready(fold(commissioned("B1", 4), commissioned("B2", 5))) is None
    # A finish with no merge is no landing.
    assert finished.ready(fold(commissioned("B1", 4),
                               {"type": "finish.done", "stage": "B1",
                                "tip": "b" * 40})) is None


def test_every_stage_in_the_plan_holds_the_line_until_its_build_lands():
    one_landed = [commissioned("B1", 4), *finished_by_merge("B1")]
    assert finished.ready(fold(*one_landed)) is None
    assert finished.ready(fold(*one_landed, commissioned("B2", 7))) is None
    found = finished.ready(fold(*one_landed, commissioned("B2", 7),
                                *finished_by_merge("B2")))
    assert found is not None and (found.landings, found.dropped) == (2, False)


def test_a_dropped_build_holds_the_line_until_its_stage_is_built_again():
    first = [commissioned("B1", 4), *finished_by_merge("B1"), commissioned("B2", 7),
             {"type": "build.dropped", "stage": "B2", "by": "lead"}]
    assert finished.ready(fold(*first)) is None
    assert finished.ready(fold(*first, commissioned("B2", 9),
                               *finished_by_merge("B2"))) is not None


def test_a_queue_landing_counts_once_its_install_check_ran():
    dropped = [commissioned("B1", 4), commissioned("B2", 5),
               {"type": "queue.landed", "stage": "B2", "tip": "b" * 40, "batch": "q-1",
                "landing": LANDING},
               {"type": "round.dropped", "by": "operator", "record": POINTER}]
    assert finished.ready(fold(*dropped)) is None
    found = finished.ready(fold(*dropped, {"type": install_steps.CHECKED, "stage": "B2",
                                           "landing": LANDING, "why": "none owed"}))
    assert found is not None and found.dropped and found.landings == 1


def test_an_open_install_step_holds_the_line_also_in_a_dropped_round():
    step = {"type": switches.RECORDED, "id": "N1", "how": "deploy it", "needs": "director",
            "kind": "install", "stage": "B1", "what": "deploy it", "landing": LANDING,
            "repo": "proj-a", "manual": True}
    made = [commissioned("B1", 4), *finished_by_merge("B1"), step,
            {"type": "round.dropped", "by": "operator", "record": POINTER}]
    assert finished.ready(fold(*made)) is None
    marked = {"type": switches.MARKED, "id": "N1", "state": "done", "turn": "on",
              "record": POINTER, "read": False, "at": LATER}
    found = finished.ready(fold(*made, marked))
    assert found is not None and found.dropped


def test_a_close_or_a_waiting_retro_holds_nothing():
    made = [commissioned("B1", 4), *finished_by_merge("B1"), commissioned("B2", 7),
            *finished_by_merge("B2"), {"type": "round.closed"}]
    assert finished.ready(fold(*made)) is not None


# -- the list, the request, historical rounds --------------------------------------------

def listed(capsys, *argv: str) -> str:
    capsys.readouterr()
    assert main(["finished", *argv]) == 0
    return capsys.readouterr().out


@pytest.fixture
def before_upgrade(repo, configure, tmp_path, capsys, monkeypatch):  # noqa: F811
    """The ready round of `test_finish`, commissioned as before the sentence was asked
    for: its log holds no `finished.line`."""
    with monkeypatch.context() as patched:
        patched.setattr(finished, "at_commission", lambda *_args, **_kw: [])
        made = _make_ready(repo, configure, tmp_path, capsys)
    assert of_type(made[0], finished.EVENT) == []
    return made


def test_a_program_commission_asks_once_and_not_again_when_ready(
        comms, repo, configure, tmp_path, capsys):  # noqa: F811
    path, _tree = _make_ready(repo, configure, tmp_path, capsys)
    assert [(one["key"], one["to"]) for one in comms.calls] == [
        ((finished.ASK_KEY, ROUND), ["keeper"])]
    assert "was commissioned without its finished line" in comms.calls[0]["text"]
    assert f"moxi rounds finished {ROUND} --line TEXT" in comms.calls[0]["text"]
    (asked,) = of_type(path, finished.ASKED)
    assert asked["to"] == ["keeper"]

    finishing.finish(ROUND, "B1", by="coder")
    install_steps.installed(by="lead")

    assert len(comms.calls) == 1
    out = listed(capsys)
    assert f"  {ROUND}: {DESCRIBED}\n" in out
    assert f"  {ROUND} (asked): moxi rounds finished {ROUND} --line TEXT" in out


def test_a_round_from_before_the_upgrade_asks_once_when_it_becomes_ready(
        comms, before_upgrade, capsys, monkeypatch):
    path, _tree = before_upgrade
    monkeypatch.setattr(comms, "owner", "lead-a")
    log.append(path, "lead.changed", {"lead": "lead-a"}, by="planner")
    assert listed(capsys) == "finished, ready to use:\n  none\n"
    assert comms.calls == []

    finishing.finish(ROUND, "B1", by="coder")
    install_steps.installed(by="lead")

    # The lead is the queue keeper too: told once.
    assert [(one["key"], one["to"]) for one in comms.calls] == [
        ((finished.ASK_KEY, ROUND), ["lead-a"])]
    assert "is ready, landed and installed, and has no finished line" in (
        comms.calls[0]["text"])
    assert len(of_type(path, finished.ASKED)) == 1
    assert f"  {ROUND}: {DESCRIBED}\n" in listed(capsys)


def test_without_comms_the_list_keeps_the_request(before_upgrade, capsys, monkeypatch):
    monkeypatch.setattr(telling, "comms_api", lambda: None)
    path, _tree = before_upgrade
    listed(capsys)
    finishing.finish(ROUND, "B1", by="coder")

    assert of_type(path, finished.ASKED) == []
    out = listed(capsys)
    assert f"  {ROUND}: moxi rounds finished {ROUND} --line TEXT" in out
    found = json.loads(listed(capsys, "--json"))
    assert found["ask"] == [{"round": ROUND, "asked": False}]
    assert [one["round"] for one in found["lines"]] == [ROUND]


def test_a_sentence_given_later_replaces_the_description_and_quiet_is_not_listed(
        ready, capsys):  # noqa: F811
    finishing.finish(ROUND, "B1", by="coder")
    assert main(["finished", ROUND, "--line", SAYS, "--as", "keeper"]) == 0
    found = json.loads(listed(capsys, "proj-a", "--json"))
    assert found["project"] == "proj-a"
    [line] = found["lines"]
    assert (line["round"], line["text"], line["description"], line["by"]) == (
        ROUND, SAYS, False, "keeper")
    assert main(["finished", ROUND, "--line", "quiet"]) == 0
    out = listed(capsys)
    assert out.startswith("finished, ready to use:\n  none\n")
    assert "quiet, not listed: 1" in out


def test_the_waiting_list_points_to_the_finished_list(ready, capsys):  # noqa: F811
    capsys.readouterr()
    assert main(["list", "--waiting"]) == 0
    assert "moxi rounds finished" not in capsys.readouterr().out
    listed(capsys)
    finishing.finish(ROUND, "B1", by="coder")
    capsys.readouterr()
    assert main(["list", "--waiting"]) == 0
    assert ("finished, ready to use: 1; moxi rounds finished lists them"
            in capsys.readouterr().out)


def test_a_dropped_round_is_listed_after_its_install(
        ready, repo, configure, tmp_path, capsys):  # noqa: F811
    path, _tree = ready
    configure("manual_install = true")
    finishing.finish(ROUND, "B1", by="coder")
    [step] = switches.open_of(states.fold(log.read_round(path)))
    assert step.kind == switches.INSTALL
    assert listed(capsys).startswith("finished, ready to use:\n  none\n")
    capsys.readouterr()

    assert main(["mark", ROUND, step.id, "--done", "--record", POINTER,
                 "--as", "lead"]) == 0
    assert len(marked_of(path)) == 1
    out = listed(capsys)
    assert f"  {ROUND}: {DESCRIBED}\n" in out


def test_a_round_dropped_after_its_queue_landing_is_listed_once_checked(
        ready, repo, tmp_path, capsys):  # noqa: F811
    from test_install_step import _land_by_queue

    path, tree = ready
    listed(capsys)
    _land_by_queue(path, repo, tree)
    dropping.drop(ROUND, by="operator", record=POINTER, run_by="planner")
    assert listed(capsys).startswith("finished, ready to use:\n  none\n")
    prefix = tmp_path / "py"
    write_record(prefix, repo=str(repo.root), branch="main", paths=["README"],
                 commit=repo.rev("main"))

    install_steps.installed(by="lead", prefix=str(prefix))

    assert len(of_type(path, install_steps.CHECKED)) == 1
    out = listed(capsys)
    assert f"  {ROUND}: {finished.PART_OF}: a placeholder round\n" in out


def test_rounds_ready_at_the_first_use_are_historical_until_admitted(
        comms, before_upgrade, capsys, monkeypatch):
    path, _tree = before_upgrade
    with monkeypatch.context() as patched:
        # The finish of a version before the upgrade.
        patched.setattr(finished, "first_use", lambda *_args, **_kw: None)
        patched.setattr(finished, "ask", lambda *_args, **_kw: False)
        finishing.finish(ROUND, "B1", by="coder")

    out = listed(capsys, "--historical")
    assert out.startswith("finished, ready to use:\n  none\n")
    assert "not listed (admit one with moxi rounds finished ROUND --backfill" in out
    assert f"\n  {ROUND}\n" in out
    install_steps.installed(by="lead")
    assert comms.calls == [] and of_type(path, finished.ASKED) == []

    with pytest.raises(BadArgument):
        finished.backfill(ROUND, SAYS, record="", by="lead")
    capsys.readouterr()
    assert main(["finished", ROUND, "--backfill", "--line", SAYS, "--record", POINTER,
                 "--as", "lead"]) == 0
    out = listed(capsys)
    assert out.startswith("finished, ready to use:\n  none\n\nAlso available:\n"
                          f"  {ROUND}: {SAYS}\n")
    (line,) = [one for one in of_type(path, finished.EVENT) if one.get("line")]
    assert (line["source"], line["record"]) == (finished.BACKFILL, POINTER)


def test_a_backfill_is_refused_without_a_pointer_for_a_round_not_historical_or_not_ready(
        ready, capsys):  # noqa: F811
    listed(capsys)
    with pytest.raises(Refused, match="is not a pointer to why the round's line"):
        finished.backfill(ROUND, SAYS, record="later", by="lead")
    with pytest.raises(Refused, match="is not ready"):
        finished.backfill(ROUND, SAYS, record=POINTER, by="lead")
    finishing.finish(ROUND, "B1", by="coder")
    with pytest.raises(Refused, match="needs no backfill"):
        finished.backfill(ROUND, SAYS, record=POINTER, by="lead")


def test_the_list_takes_its_options_only_where_they_mean_something(capsys):
    for argv in (["finished", "--backfill"], ["finished", "--record", POINTER],
                 ["finished", "proj-a", "--line", SAYS],
                 ["finished", ROUND, "--line", SAYS, "--json"],
                 ["finished", ROUND, "--line", SAYS, "--record", POINTER]):
        assert main(argv) != 0, argv


# -- an act other than a finish that leaves a round ready ---------------------------------

OLDER = "proj-a/older"


def hand_round(tmp_path, slug: str, *stage_ids: str, flow: str = "fix") -> Path:
    """A round of `proj-a` written by hand, with `stage_ids` declared, no finish having
    run in its project since the upgrade: returns its log."""
    opening.open_round(f"proj-a/{slug}", description="a placeholder round", by="planner",
                       flow=flow)
    path = log.round_log(tmp_path / "notes" / "rounds" / slug)
    for one in stage_ids:
        log.append(path, "stage.declared",
                   {"id": one, "repo": "proj-a", "branch": one.lower(), "after": []},
                   by="planner")
    return path


def commission_by_hand(path: Path, stage: str) -> None:
    log.append(path, "build.commissioned",
               {"stage": stage, "repo": "proj-a", "branch": stage.lower(),
                "base": "a" * 40, "target": "main", "builder": "coder"}, by="planner")


def land_by_hand(path: Path, stage: str) -> None:
    commission_by_hand(path, stage)
    for one in finished_by_merge(stage):
        log.append(path, one["type"], {k: v for k, v in one.items() if k != "type"},
                   by="coder")


@pytest.fixture
def older(tmp_path, add_project):
    """`proj-a` with `older`, a round that was ready before the project's first use."""
    add_project("proj-a", notes_root=tmp_path / "notes")
    land_by_hand(hand_round(tmp_path, "older", "B1"), "B1")
    return tmp_path


def first_use_on_record(tmp_path) -> list[dict]:
    rounds_dir = tmp_path / "notes" / "rounds"
    return [one for one in log.read(log.project_log(rounds_dir))
            if one["type"] == finished.BEGAN]


def listed_after(capsys, older) -> dict:
    """The list once the act ran: `ROUND` with the ready rounds, `OLDER` historical."""
    found = json.loads(listed(capsys, "--json"))
    assert found["historical"] == [OLDER]
    return found


def test_a_hand_mark_of_the_last_install_step_takes_the_first_use_before_it(
        older, capsys):
    path = hand_round(older, "a-round", "B1")
    land_by_hand(path, "B1")
    log.append(path, switches.RECORDED,
               {"id": "N1", "how": "deploy it", "needs": "director", "kind": "install",
                "stage": "B1", "what": "deploy it", "landing": LANDING, "repo": "proj-a",
                "manual": True}, by="coder")
    assert finished.ready(states.fold(log.read_round(path))) is None

    switches.mark(ROUND, "N1", by="lead", record=POINTER)

    assert first_use_on_record(older)
    found = listed_after(capsys, older)
    assert [one["round"] for one in found["lines"]] == [ROUND]


def test_a_rounds_drop_takes_the_first_use_before_it(older, capsys):
    path = hand_round(older, "a-round", "B1", "B2")
    land_by_hand(path, "B1")
    assert finished.ready(states.fold(log.read_round(path))) is None

    dropping.drop(ROUND, by="operator", record=POINTER, run_by="planner")

    assert first_use_on_record(older)
    found = listed_after(capsys, older)
    assert [(one["round"], one["dropped"]) for one in found["lines"]] == [(ROUND, True)]


def test_a_stage_leaving_the_plan_takes_the_first_use_before_it(older, capsys):
    path = hand_round(older, "a-round", "B1", "B2")
    land_by_hand(path, "B1")
    assert finished.ready(states.fold(log.read_round(path))) is None

    ruling.rule(ROUND, item="unstage:B2", record=POINTER, by="planner")

    assert first_use_on_record(older)
    found = listed_after(capsys, older)
    assert [(one["round"], one["dropped"]) for one in found["lines"]] == [(ROUND, False)]


def test_a_builds_drop_takes_the_first_use_before_it(older, capsys):
    path = hand_round(older, "a-round", "B1", "B2")
    land_by_hand(path, "B1")
    commission_by_hand(path, "B2")

    dropping.drop_build(ROUND, "B2", by="operator", record=POINTER, run_by="planner")

    # A dropped build holds its stage, so the drop leaves the round as it was; what
    # later leaves it ready finds the first use taken with only `older` in it.
    [began] = first_use_on_record(older)
    assert began["historical"] == ["older"]
    assert finished.ready(states.fold(log.read_round(path))) is None
    ruling.rule(ROUND, item="unstage:B2", record=POINTER, by="planner")
    found = listed_after(capsys, older)
    assert [one["round"] for one in found["lines"]] == [ROUND]


def test_a_designs_verdict_takes_the_first_use_before_it(older, capsys):
    import design_kit
    from test_verdict import fold as freeze_design
    from test_verdict import report, stage

    path = hand_round(older, "a-round", flow="full")
    round_dir = path.parent
    freeze_design(round_dir, stage("B1"), stage("B2"))
    land_by_hand(path, "B1")
    # The round's done-when line, on record since the first version, stays.
    freeze_design(round_dir, design_kit.ROUND_LINE + "\n" + stage("B1"))
    assert finished.ready(states.fold(log.read_round(path))) is None

    done = verdicts.record(ROUND, report(round_dir, design=2), by="critic")

    assert [one["id"] for one in done.event["applied"]] == ["B2"]
    assert first_use_on_record(older)
    found = listed_after(capsys, older)
    assert [one["round"] for one in found["lines"]] == [ROUND]

