"""`check --if-due`: the parts a build's pre-check owes run first, each in one place of the
machine's check line, then the check; what waits for a verdict; every way a part ends; the
one place of a plain `precheck`; and a command held in a place by hand (`line --hold`).
The gate, part, settings and check commands are fakes of the test's own project; every
lock is in the test's own state folder."""

from __future__ import annotations

import json
import os
import re
import shlex
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from moxi import proc
from quiet_kit import comes_with_the_place, update  # noqa: F401 -- a fixture
from test_check_count import fake  # noqa: F401 -- a fixture

from moxi_rounds import (check_line, checking, commissioning, errors, log, opening,
                         precheck_owed, prechecking, quiet, skips, write)
from moxi_rounds.cli import main
from moxi_rounds.errors import BadArgument, Refused

ROUND = "proj-a/a-round"

#: Every fake: `argv[1]` names the folder of the plan and the records, `argv[2]` which
#: command it stands for. Each run adds a line to `calls.jsonl` with the line's places
#: and tickets as it saw them.
FAKE = textwrap.dedent("""
    import json, os, sys
    from pathlib import Path
    home, kind, rest = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    plan = json.loads((home / "plan.json").read_text(encoding="utf-8"))
    locks = Path(plan["locks"])
    calls = home / "calls.jsonl"
    before = ([json.loads(one) for one in calls.read_text(encoding="utf-8").splitlines()]
              if calls.exists() else [])

    def say(**found):
        print(json.dumps(found))

    if kind == "settings":
        say(format=1)
        sys.exit(0)
    if kind == "gate":
        entries = [json.loads(one) for one in sys.stdin if one.strip()]
        passed = {one["name"] for one in entries if one["ok"]}
        cut = {one["name"] for one in entries if one.get("cut")}
        owed = []
        for one in plan["parts"]:
            halves = [one + ":1/2", one + ":2/2"] if one in cut else [one]
            owed += [half for half in halves if half not in passed or plan.get("forever")]
        shown = (len(owed) if plan.get("count") else
                 [{"part": one} for one in owed] if plan.get("objects") else owed)
        say(passed=not owed, tip=rest[0], why="owed " + ", ".join(owed), owed=shown)
        sys.exit(1 if owed else 0)

    held = [json.loads(one.read_text(encoding="utf-8"))
            for one in sorted(locks.glob("check*.holder.json"))]
    tickets = len(list((locks / "check.line").glob("[0-9]*.json")))
    call = {"kind": kind, "part": rest[0] if rest else None, "rest": rest[1:],
            "held": held, "tickets": tickets, "tag": os.environ.get("MOXI_RUN_TAG")}
    with open(calls, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(call) + "\\n")
    if kind == "check":
        sys.exit(0)
    part, run = rest[0], os.environ["MOXI_ROUNDS_PRECHECK_RUN"]
    ended = len([one for one in before if one["kind"] == "part" and one["part"] == part])
    if part == "next":
        done = [one for one in before if one["kind"] == "part"]
        left = plan["parts"][len(done):]
        if not left:
            say(part=None, run=run, entry=None, owed=0, detached=False)
            sys.exit(0)
        part, ended = left[0], 0
    does = (plan.get("does", {}).get(part) or ["pass"])[ended:] or ["pass"]
    does = does[0]
    started = home / "started.json"
    if part == "wait":
        was = json.loads(started.read_text(encoding="utf-8"))
        part, run = was["part"], was["run"]
    if does.startswith("raise "):
        from moxi_rounds.cli import main
        with open(home / "raises.txt", "a", encoding="utf-8") as fh:
            sys.stdout = sys.stderr = fh
            code = main(["line", "--first", does.split()[1], "B1", "--as", "lead"])
            print("exit", code)
        sys.stdout, sys.stderr = sys.__stdout__, sys.__stderr__
        does = (does.split() + ["pass"])[2]
    if does == "busy":
        print("another part is running here", file=sys.stderr)
        sys.exit(2)
    if does == "detach":
        started.write_text(json.dumps({"part": part, "run": run}), encoding="utf-8")
    print("the line of " + part)
    entry = {"name": part, "ok": does == "pass", "cut": does == "cut"}
    code = {"pass": 0, "fail": 1, "cut": 1, "detach": 3, "runs": 3}[does]
    say(part=part, run=run, entry=entry, owed=[], detached=code == 3)
    sys.exit(code)
""")


class Kit:
    """The project's fakes: `plan(parts, **how)` says what is owed and what each part
    does at each of its runs (`does`), `calls(kind)` gives what each run saw."""

    def __init__(self, home: Path, write_config):
        self.home = home
        self.write_config = write_config
        (home / "fake.py").write_text(FAKE, encoding="utf-8")
        self.plan()

    def words(self, kind: str, *more: str) -> str:
        return shlex.join([Path(sys.executable).as_posix(),
                           (self.home / "fake.py").as_posix(), self.home.as_posix(), kind,
                           *more])

    def configure(self, *extra: str, gated: bool = True, after: str = "") -> None:
        fields = {"command": self.words("check")}
        if gated:
            fields |= {"precheck": self.words("gate", "{tip}"),
                       "precheck_run": self.words("part", "{part}", "{workers}"),
                       "settings": self.words("settings")}
        table = ", ".join([*(f"{key} = {json.dumps(words)}" for key, words in fields.items()),
                           *extra])
        self.write_config(f"[projects.proj-a]\ncheck = {{ {table} }}\n{after}")

    def plan(self, *parts: str, **how) -> None:
        (self.home / "plan.json").write_text(json.dumps({
            "parts": parts, "locks": str(checking.lock_file().parent), **how}),
            encoding="utf-8")

    def calls(self, kind: str | None = None) -> list[dict]:
        path = self.home / "calls.jsonl"
        found = ([json.loads(one) for one in path.read_text(encoding="utf-8").splitlines()]
                 if path.exists() else [])
        return [one for one in found if kind in (None, one["kind"])]

    def ran(self) -> list[str | None]:
        """What ran, in order: each part's id, and `check`."""
        return [one["part"] or one["kind"] for one in self.calls()]


WAITS = 'wait_for_verdict = true, precheck_before_verdict = ["static:*", "lint"]'


@pytest.fixture
def kit(tmp_path, write_config) -> Kit:
    home = tmp_path / "fakes"
    home.mkdir()
    made = Kit(home, write_config)
    made.configure()
    return made


