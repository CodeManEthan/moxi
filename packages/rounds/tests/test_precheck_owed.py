"""`check --if-due`: the parts a build's pre-check owes run first, each in one place of the
machine's check line, then the check; what waits for a verdict; every way a part ends; and
the one place of a plain `precheck`. The gate, part, settings and check commands are fakes
of the test's own project; every lock is in the test's own state folder."""

from __future__ import annotations

import json
import re
import shlex
import sys
import textwrap
import time
from pathlib import Path

import pytest
from moxi import proc

from moxi_rounds import (check_line, checking, commissioning, errors, log, opening,
                         precheck_owed, prechecking, skips)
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
        from moxi_rounds import check_line
        check_line.prioritize(locks / "check.lock", does.split()[1], "B1", by="lead")
        does = "pass"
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
        assert (held["step"], held["part"], held["round"]) == (
            "precheck", call["part"], ROUND)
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
    with check_line.slot(checking.lock_file(), {
            **check_line.me(), "round": ROUND, "stage": "B1", "step": "precheck"}) as taken:
        assert main(["line", "--first", ROUND, "B1", "--as", "lead"]) == 0
    assert capsys.readouterr().out == (
        f"raised {ROUND} B1, which holds place 1: its next ticket takes priority 1 "
        "(by lead)\n")
    assert taken.left["priority"] == 1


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
    check_line.take(checking.lock_file(), {**check_line.me(), "round": "proj-a/other",
                                           "stage": "B1", "step": "check", "priority": 3})
    kit.plan("tests:a")
    assert main(["check", ROUND, "B1", "--if-due", "--first", "--as", "lead"]) == 0
    for call in kit.calls():
        [held] = call["held"]
        assert (held["priority"], held["priority_by"]) == (4, "lead")
        assert "first" not in held and call["tickets"] == 1


def test_first_puts_a_plain_check_ahead_too(build, kit):
    check_line.take(checking.lock_file(), {**check_line.me(), "round": "proj-a/other",
                                           "stage": "B1", "step": "check"})
    assert check(if_due=False, first=True).passed
    assert kit.calls("check")[0]["held"][0]["priority"] == 1


def test_a_run_keeps_the_place_in_line_its_first_ticket_had(build, kit):
    kit.plan("tests:a", "tests:b")
    check()
    given = [call["held"][0].get("line_n") for call in kit.calls()]
    assert given[0] == given[1] and given[0] >= 1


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


def test_the_help_says_what_each_command_holds(capsys):
    for verb, words in (("precheck", "waits for one place"), ("check", "--early")):
        assert main([verb, "--help"]) == 0
        assert words in re.sub(r"\s+", " ", capsys.readouterr().out)