@pytest.fixture
def build(git_repo, tmp_path, capsys, kit):
    """The round, in the `fix` flow, with B1 commissioned on the branch `work` and one
    commit made on it. Returns `(round log, worktree repo, the commission)`."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}, by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    tree = type(git_repo)(made.worktree)
    tree.commit("work.txt", "the work")
    capsys.readouterr()
    return path, tree, made


@pytest.fixture
def slept(monkeypatch) -> list[float]:
    """The sleeps of the loop, none of them slept; its clock moves on by each."""
    found: list[float] = []
    monkeypatch.setattr(precheck_owed, "_sleep", found.append)
    monkeypatch.setattr(precheck_owed, "_monotonic", lambda: sum(found))
    return found


def check(**given):
    return checking.check(ROUND, "B1", by="coder", **{"if_due": True, **given})


def events(path: Path, kind: str) -> list[dict]:
    return [one for one in log.read(path) if one["type"] == kind]


def verdict(build, git_repo, said: str = "publishable", findings=()) -> None:
    path, tree, _made = build
    log.append(path, "verdict.recorded", {
        "kind": "build", "verdict": said, "pass": "full", "stage": "B1",
        "head": tree.rev(), "merge_base": git_repo.rev("main"), "model": "a-model",
        "by": "critic", "report": "a-report.md", "sha256": "a" * 64,
        "findings": list(findings)}, by="critic")


def no_places() -> bool:
    locks = checking.lock_file().parent
    return (not list(locks.glob("check*.holder.json"))
            and not check_line.tickets(checking.lock_file()))


# -- the owed parts, then the check ---------------------------------------------------------

@pytest.mark.parametrize("how", [{}, {"objects": True}], ids=["ids", "objects"])
def test_every_owed_part_runs_in_a_place_of_its_own_then_the_check(build, kit, how):
    path, _tree, _made = build
    kit.configure("precheck_workers = 3", "workers = 8", "memory_mib = 700",
                  after="[check_lock]\nneed_mib = 9000\n")
    kit.plan("static:tags", "tests:a", **how)
    said: list[str] = []

    done = check(say=said.append)

    assert done.passed and kit.ran() == ["static:tags", "tests:a", "check"]
    for call in kit.calls("part"):
        [held] = call["held"]
        assert (held["step"], held["part"]) == ("precheck", call["part"])
        assert check_line.Held(1, held).name == f"{ROUND} B1"
        assert (held["workers"], held["memory_mib"]) == (3, 700)
        assert (held["expect_mib"], held["run_tag"]) == (9000, call["tag"])
        assert call["rest"] == ["3"] and call["tickets"] == 0
    [held] = kit.calls("check")[0]["held"]
    assert (held["step"], held["workers"]) == ("check", 8) and "part" not in held
    assert [one["part"] for one in events(path, prechecking.RAN)] == [
        "static:tags", "tests:a"]
    places = [one for one in said if "check lock" in one]
    assert places == ["static:tags: holds check lock 1", "static:tags: let check lock 1 go",
                      "tests:a: holds check lock 1", "tests:a: let check lock 1 go"]
    assert no_places()


def test_a_part_declares_need_mib_where_the_table_declares_no_memory(build, kit):
    kit.configure(after="[check_lock]\nneed_mib = 9000\n")
    kit.plan("tests:a")
    check()
    [held] = kit.calls("part")[0]["held"]
    assert held["memory_mib"] == 9000


def test_a_part_declares_no_memory_where_nothing_gives_one(build, kit):
    kit.plan("tests:a")
    check()
    [held] = kit.calls("part")[0]["held"]
    assert "memory_mib" not in held and "expect_mib" not in held


def test_a_gate_that_lists_no_parts_has_them_run_by_the_first_one_owed(build, kit):
    kit.plan("static:tags", "tests:a", count=True)
    assert check().passed
    assert kit.ran() == ["next", "next", "check"] or kit.ran() == [
        "next", "next", "next", "check"]


def test_a_run_recorded_at_the_tip_runs_no_part(build, kit):
    assert check().passed
    kit.plan("tests:a")
    assert isinstance(check(), checking.NotRun)
    assert kit.ran() == ["check"]


def test_a_plain_check_is_still_refused_and_names_the_command_that_runs_the_parts(build, kit):
    kit.plan("tests:a")
    with pytest.raises(Refused) as caught:
        check(if_due=False)
    assert caught.value.unmet[0].fix.endswith(
        f"; moxi rounds check {ROUND} B1 --if-due runs the owed parts first")
    assert kit.ran() == []


# -- what waits for the verdict --------------------------------------------------------------

OWED = ("static:tags", "tests:a", "lint", "tests:b")


def test_only_the_early_parts_run_until_the_verdict_counts(build, kit, git_repo):
    path, tree, _made = build
    kit.configure(WAITS)
    kit.plan(*OWED)

    done = check()

    assert (done.exit_code, done.commit) == (0, tree.rev())
    assert done.lines == (
        f"{ROUND} B1 at {tree.rev()[:12]}: 2 early parts passed; the other parts and the "
        "check wait for a publishable verdict at this tip",)
    assert kit.ran() == ["static:tags", "lint"]
    assert events(path, "check.ran") == []

    verdict(build, git_repo)
    assert check().passed
    assert kit.ran() == ["static:tags", "lint", "tests:a", "tests:b", "check"]


@pytest.mark.parametrize("counts", [False, True])
def test_an_early_run_never_runs_a_heavy_part_or_the_check(build, kit, git_repo, counts):
    kit.configure(WAITS)
    kit.plan(*OWED)
    if counts:
        verdict(build, git_repo)
    done = check(early=True)
    assert done.exit_code == 0 and "2 early parts passed" in done.lines[0]
    assert ("wait for a publishable verdict" in done.lines[0]) is not counts
    assert kit.ran() == ["static:tags", "lint"]


@pytest.mark.parametrize("parts, expected, line", [
    (OWED, ["static:tags", "lint"], "2 early parts passed"),
    (("tests:a",), [], "0 early parts passed (none owed)"),
])
def test_an_early_run_plans_parts_for_a_build_checked_in_the_cloud(
        build, kit, parts, expected, line):
    path, tree, _made = build
    kit.configure(WAITS, f"scoped = {json.dumps(kit.words('check'))}",
                  after='land = "queue"\ncheck_by = "cloud"\n')
    kit.plan(*parts)

    done = check(early=True)

    assert (done.exit_code, done.commit) == (0, tree.rev())
    assert line in done.lines[0]
    assert kit.ran() == expected
    assert [one["part"] for one in events(path, prechecking.RAN)] == expected
    assert events(path, "check.ran") == []
    assert no_places()


def test_an_early_run_of_a_project_that_holds_nothing_runs_nothing(build, kit):
    kit.configure('precheck_before_verdict = ["static:*"]')
    kit.plan(*OWED)
    done = check(early=True)
    assert done.exit_code == 0 and "wait_for_verdict" in done.lines[0]
    assert kit.calls() == []


@pytest.mark.parametrize("given", [{"if_due": False}, {"step": "shots"}])
def test_early_is_a_part_of_if_due_alone(build, given):
    with pytest.raises(BadArgument, match="--early"):
        check(early=True, **given)


def test_a_verdict_that_sends_the_build_back_holds_the_rest_and_exits_0(build, kit,
                                                                       git_repo):
    """The findings it left open hold a check, but not this run's answer."""
    kit.configure(WAITS)
    kit.plan("tests:a")
    verdict(build, git_repo, "fold-first", [
        {"id": "L" + "1", "severity": "major", "state": "open", "text": "a fault"}])
    done = check()
    assert done.exit_code == 0 and "0 early parts passed" in done.lines[0]
    assert kit.calls() == []


def test_findings_that_wait_refuse_before_any_part_where_no_verdict_is_waited_for(
        build, kit, git_repo):
    kit.plan("tests:a")
    verdict(build, git_repo, findings=[
        {"id": "L" + "1", "severity": "minor", "state": "open", "text": "a name"}])
    with pytest.raises(Refused, match="a name"):
        check()
    assert kit.calls() == []


def test_none_is_early_where_the_gate_lists_no_parts(build, kit):
    kit.configure(WAITS)
    kit.plan(*OWED, count=True)
    done = check()
    assert done.exit_code == 0 and "0 early parts passed" in done.lines[0]
    assert kit.calls() == []


@pytest.mark.parametrize("why", ["no pre-check", "skipped", "before precheck_from"])
def test_a_build_whose_pre_check_does_not_run_still_waits_for_its_verdict(
        build, kit, git_repo, why, monkeypatch):
    if why == "no pre-check":
        kit.configure("wait_for_verdict = true", gated=False)
    else:
        kit.configure(WAITS)
        kit.plan(*OWED)
    if why == "skipped":
        monkeypatch.setattr(skips, "precheck_skipped",
                            lambda state, stage: type("Skip", (), {"record": "S1"}))
    if why == "before precheck_from":
        monkeypatch.setattr(prechecking, "applies", lambda *given: False)
    done = check()
    assert done.exit_code == 0 and "0 early parts passed" in done.lines[0]
    assert kit.calls() == []
    verdict(build, git_repo)
    assert check().passed and kit.ran() == ["check"]


def test_a_build_checked_by_ci_waits_for_its_verdict_and_runs_no_part(build, kit,
                                                                     monkeypatch):
    kit.configure(WAITS)
    kit.plan(*OWED)
    monkeypatch.setattr(checking, "checked_elsewhere", lambda settings, repo: True)
    done = check()
    assert done.exit_code == 0 and "0 early parts passed" in done.lines[0]
    assert kit.calls() == []


# -- how a part ends ------------------------------------------------------------------------

def test_a_part_that_fails_ends_it_with_the_parts_lines(build, kit, capsys):
    path, _tree, made = build
    kit.plan("static:tags", "tests:a", "tests:b", does={"tests:a": ["fail"]})

    assert main(["check", ROUND, "B1", "--if-due", "--as", "coder"]) == 1

    out = capsys.readouterr().out
    assert "the line of tests:a" in out and "pre-check part tests:a failed" in out
    assert f"output: {made.scratch / 'precheck-2.log'}" in out
    assert kit.ran() == ["static:tags", "tests:a"]
    assert events(path, "check.ran") == [] and no_places()


def test_a_part_that_was_cut_is_run_again_as_the_project_splits_it(build, kit):
    kit.plan("tests:a", "tests:b", does={"tests:a": ["cut"]})
    assert check().passed
    assert kit.ran() == ["tests:a", "tests:a:1/2", "tests:a:2/2", "tests:b", "check"]


def test_a_detached_part_keeps_its_place_until_it_ends(build, kit, slept):
    path, _tree, _made = build
    kit.plan("tests:a", "tests:b", does={"tests:a": ["detach"],
                                         "wait": ["runs", "runs", "pass"]})
    assert check().passed
    assert kit.ran() == ["tests:a", "wait", "wait", "wait", "tests:b", "check"]
    assert slept == [30.0, 30.0]
    for call in kit.calls()[1:4]:
        [held] = call["held"]
        assert held["part"] == "tests:a" and call["tag"] != held["run_tag"]
    [started] = events(path, prechecking.STARTED)
    assert events(path, prechecking.RAN)[0]["run"] == started["run"]


def test_a_detached_part_that_never_ends_is_given_up_at_the_checks_limit(build, kit, slept):
    kit.configure("timeout_s = 90")
    kit.plan("tests:a", does={"tests:a": ["detach"], "wait": ["runs"] * 9})
    done = check()
    assert done.exit_code == 1 and "still runs detached after 90 s" in done.lines[-1]
    assert slept == [30.0] * 3 and "check" not in kit.ran() and no_places()


def test_a_part_already_running_at_this_tip_is_waited_on(build, kit, slept):
    """An earlier run was ended and left its part running."""
    kit.plan("tests:a", "tests:b", does={"tests:a": ["detach", "pass"],
                                         "tests:b": ["busy", "pass"],
                                         "wait": ["runs", "pass"]})
    assert main(["precheck", ROUND, "B1", "--part", "tests:a", "--as", "coder"]) == 3
    kit.plan("tests:b", "tests:a", does={"tests:b": ["busy", "pass"],
                                         "wait": ["runs", "pass"]})
    assert check().passed
    assert kit.ran()[1:] == ["tests:b", "wait", "wait", "tests:b", "check"]


def test_a_part_that_cannot_run_ends_it_with_exit_2_and_its_last_word(build, kit):
    kit.plan("tests:a", does={"tests:a": ["busy"]})
    done = check()
    assert done.exit_code == 2
    assert "could not run: another part is running here" in done.lines[0]
    assert kit.ran() == ["tests:a"]


def locked() -> errors.Locked:
    return errors.Locked(Path("a-round.lock"), 4242, 30.0)


def test_a_locked_round_lets_the_place_go_and_tries_the_part_again(build, kit, monkeypatch):
    kit.plan("tests:a")
    real, tries, free = prechecking.precheck, [], []

    def precheck(*given, **options):
        tries.append(options["part"])
        if len(tries) == 1:
            raise locked()
        return real(*given, **options)

    monkeypatch.setattr(prechecking, "precheck", precheck)
    monkeypatch.setattr(precheck_owed, "_sleep",
                        lambda seconds: free.append((seconds, no_places())))
    assert check().passed
    assert tries == ["tests:a", "tests:a"] and free == [(60.0, True)]


def test_a_round_that_stays_locked_is_given_up(build, kit, monkeypatch, slept):
    kit.plan("tests:a")

    def precheck(*_given, **_options):
        raise locked()

    monkeypatch.setattr(prechecking, "precheck", precheck)
    with pytest.raises(errors.Locked):
        check()
    assert len(slept) < precheck_owed.MOST_RUNS and set(slept) == {60.0}


@pytest.mark.parametrize("given", [{}, {"wait": False}, {"early": True}],
                         ids=["waits", "no wait", "early"])
@pytest.mark.parametrize("setting", ["nothing set", "a part owed"])
def test_a_round_locked_before_a_part_is_owed_is_refused_after_one_wait(
        build, kit, holder, slept, setting, given):
    kit.configure(gated=setting == "a part owed")
    kit.plan("tests:a")
    path = write.round_lock("proj-a", "a-round")
    path.parent.mkdir(parents=True, exist_ok=True)
    holder(path)
    with pytest.raises(errors.Locked):
        check(wait_s=0.1, **given)
    assert slept == [] and kit.calls() == []


def test_a_gate_that_owes_nothing_leaves_a_locked_round_to_the_check(build, kit, monkeypatch,
                                                                      slept):
    kit.plan()
    real, looks = write.look, []

    def look(*given, **options):
        looks.append(1)
        if len(looks) > 2:
            raise locked()
        return real(*given, **options)

    monkeypatch.setattr(write, "look", look)
    with pytest.raises(errors.Locked):
        check()
    assert slept == []


def test_with_no_wait_a_locked_round_is_not_tried_again_for_an_owed_part(build, kit,
                                                                          monkeypatch, slept):
    kit.plan("tests:a")
    monkeypatch.setattr(prechecking, "precheck",
                        lambda *_given, **_options: (_ for _ in ()).throw(locked()))
    with pytest.raises(errors.Locked):
        check(wait=False)
    assert slept == [] and no_places()


def test_a_tip_that_moves_between_parts_ends_it(build, kit, monkeypatch):
    _path, tree, _made = build
    kit.plan("tests:a", "tests:b")
    real = prechecking.precheck

    def precheck(*given, **options):
        done = real(*given, **options)
        tree.commit("more.txt", "more work")
        return done

    monkeypatch.setattr(prechecking, "precheck", precheck)
    with pytest.raises(Refused, match="moved from"):
        check()
    assert kit.ran() == ["tests:a"] and no_places()


def test_a_worktree_with_changes_is_refused_before_any_part(build, kit):
    _path, tree, _made = build
    kit.plan("tests:a")
    (tree.root / "left.txt").write_text("left", encoding="utf-8")
    with pytest.raises(Refused):
        check()
    assert kit.calls() == []


def test_a_build_still_owed_after_the_most_runs_ends_it(build, kit, monkeypatch):
    monkeypatch.setattr(precheck_owed, "MOST_RUNS", 3)
    kit.plan("tests:a", forever=True)
    done = check()
    assert done.exit_code == 1 and done.lines[0].endswith("still owed after 3 runs")
    assert kit.ran() == ["tests:a"] * 3


# -- the line -------------------------------------------------------------------------------

def test_with_no_wait_a_held_line_refuses_the_first_part(build, kit, holder):
    holder(checking.lock_file())
    kit.plan("tests:a")
    with pytest.raises(Refused, match="another check holds or waits"):
        check(wait=False)
    assert kit.calls() == []


def test_a_raise_made_by_another_process_while_a_part_runs_reaches_the_rest(build, kit):
    kit.plan("tests:a", "tests:b", "tests:c", does={"tests:b": [f"raise {ROUND}"]})
    assert check().passed
    given = [call["held"][0].get("priority") for call in kit.calls()]
    assert given == [None, None, 1, 1]
    assert kit.calls("check")[0]["held"][0]["priority_by"] == "lead"


def test_line_first_says_a_raise_waits_for_the_next_ticket_of_a_part_that_runs(fenced,
                                                                              capsys):
    fields = dict(check_line.me(), round=ROUND, stage="B1", step="precheck")
    with check_line.slot(checking.lock_file(), fields) as taken:
        assert main(["line", "--first", ROUND, "B1", "--as", "lead"]) == 0
    assert capsys.readouterr().out == (
        f"raised {ROUND} B1, which holds place 1: its next ticket takes priority 1 "
        "(by lead)\n")
    assert taken.left["priority"] == 1


@pytest.mark.parametrize(("words", "configured"), [
    (["precheck", ROUND, "B1"], ()),
    (["precheck", ROUND, "B1", "--part", "lint"], ()),
    (["check", ROUND, "B1", "--if-due", "--early"], (WAITS,)),
    (["check", ROUND, "B1", "--if-due"], (WAITS,)),
    (["check", ROUND, "B1", "--if-due", "--no-wait"], ())],
    ids=["plain precheck", "precheck of a part", "early", "verdict waited for", "no wait"])
def test_a_raise_that_no_later_ticket_would_take_is_refused(build, kit, words, configured):
    kit.configure(*configured)
    kit.plan("lint", does={"lint": [f"raise {ROUND}"]})
    assert main([*words, "--as", "coder"]) == 0
    said = (kit.home / "raises.txt").read_text(encoding="utf-8")
    assert (f"no live ticket for {ROUND} B1: it holds place 1, and its command takes no "
            "ticket after that") in said
    assert "exit 2" in said and "takes priority" not in said


def test_a_raise_during_an_early_run_is_taken_while_another_part_follows(build, kit):
    kit.configure(WAITS)
    kit.plan("static:tags", "lint", does={"static:tags": [f"raise {ROUND}"],
                                         "lint": [f"raise {ROUND}"]})
    assert main(["check", ROUND, "B1", "--if-due", "--early", "--as", "coder"]) == 0
    said = (kit.home / "raises.txt").read_text(encoding="utf-8")
    assert said.count("its next ticket takes priority 1 (by lead)") == 1
    assert said.count("no live ticket") == 1
    assert [call["held"][0].get("priority") for call in kit.calls("part")] == [None, 1]


def test_a_raise_made_while_a_part_waits_reaches_the_rest(build, kit, holder, monkeypatch):
    monkeypatch.setattr(check_line, "LINE_POLL_S", 0.01)
    kit.plan("tests:a", "tests:b")
    other = holder(checking.lock_file())
    raised = []

    def say(line):
        if line.startswith("waiting") and not raised:
            raised.append(main(["line", "--first", ROUND, "B1", "--as", "lead"]))
            other.stdin.close()

    assert check(say=say).passed and raised == [0]
    assert [call["held"][0].get("priority") for call in kit.calls()] == [1, 1, 1]


def test_first_puts_every_ticket_of_the_run_ahead(build, kit):
    check_line.take(checking.lock_file(), dict(
        check_line.me(), round="proj-a/other", stage="B1", step="check", priority=3))
    kit.plan("tests:a")
    assert main(["check", ROUND, "B1", "--if-due", "--first", "--as", "lead"]) == 0
    for call in kit.calls():
        [held] = call["held"]
        assert (held["priority"], held["priority_by"]) == (4, "lead")
        assert "first" not in held and call["tickets"] == 1


def test_first_puts_a_plain_check_ahead_too(build, kit):
    check_line.take(checking.lock_file(), dict(
        check_line.me(), round="proj-a/other", stage="B1", step="check"))
    assert check(if_due=False, first=True).passed
    assert kit.calls("check")[0]["held"][0]["priority"] == 1


def test_a_run_keeps_the_place_in_line_its_first_ticket_had(build, kit):
    kit.plan("tests:a", "tests:b")
    check()
    given = [call["held"][0].get("line_n") for call in kit.calls()]
    assert given[0] == given[1] and given[0] >= 1


# -- an update of the install ----------------------------------------------------------------

def one_part(**given):
    return precheck_owed.one_part(ROUND, "B1", by="coder", **given)


#: The two commands that run a part.
RUNS_A_PART = pytest.mark.parametrize("run", [check, one_part], ids=["if-due", "precheck"])


def goes_first(update, run, **given) -> None:  # noqa: F811 -- the fixture's value
    """`run()` waits for `update` with nothing held and starts again."""
    with pytest.raises(quiet.Restarted) as raised:
        run(**given)
    assert raised.value.code == update.code and update.was_met()


@RUNS_A_PART
@pytest.mark.parametrize("comes", ["before", "in the line", "with the place"])
def test_a_part_lets_an_update_in_wherever_it_comes(build, kit, holder, update, monkeypatch,
                                                    run, comes):
    path, _tree, _made = build
    kit.plan("tests:a")

    def say(line: str) -> None:
        if comes == "in the line" and line.startswith(LINE):
            assert quiet.live_tickets() == []
            update.start()

    if comes == "before":
        update.start()
    elif comes == "in the line":
        update.locks = []
        holder(checking.lock_file())
    else:
        comes_with_the_place(monkeypatch, update)
    goes_first(update, run, say=say)
    assert kit.ran() == [] and events(path, prechecking.RAN) == []


@RUNS_A_PART
def test_a_part_holds_a_ticket_from_its_place_to_its_record_and_none_after(
        build, kit, monkeypatch, run):
    path, _tree, _made = build
    kit.plan("tests:a", "tests:b")
    seen: list[tuple] = []
    enter, remove = quiet.Gate.enter, quiet.remove

    def entered(gate) -> None:
        # The place is held, and no ticket of the last part's stands.
        seen.append(("enter", check_line.holder(checking.lock_file()) is not None,
                     len(quiet.live_tickets()), len(events(path, prechecking.RAN))))
        enter(gate)

    def removed(at) -> None:
        seen.append(("leave", len(events(path, prechecking.RAN)),
                     len(events(path, "check.ran"))))
        remove(at)

    monkeypatch.setattr(quiet.Gate, "enter", entered)
    monkeypatch.setattr(quiet, "remove", removed)
    run()
    parts = [("enter", True, 0, 0), ("leave", 1, 0)]
    if run is check:
        parts += [("enter", True, 0, 1), ("leave", 2, 0), ("enter", True, 0, 2), ("leave", 2, 1)]
    assert seen == parts and quiet.live_tickets() == []


def test_an_update_between_two_parts_goes_first_and_the_first_part_stays_on_record(
        build, kit, update):
    path, _tree, _made = build
    kit.plan("tests:a", "tests:b")
    goes_first(update, check, say=lambda line: (
        update.start() if line == "tests:a: let check lock 1 go" else None))
    assert kit.ran() == ["tests:a"] and len(events(path, prechecking.RAN)) == 1
    assert check().passed and kit.ran() == ["tests:a", "tests:b", "check"]


def test_an_update_after_the_last_part_goes_before_the_check(build, kit, update):
    path, _tree, _made = build
    kit.plan("tests:a")
    goes_first(update, check, say=lambda line: (
        update.start() if line == "tests:a: let check lock 1 go" else None))
    assert kit.ran() == ["tests:a"] and events(path, "check.ran") == []


def test_an_update_while_a_part_waits_for_a_locked_round_goes_first(build, kit, update,
                                                                    monkeypatch):
    kit.plan("tests:a")

    def precheck(*_given, **_options):
        raise locked()

    def sleep(_seconds) -> None:
        assert quiet.live_tickets() == [] and no_places()
        update.start()

    monkeypatch.setattr(prechecking, "precheck", precheck)
    monkeypatch.setattr(precheck_owed, "_sleep", sleep)
    goes_first(update, check)
    assert kit.ran() == []


def test_a_detached_part_that_is_waited_on_keeps_its_ticket_until_its_result(
        build, kit, monkeypatch):
    path, _tree, _made = build
    kit.plan("tests:a", does={"tests:a": ["detach"], "wait": ["runs", "pass"]})
    seen: list[tuple[int, int]] = []
    monkeypatch.setattr(precheck_owed, "_sleep", lambda _seconds: seen.append(
        (len(quiet.live_tickets()), len(events(path, prechecking.RAN)))))
    assert check().passed
    assert seen == [(1, 0)] and quiet.live_tickets() == []


def test_a_part_a_precheck_leaves_running_holds_no_ticket(build, kit):
    kit.plan("tests:a", does={"tests:a": ["detach"]})
    assert one_part().exit_code == prechecking.DETACHED
    assert quiet.live_tickets() == [] and quiet.ticket_name() is None


@pytest.mark.parametrize("pending", [False, True])
def test_a_precheck_inside_a_held_place_has_a_ticket_of_its_own(build, kit, update,
                                                                monkeypatch, pending):
    path, _tree, _made = build
    kit.plan("tests:a")
    seen: list[tuple[int, int]] = []
    remove = quiet.remove
    with check_line.slot(checking.lock_file(), {**check_line.me(), "step": "hold",
                                                "name": "mine", "repo": "proj-a"}) as taken:
        monkeypatch.setenv(proc.RUN_TAG_ENV, taken.tag)
        if pending:
            update.start()
            with pytest.raises(quiet.Restarted):
                one_part()
            # The place is its caller's, so it stands; a ticket of the gate doesn't.
            assert [step for step, _held in update.held] == update.steps
            assert [held["tickets"] for _step, held in update.held] == [[], []]
            assert kit.ran() == []
            return
        monkeypatch.setattr(quiet, "remove", lambda at: (seen.append(
            (len(quiet.live_tickets()), len(events(path, prechecking.RAN)))), remove(at)))
        assert one_part().exit_code == prechecking.PASSED
    assert seen == [(1, 1)] and quiet.live_tickets() == []


# -- the launcher's command count -----------------------------------------------------------

LINE = "waiting for the machine's check lock"


def test_a_part_leaves_the_queue_s_count_as_it_waits_and_is_back_before_it_runs(
        build, kit, holder, fake, monkeypatch):
    kit.plan("tests:a", "tests:b")
    fake.on_leave = holder(checking.lock_file()).stdin.close
    fake.rejoins = ["wait", "rejoined"]
    run = prechecking.precheck

    def precheck(*given, **options):
        fake.calls.append(options["part"])
        return run(*given, **options)

    monkeypatch.setattr(prechecking, "precheck", precheck)
    assert check().passed
    # What finds its place free at once asks nothing.
    assert fake.calls == ["leave", "rejoin:True", "rejoin:True", "tests:a", "tests:b"]


def test_a_part_with_its_place_in_hand_lets_an_update_in_as_the_queue_holds_it_back(
        build, kit, holder, fake, update):
    kit.plan("tests:a")
    fake.on_leave = holder(checking.lock_file()).stdin.close
    fake.rejoins = ["wait"]
    goes_first(update, check, say=lambda line: (
        update.start() if "waits to rejoin" in line else None))
    assert fake.calls == ["leave", "rejoin:True", "end"] and kit.ran() == []


@pytest.mark.parametrize(("options", "asked"), [({}, ["leave", "end"]), ({"lane": "far"}, [])],
                         ids=["here", "named lane"])
def test_a_part_whose_wait_is_ended_leaves_no_mark_and_with_a_named_lane_asks_nothing(
        build, kit, holder, fake, options, asked):
    kit.plan("tests:a")
    holder(checking.lock_file())

    def say(line: str) -> None:
        if line.startswith(LINE):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        check(say=say, **options)
    assert fake.calls == asked and kit.ran() == []


# -- a plain precheck -----------------------------------------------------------------------

def test_a_plain_precheck_holds_one_place_for_its_run(build, kit):
    kit.configure("precheck_workers = 2")
    kit.plan("tests:a", does={"tests:a": ["detach"]})
    assert main(["precheck", ROUND, "B1", "--as", "coder"]) == 3
    [call] = kit.calls()
    [held] = call["held"]
    assert (held["step"], held["workers"], held["run_tag"]) == ("precheck", 2, call["tag"])
    assert "part" not in held and no_places()
    assert not check_line.peaks_file(checking.lock_file(),
                                     check_line.system_measure()).exists()


def test_wait_reads_a_detached_part_without_a_place(build, kit, holder):
    kit.plan("tests:a", does={"tests:a": ["detach"]})
    main(["precheck", ROUND, "B1", "--as", "coder"])
    holder(checking.lock_file())
    assert main(["precheck", ROUND, "B1", "--wait", "--as", "coder"]) == 0
    assert kit.calls()[-1]["held"] == []


def test_a_precheck_that_is_refused_waits_for_no_place(build, kit, holder):
    _path, tree, _made = build
    (tree.root / "left.txt").write_text("left", encoding="utf-8")
    holder(checking.lock_file())
    started = time.monotonic()
    assert main(["precheck", ROUND, "B1", "--as", "coder"]) == 3
    assert time.monotonic() - started < 30


def test_a_precheck_inside_a_held_place_takes_no_second_one(build, kit, monkeypatch):
    kit.plan("tests:a")
    with check_line.slot(checking.lock_file(), {**check_line.me(), "step": "hold",
                                                "name": "mine", "repo": "proj-a"}) as taken:
        monkeypatch.setenv(proc.RUN_TAG_ENV, taken.tag)
        assert main(["precheck", ROUND, "B1", "--as", "coder"]) == 0
    [held] = kit.calls()[0]["held"]
    assert held["name"] == "mine"


@pytest.mark.parametrize("limits", ["at_once = 1", "by_memory = true\nneed_mib = 1"],
                         ids=["one place", "by memory"])
@pytest.mark.parametrize("step", ["hold", "check"])
@pytest.mark.parametrize(("given", "parts"), [
    ([], ()), (["--if-due"], ("tests:a",)), (["--if-due"], ()),
    (["--if-due", "--no-wait"], ("tests:a",)), (["--if-due", "--early"], ("lint",))],
    ids=["check", "parts owed", "nothing owed", "no wait", "early"])
def test_a_check_inside_a_held_place_is_refused_at_once(build, kit, monkeypatch, capsys,
                                                        given, parts, step, limits):
    kit.configure(WAITS if "--early" in given else "timeout_s = 60",
                  after=f"[check_lock]\n{limits}\n")
    kit.plan(*parts)
    monkeypatch.setattr(check_line, "take", lambda *_given: pytest.fail("took a ticket"))
    path = checking.lock_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    mine = {**check_line.me(), "step": step, "name": "mine", "repo": "proj-a"}
    with check_line.slot(path, mine, wait=False) as taken:
        monkeypatch.setenv(proc.RUN_TAG_ENV, taken.tag)
        assert main(["check", ROUND, "B1", *given, "--as", "coder"]) == 3
        assert len(list(path.parent.glob("check*.holder.json"))) == 1
    said = capsys.readouterr().err
    assert "inside a place of the machine's check line already" in said
    assert f"run it outside that place: moxi rounds check {ROUND} B1" in said
    assert kit.calls() == []


def test_a_hold_whose_command_is_a_check_ends_without_waiting_for_itself(build, kit,
                                                                           tmp_path):
    kit.plan("tests:a")
    said = tmp_path / "said.txt"
    words = ["check", ROUND, "B1", "--if-due", "--as", "coder"]
    command = (sys.executable, "-c",
               "import sys; from moxi_rounds.cli import main; "
               "sys.stderr = open(sys.argv[1], 'w', encoding='utf-8'); "
               "sys.exit(main(sys.argv[2:]))", str(said), *words)
    started = time.monotonic()
    assert line_hold(kit, command=command) == 3
    assert time.monotonic() - started < 60
    assert "run it outside that place" in said.read_text(encoding="utf-8")
    assert kit.calls() == [] and no_places()
    assert main(words) == 0 and kit.ran() == ["tests:a", "check"]


def test_a_check_inside_a_place_that_has_run_already_says_so(build, kit, monkeypatch):
    check(if_due=False)
    with check_line.slot(checking.lock_file(), {**check_line.me(), "step": "hold",
                                                "name": "mine", "repo": "proj-a"}) as taken:
        monkeypatch.setenv(proc.RUN_TAG_ENV, taken.tag)
        assert main(["check", ROUND, "B1", "--if-due", "--as", "coder"]) == 0


def test_the_help_says_what_each_command_holds(capsys):
    for verb, words in (("precheck", "waits for one place"), ("check", "--early")):
        assert main([verb, "--help"]) == 0
        assert words in re.sub(r"\s+", " ", capsys.readouterr().out)


# -- a command held in a place by hand --------------------------------------------------------

def line_hold(kit, *options: str, command: tuple[str, ...] | None = None) -> int:
    """`line --hold proj-a --name mine`, its command the fake check unless given."""
    command = command or tuple(shlex.split(kit.words("check", ROUND, "B9", "--first")))
    return main(["line", "--hold", "proj-a", "--name", "mine", *options, "--", *command])


@pytest.mark.parametrize(("words", "says"), [
    (["--first", "--hold", "proj-a", "--name", "mine", "--", "true"], "not allowed with"),
    ([ROUND, "B1"], "required"),
    (["--first"], "--first needs the round and the stage"),
    (["--first", ROUND], "--first needs the round and the stage"),
    (["--first", ROUND, "B1", "--name", "mine"], "--name goes with --hold"),
    (["--first", ROUND, "B1", "--workers", "2"], "--workers goes with --hold"),
    (["--first", ROUND, "B1", "--wait-s", "0"], "--wait-s goes with --hold"),
    (["--first", ROUND, "B1", "--", "true"], "a command after -- goes with --hold"),
    (["--hold", "proj-a", "--name", "mine", ROUND, "B1", "--", "true"], "names no round"),
    (["--hold", "proj-a", "--name", "mine", "--as", "me", "--", "true"], "--as has nothing"),
    (["--hold", "proj-a", "--", "true"], "needs a name"),
    (["--hold", "proj-a", "--name", " ", "--", "true"], "needs a name"),
    (["--hold", "proj-a", "--name", "mine"], "no command"),
    (["--hold", "proj-a", "--name", "mine", "--"], "no command"),
    (["--hold", "proj-a", "--name", "mine", "--workers", "0", "--", "true"], "no number"),
    (["--hold", "proj-a", "--name", "mine", "--wait-s", "-1", "--", "true"], "no time"),
])
def test_line_takes_one_action_and_only_its_own_words(fenced, capsys, words, says):
    assert main(["line", *words]) == 2
    assert says in capsys.readouterr().err
    assert no_places()


def test_a_held_command_runs_in_one_place_that_names_it(kit):
    kit.configure("memory_mib = 700")
    assert line_hold(kit, "--workers", "3") == 0
    [call] = kit.calls()
    [held] = call["held"]
    assert (held["step"], held["repo"], held["name"]) == ("hold", "proj-a", "mine")
    assert (held["workers"], held["memory_mib"], held["run_tag"]) == (3, 700, call["tag"])
    assert check_line.Held(1, held).name == "hold mine"
    assert not {"stage", "first", "output"} & set(held)
    assert (call["part"], call["rest"]) == (ROUND, ["B9", "--first"])
    assert call["tickets"] == 0 and no_places()


def test_a_held_command_starts_beside_a_whole_check(kit, holder):
    kit.configure(after="[check_lock]\nat_once = 2\nneed_mib = 1\n")
    path = checking.lock_file()
    other = holder(path)
    check_line.write_holder(path, dict(
        pid=other.own_pid, created=proc.identity(other.own_pid).started, round=ROUND,
        stage="B1", step="check", repo="proj-a", check_lock=1, memory_mib=1))
    assert line_hold(kit, "--wait-s", "0") == 0
    held = {one["check_lock"]: one for one in kit.calls()[0]["held"]}
    assert (held[2]["step"], held[2]["memory_mib"], held[2]["workers"]) == ("hold", 1, 1)
    assert held[2]["expect_mib"] == 1


def test_a_held_commands_output_and_exit_code_are_the_commands(kit, capfd):
    code = line_hold(kit, command=(sys.executable, "-c", "print('said'); raise SystemExit(7)"))
    assert code == 7
    assert capfd.readouterr().out.split() == ["said"]


def test_a_hold_not_given_a_place_in_time_runs_nothing(kit, holder, capsys):
    holder(checking.lock_file())
    assert line_hold(kit, "--wait-s", "0") == 3
    assert "still busy after" in capsys.readouterr().err
    assert kit.calls() == [] and check_line.tickets(checking.lock_file()) == []


def test_a_hold_inside_a_held_place_runs_at_once_with_no_ticket(kit, monkeypatch):
    with check_line.slot(checking.lock_file(), {**check_line.me(), "step": "precheck",
                                                "repo": "proj-a", "part": "lint"}) as taken:
        monkeypatch.setenv(proc.RUN_TAG_ENV, taken.tag)
        assert line_hold(kit, "--wait-s", "0") == 0
        assert check_line.holder(taken.path)["part"] == "lint"
    [call] = kit.calls()
    [held] = call["held"]
    assert (held["step"], call["tickets"], call["tag"]) == ("precheck", 0, taken.tag)


@pytest.mark.parametrize("inside", [False, True], ids=["in its own place", "inside one"])
def test_a_held_command_past_the_checks_time_limit_is_ended(kit, monkeypatch, capsys, inside):
    kit.configure("timeout_s = 1")
    if inside:
        monkeypatch.setattr(check_line, "inside", lambda _path: True)
    started = time.monotonic()
    assert line_hold(kit, command=(sys.executable, "-c", "import time; time.sleep(300)")) == 1
    assert time.monotonic() - started < 60
    assert "ran past its limit of 1 s and was ended" in capsys.readouterr().err
    assert no_places()


def test_a_held_command_that_cannot_start_is_an_error(kit, capsys):
    assert line_hold(kit, command=("no-such-command-here",)) == 1
    assert "could not be started" in capsys.readouterr().err
    assert no_places()


#: A process that holds, as one started from a terminal: a test run started in the
#: background may ignore SIGINT, and what it starts would too.
HOLDS = ("import signal, sys; signal.signal(signal.SIGINT, signal.default_int_handler); "
         "from moxi_rounds.cli import main; sys.exit(main(sys.argv[1:]))")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends a process with no signal")
@pytest.mark.parametrize("name", ["SIGTERM", "SIGINT", "SIGHUP"])
def test_a_hold_sent_a_signal_ends_its_command_and_lets_the_place_go(kit, tmp_path, name):
    number = getattr(signal, name)
    started = tmp_path / "started"
    command = ("import os, sys, time; from pathlib import Path; "
               "own = Path(sys.argv[1]); part = own.with_suffix('.part'); "
               "part.write_text(str(os.getpid())); part.rename(own); time.sleep(300)")
    with subprocess.Popen([sys.executable, "-c", HOLDS, "line", "--hold", "proj-a", "--name",
                           "mine", "--", sys.executable, "-c", command, str(started)]) as run:
        try:
            until = time.monotonic() + 60
            while not started.exists() and time.monotonic() < until:
                time.sleep(0.02)
            ran = proc.identity(int(started.read_text(encoding="utf-8")))
            run.send_signal(number)
            assert run.wait(timeout=60) == 128 + number
        finally:
            if run.poll() is None:
                run.kill()
    assert not proc.alive(ran) and no_places()


#: `HOLDS`, sent the signal `argv[1]` in the moment between its command's start and the
#: record that names it; the command's pid and start time go to the file `argv[2]`.
SIGNALLED_AT_START = textwrap.dedent("""
    import json, os, signal, subprocess, sys
    from pathlib import Path
    from moxi import proc
    from moxi_rounds.cli import main
    signal.signal(signal.SIGINT, signal.default_int_handler)
    number, told = int(sys.argv[1]), Path(sys.argv[2])

    class Popen(subprocess.Popen):
        def __init__(self, argv, *given, **options):
            super().__init__(argv, *given, **options)
            if argv[-1] == "the held command":
                first = proc.identity(self.pid)
                told.write_text(json.dumps([first.pid, first.started]), encoding="utf-8")
                os.kill(os.getpid(), number)

    subprocess.Popen = Popen
    sys.exit(main(sys.argv[3:]))
""")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends a process with no signal")
@pytest.mark.parametrize("inside", [False, True], ids=["in its own place", "inside one"])
@pytest.mark.parametrize("name", ["SIGTERM", "SIGINT", "SIGHUP"])
def test_a_signal_before_the_command_is_recorded_ends_the_command_too(kit, tmp_path, name,
                                                                       inside):
    number, told = getattr(signal, name), tmp_path / "told.json"
    argv = [sys.executable, "-c", SIGNALLED_AT_START, str(int(number)), str(told), "line",
            "--hold", "proj-a", "--name", "mine", "--", sys.executable, "-c",
            "import time; time.sleep(300)", "the held command"]

    def run(**more):
        return subprocess.run(argv, timeout=60, env={**os.environ, **more}).returncode

    if inside:
        with check_line.slot(checking.lock_file(), {**check_line.me(), "step": "precheck",
                                                    "repo": "proj-a"}) as taken:
            assert run(**{proc.RUN_TAG_ENV: taken.tag}) == 128 + number
    else:
        assert run() == 128 + number
    pid, created = json.loads(told.read_text(encoding="utf-8"))
    assert not proc.alive(proc.ProcId(pid, created)) and no_places()


def test_a_signal_held_back_is_raised_once_when_let_go_and_a_later_one_never():
    signals = checking._Signals()
    signals.hold_back()
    signals.on_signal(signal.SIGTERM, None)
    signals.on_signal(signal.SIGINT, None)
    with pytest.raises(checking._Signalled) as caught:
        signals.let_go()
    signals.let_go()
    assert caught.value.signum == signal.SIGTERM


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends a process with no signal")
def test_a_waiting_hold_sent_a_signal_leaves_no_ticket(kit, holder):
    holder(checking.lock_file())
    with subprocess.Popen([sys.executable, "-c", HOLDS, "line", "--hold", "proj-a", "--name",
                           "mine", "--", sys.executable, "-c", "pass"]) as run:
        try:
            until = time.monotonic() + 60
            while (not check_line.tickets(checking.lock_file())
                   and time.monotonic() < until):
                time.sleep(0.02)
            run.send_signal(signal.SIGTERM)
            assert run.wait(timeout=60) == 128 + signal.SIGTERM
        finally:
            if run.poll() is None:
                run.kill()
    assert check_line.tickets(checking.lock_file()) == []


#: `HOLDS`, sent the signal `argv[1]` by itself as the `argv[2]`-th change to the check
#: line ends, at the line of `check_line.changing` that clears the mark of the thread
#: that holds the line's lock, before that line runs. `os.kill` runs the handler before it
#: returns, so the signal is raised right there.
SIGNALLED_AS_THE_LINE_IS_LET_GO = textwrap.dedent("""
    import linecache, os, signal, sys
    from moxi_rounds import check_line
    from moxi_rounds.cli import main
    signal.signal(signal.SIGINT, signal.default_int_handler)
    number, at = int(sys.argv[1]), int(sys.argv[2])
    ends = []

    def local(frame, event, _arg):
        if event == "line" and linecache.getline(
                frame.f_code.co_filename, frame.f_lineno).strip() == "_line_thread = None":
            ends.append(frame.f_lineno)
            if len(ends) == at:
                os.kill(os.getpid(), number)
        return local

    def tracer(frame, _event, _arg):
        code = frame.f_code
        return (local if code.co_name == "changing"
                and code.co_filename == check_line.__file__ else None)

    sys.settrace(tracer)
    sys.exit(main(sys.argv[3:]))
""")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends a process with no signal")
@pytest.mark.parametrize("at", [1, 2, 3], ids=["its ticket taken", "its first poll",
                                               "its second poll"])
def test_a_hold_signalled_as_the_lines_lock_is_let_go_leaves_no_ticket(kit, holder, at):
    holder(checking.lock_file())
    argv = [sys.executable, "-c", SIGNALLED_AS_THE_LINE_IS_LET_GO,
            str(int(signal.SIGTERM)), str(at), "line", "--hold", "proj-a", "--name", "mine",
            "--", sys.executable, "-c", "pass"]

    code = subprocess.run(argv, timeout=60, check=False).returncode

    assert code == 128 + signal.SIGTERM
    assert check_line.tickets(checking.lock_file()) == []
    assert not check_line.holder_file(checking.lock_file()).exists()
