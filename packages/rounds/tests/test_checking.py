"""`check`'s pre-check gate: a run of the repo's check reads the settings, hands the
gate's command the parts rounds recorded at the tip under their fingerprint, and goes on
only when the command says the tip passed, before any place, lane or push; which builds
it applies to, the operator's skip, and the record of how the gate let a run go. With
`skip_passed`, the list of the build's line passes a run hands the gate and the check,
and how the merges since each pass read."""

from __future__ import annotations

import ast
import json
import shlex
import sys
import textwrap
from pathlib import Path

import pytest

from moxi_rounds import check_line, checking, gitreads, log, prechecking, ruling, trial
from moxi_rounds import state as states
from moxi_rounds.errors import Refused
from moxi_rounds.events import ENVELOPE

from test_check import PY, ROUND, build, ran, repo  # noqa: F401 -- fixtures

#: The gate's command: records what it was given, then answers as its plan says.
GATE = textwrap.dedent("""
    import json, os, sys, time
    plan = json.load(open(sys.argv[1], encoding="utf-8"))
    words = sys.argv[2:]
    record = {"argv": words, "cwd": os.getcwd(),
              "stdin": [json.loads(line) for line in sys.stdin if line.strip()],
              "passed_env": os.environ.get("MOXI_ROUNDS_PASSED"),
              "git": sorted(name for name in os.environ if name.startswith("GIT_"))}
    with open(plan["record"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\\n")
    time.sleep(plan.get("sleep_s", 0))
    if "raw" in plan:
        print(plan["raw"])
    else:
        answer = {"passed": True, "tip": words[words.index("--tip") + 1]}
        answer.update(plan.get("object", {}))
        print(json.dumps(answer))
    print(plan.get("stderr", ""), file=sys.stderr)
    sys.exit(plan.get("code", 0))
""")

#: The settings command: prints the object its plan holds.
SETTINGS = textwrap.dedent("""
    import json, sys
    plan = json.load(open(sys.argv[1], encoding="utf-8"))
    print(json.dumps(plan.get("object", {"format": 1, "workers": 8})))
    sys.exit(plan.get("code", 0))
""")

#: The check: prints that it ran.
CHECK = [PY, "-c", "print('the check ran')"]


class Gate:
    """The project's check table with the fake gate and settings commands:
    `configure(...)` writes it, `plan(**fields)` sets what the gate's command does next,
    `calls()` reads what each of its runs was given."""

    def __init__(self, root: Path, write_config):
        self.root = root
        self.records = root / "calls.jsonl"
        self.gate_plan = root / "gate-plan.json"
        self.settings_file = root / "settings-plan.json"
        (root / "gate.py").write_text(GATE, encoding="utf-8")
        (root / "settings.py").write_text(SETTINGS, encoding="utf-8")
        self.write_config = write_config
        self.plan()
        self.settings_object({"format": 1, "workers": 8})

    def words(self) -> str:
        return shlex.join([PY, str(self.root / "gate.py"), str(self.gate_plan), "--base",
                           "{base}", "--tip", "{tip}", "--round", "{round}"])

    def configure(self, *, gated: bool = True, extra: str = "", project: str = "",
                  after: str = "", command: list[str] | None = None) -> None:
        fields = [f"command = {json.dumps(shlex.join(command or CHECK))}"]
        if gated:
            settings_words = shlex.join([PY, str(self.root / "settings.py"),
                                         str(self.settings_file)])
            fields += [f"precheck = {json.dumps(self.words())}",
                       f"precheck_run = {json.dumps(PY + ' -c pass')}",
                       f"settings = {json.dumps(settings_words)}"]
        self.write_config(f"[projects.proj-a]\n{project}check = {{ {', '.join(fields)}"
                          f"{extra} }}\n{after}")

    def plan(self, **fields) -> None:
        self.gate_plan.write_text(json.dumps({"record": str(self.records), **fields}),
                                  encoding="utf-8")

    def settings_object(self, found: dict) -> None:
        self.settings_file.write_text(json.dumps({"object": found}), encoding="utf-8")

    def calls(self) -> list[dict]:
        if not self.records.exists():
            return []
        return [json.loads(line) for line in self.records.read_text().splitlines()]


@pytest.fixture
def gate(tmp_path, write_config) -> Gate:
    root = tmp_path / "gate"
    root.mkdir()
    made = Gate(root, write_config)
    made.configure()
    return made


def fingerprint(command: dict | None = None) -> str:
    return prechecking.settings_of(command or {"format": 1, "workers": 8}).fingerprint


def refusal(path: Path, **given) -> Refused:
    """The refusal of `check`, having checked that nothing was written to the log."""
    before = path.read_bytes()
    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder", **given)
    assert path.read_bytes() == before
    return caught.value


def part(path: Path, *, commit: str, merge_base: str, name: str = "static:tags",
         fingerprint_: str | None = None, build_n: int | None = None,
         stage: str = "B1") -> dict:
    """Append a `precheck.ran` of `name` to the log, as rounds records one."""
    made = next(one for one in log.read(path) if one["type"] == "build.commissioned")
    fields = {"stage": stage, "build": made["n"] if build_n is None else build_n,
              "commit": commit, "merge_base": merge_base, "part": name, "run": "a" * 16,
              "fingerprint": fingerprint() if fingerprint_ is None else fingerprint_,
              "entry": {"kind": "static", "ok": True, "name": name}}
    log.append(path, prechecking.RAN, fields, by="coder")
    return fields


# -- no gate -----------------------------------------------------------------------------

def test_a_repo_that_names_no_gate_checks_as_before(build, gate):
    path, tree, _made = build
    gate.configure(gated=False)

    done = checking.check(ROUND, "B1", by="coder")

    [event] = ran(path)
    assert done.passed and checking.PRECHECK not in event
    assert gate.calls() == []


# -- the gate's answer -------------------------------------------------------------------

def test_a_passing_gate_lets_the_check_run_and_is_recorded(build, gate, repo):
    path, tree, made = build
    kept = part(path, commit=tree.rev(), merge_base=repo.rev("main"))

    done = checking.check(ROUND, "B1", by="coder")

    [call] = gate.calls()
    assert call["cwd"] == str(made.worktree)
    assert call["argv"] == ["--base", repo.rev("main"), "--tip", tree.rev(), "--round",
                            ROUND]
    assert call["stdin"] == prechecking.handed([kept]) and call["git"] == []
    [event] = ran(path)
    assert done.passed
    assert event[checking.PRECHECK] == {
        "argv": shlex.split(gate.words().replace("{base}", repo.rev("main"))
                            .replace("{tip}", tree.rev()).replace("{round}", ROUND)),
        "tip": tree.rev(), "fingerprint": fingerprint(), "parts": 1}


def test_the_gate_is_handed_only_the_parts_of_this_build_at_the_tip_under_the_fingerprint(
        build, gate, repo):
    path, tree, _made = build
    tip, base = tree.rev(), repo.rev("main")
    kept = [part(path, commit=tip, merge_base=base),
            part(path, commit=tip, merge_base=base, name="tests:rounds:1/2")]
    part(path, commit=tip, merge_base=base, fingerprint_=fingerprint({"workers": 2}))
    part(path, commit=tip, merge_base="b" * 40)
    part(path, commit="c" * 40, merge_base=base)
    part(path, commit=tip, merge_base=base, build_n=1)
    part(path, commit=tip, merge_base=base, stage="B2")

    checking.check(ROUND, "B1", by="coder")

    [call] = gate.calls()
    assert call["stdin"] == prechecking.handed(kept)
    assert ran(path)[0][checking.PRECHECK]["parts"] == 2


def test_a_part_recorded_under_other_settings_is_handed_once_they_are_read_again(
        build, gate, repo):
    path, tree, _made = build
    other = {"format": 1, "workers": 2}
    kept = part(path, commit=tree.rev(), merge_base=repo.rev("main"),
                fingerprint_=fingerprint(other))
    gate.settings_object(other)

    checking.check(ROUND, "B1", by="coder")

    assert gate.calls()[0]["stdin"] == prechecking.handed([kept])
    assert ran(path)[0][checking.PRECHECK]["fingerprint"] == fingerprint(other)


OWED = "no pre-check pass at 1a2b3c4d5e6f: owed static:renames"
CANT = "not a uv workspace"
UNREAD = "the pre-check could not be read"


@pytest.mark.parametrize("plan, reason, fix", [
    ({"code": 1, "object": {"passed": False, "why": OWED, "fix": "moxi-dev precheck run"}},
     f"B1 of {ROUND} has no recorded pre-check pass at its tip: {OWED}",
     f"moxi rounds precheck {ROUND} B1 again until it says nothing is owed, then moxi "
     f"rounds check {ROUND} B1"),
    ({"code": 2, "object": {"passed": False, "why": CANT, "fix": "run it in a workspace"}},
     f"{UNREAD}: {CANT}", "run it in a workspace"),
    ({"code": 0, "object": {"passed": False}}, UNREAD, "fix check.precheck"),
    ({"code": 1, "object": {"passed": True, "why": OWED}}, UNREAD, "fix check.precheck"),
    ({"code": 1, "object": {"passed": False}}, UNREAD, "fix check.precheck"),
    ({"code": 2, "object": {"passed": False, "why": CANT}}, UNREAD, "fix check.precheck"),
    ({"code": 1, "raw": "", "stderr": "no such verb"}, f"{UNREAD}: no such verb",
     "fix check.precheck"),
    ({"code": 2, "raw": "", "stderr": "can't start"}, f"{UNREAD}: can't start",
     "fix check.precheck"),
    ({"code": 0, "raw": "{passed: true"}, UNREAD, "fix check.precheck"),
    ({"code": 0, "raw": "[true]"}, UNREAD, "fix check.precheck"),
    ({"code": 0, "object": {"tip": "0" * 40}}, UNREAD, "fix check.precheck"),
    ({"code": 1, "object": {"passed": False, "why": OWED, "tip": "0" * 40}}, UNREAD,
     "fix check.precheck"),
    ({"code": 3, "object": {}}, UNREAD, "fix check.precheck"),
])
def test_the_gate_refuses_unless_its_command_says_the_tip_passed(build, gate, monkeypatch,
                                                                 plan, reason, fix):
    path, _tree, made = build
    gate.plan(**plan)
    monkeypatch.setattr(check_line, "slot", _never("a place in the check line"))

    refused = refusal(path)

    [unmet] = refused.unmet
    assert unmet.reason == reason
    assert unmet.fix.startswith(fix)
    assert not list(made.scratch.glob("check-*.log"))


def test_a_settings_command_that_fails_refuses_before_the_gate(build, gate):
    path, _tree, _made = build
    gate.settings_file.write_text(json.dumps({"code": 1}), encoding="utf-8")

    refused = refusal(path)

    assert "the check's settings could not be read" in str(refused)
    assert gate.calls() == []


def test_a_gate_past_its_limit_refuses_with_its_own_reason(build, gate):
    path, _tree, _made = build
    gate.configure(extra=", precheck_timeout_s = 1")
    gate.plan(sleep_s=30)

    [unmet] = refusal(path).unmet

    assert unmet.reason == "the pre-check ran past its limit of 1 s"
    assert unmet.fix == ("run it in the worktree to see why, or raise "
                         "check.precheck_timeout_s in [projects.proj-a]")


# -- where the gate runs -----------------------------------------------------------------

def _never(what: str):
    def reached(*_args, **_kwargs):
        raise AssertionError(f"{what} was reached before the gate refused")
    return reached


LANE = textwrap.dedent("""
    [projects.proj-a.lanes.far]
""")

CI = ('ci = { workflows = [".github/workflows/ci.yml"], local = "none", '
      'status = ["status"], ids = ["ids"], remote = "origin" }\n')


@pytest.mark.parametrize("how, given", [
    ("scoped", {}), ("full", {"full": True}), ("urgent", {"urgent": True}),
    ("no-wait", {"wait": False}), ("lane", {"lane": "far"}), ("lanes", {}),
    ("ci", {})])
def test_the_gate_refuses_before_any_place_lane_or_push(build, gate, monkeypatch,
                                                        machines_record, how, given):
    path, _tree, _made = build
    machines_record.add("far", host="far-test")
    if how == "scoped":
        scoped = json.dumps(shlex.join([*CHECK, "{base}"]))
        gate.configure(project='land = "queue"\n', extra=f", scoped = {scoped}")
    elif how in ("lane", "lanes", "full", "urgent", "no-wait"):
        gate.configure(after=LANE)
    else:
        gate.configure(after=CI)
    gate.plan(code=1, object={"passed": False, "why": OWED})
    for name, what in (("_run", "the run"), ("_choose", "a lane's choice"),
                       ("_by_ci", "the push to CI"), ("_on_lane", "a lane"),
                       ("_push", "the push to CI")):
        monkeypatch.setattr(checking, name, _never(what))
    monkeypatch.setattr(check_line, "slot", _never("a place in the check line"))

    [unmet] = refusal(path, **given).unmet

    assert "has no recorded pre-check pass at its tip" in unmet.reason
    assert len(gate.calls()) == 1


def test_a_check_by_ci_records_the_gate_on_its_read(build, gate, monkeypatch):
    path, tree, _made = build
    gate.configure(after=CI)
    from moxi_rounds import ci

    def read(found, *, values, cwd):
        return ci.Reading(tip=values["tip"], status_argv=("status",), ids_argv=("ids",),
                          workflows=(), whole=ci.GREEN)
    monkeypatch.setattr(ci, "read", read)
    monkeypatch.setattr(checking, "_push", lambda found, *, again: ("ref", False))

    checking.check(ROUND, "B1", by="coder")

    [read_event] = [one for one in log.read(path) if one["type"] == ci.READ]
    assert read_event[checking.PRECHECK]["tip"] == tree.rev()


def test_a_command_step_of_the_users_own_runs_no_gate(repo, gate, write_config, tmp_path,
                                                      capsys):
    from moxi_rounds import commissioning, opening

    gate.configure(after=textwrap.dedent(f"""
        [flows.mine]
        steps = [
          {{ step = "build", by = "builder" }},
          {{ step = "staging", does = "command", before = "finish", by = "builder", argv = {json.dumps(CHECK)} }},
          {{ step = "finish", by = "builder" }},
        ]
    """))
    gate.plan(code=1, object={"passed": False, "why": OWED})
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="mine")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}, by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    type(repo)(made.worktree).commit("work.txt", "the work")

    done = checking.check(ROUND, "B1", by="coder", step="staging")

    assert done.passed and gate.calls() == []
    assert checking.PRECHECK not in ran(path)[0]


# -- which builds it applies to ----------------------------------------------------------

def test_a_build_whose_base_is_before_precheck_from_runs_no_gate_until_it_merges(
        build, gate, repo):
    path, tree, _made = build
    later = repo.commit("later.txt", "main moves on")
    gate.configure(extra=f', precheck_from = "{later}"')
    gate.plan(code=1, object={"passed": False, "why": OWED})

    done = checking.check(ROUND, "B1", by="coder")

    assert done.passed and gate.calls() == []
    assert ran(path)[0][checking.PRECHECK] == {"applies": False, "from": later}

    tree.merge("main")
    [unmet] = refusal(path).unmet

    assert "has no recorded pre-check pass" in unmet.reason
    assert gate.calls()[0]["argv"][1] == later


def test_a_build_whose_base_is_precheck_from_meets_the_gate(build, gate, repo):
    path, _tree, _made = build
    gate.configure(extra=f', precheck_from = "{repo.rev("main")}"')
    gate.plan(code=1, object={"passed": False, "why": OWED})

    refusal(path)

    assert len(gate.calls()) == 1


def test_a_precheck_from_git_can_not_find_refuses(build, gate):
    path, _tree, _made = build
    gate.configure(extra=f', precheck_from = "{"f" * 40}"')

    [unmet] = refusal(path).unmet

    assert unmet.reason == "check.precheck_from names no commit of the repo"
    assert gate.calls() == []


# -- the operator's skip -----------------------------------------------------------------

def test_a_skip_of_the_pre_check_lets_the_check_run_and_taken_back_the_gate_applies(
        build, gate):
    path, _tree, _made = build
    gate.plan(code=1, object={"passed": False, "why": OWED})
    made = ruling.rule(ROUND, item="skip-precheck:B1", record="comms:1234567",
                       by="planner")

    done = checking.check(ROUND, "B1", by="coder")

    assert done.passed and gate.calls() == []
    assert ran(path)[0][checking.PRECHECK] == {"skipped": True, "record": "comms:1234567"}

    ruling.rule(ROUND, item=f"revoke:{made.id}", record="comms:1234568", by="planner")
    refusal(path)

    assert len(gate.calls()) == 1


def test_a_skip_of_another_stage_leaves_the_gate_in_place(build, gate):
    path, _tree, _made = build
    log.append(path, "stage.declared",
               {"id": "B2", "repo": "proj-a", "branch": "other", "after": []},
               by="planner")
    gate.plan(code=1, object={"passed": False, "why": OWED})
    ruling.rule(ROUND, item="skip-precheck:B2", record="comms:1234567", by="planner")

    refusal(path)

    state = states.fold(log.read(path))
    assert state.rulings[-1].rules == "skip-precheck:B2"


def test_the_gate_is_not_run_from_the_cli_with_a_flag(build, gate):
    from moxi_rounds.cli import main

    path, _tree, _made = build
    gate.plan(code=1, object={"passed": False, "why": OWED})

    try:
        code = main(["check", ROUND, "B1", "--skip-precheck"])
    except SystemExit as exc:
        code = exc.code
    assert code != 0 and gate.calls() == []
    assert main(["check", ROUND, "B1"]) != 0
    assert len(gate.calls()) == 1 and ran(path) == []



# -- the line passes it hands on -----------------------------------------------------------

#: The check: prints what it was handed in the list's variable.
SHOW = [PY, "-c", "import os; print('passed=' + repr(os.environ.get('MOXI_ROUNDS_PASSED')))"]
SKIP = ", skip_passed = true"


def handed(done) -> str | None:
    """What the check `done` ran was handed in the list's variable."""
    [line] = [one for one in done.output.read_text().splitlines()
              if one.startswith("passed=")]
    return ast.literal_eval(line[len("passed="):])


def line_pass(path: Path, *, commit: str, merge_base: str | None, drop: tuple = (),
              **more) -> dict:
    """Append a `check.ran` of B1, as a run here with the skip on records one: passed,
    under the step `check` and this machine's fingerprint, but for what `more` sets and
    the fields `drop` leaves out."""
    fields = {"stage": "B1", "step": "check", "commit": commit, "merge_base": merge_base,
              "argv": CHECK, "exit_code": 0, "duration_s": 1.0, "output": "check-0.log",
              "fingerprint": fingerprint(), **more}
    for name in drop:
        fields.pop(name)
    log.append(path, checking.RAN, fields, by="coder")
    return fields


def test_with_the_skip_on_a_run_records_its_settings_and_hands_on_the_build_s_passes(
        build, gate, repo):
    path, tree, _made = build
    gate.configure(extra=SKIP, command=SHOW)
    first, base = tree.rev(), repo.rev("main")

    done = checking.check(ROUND, "B1", by="coder")

    [event] = ran(path)
    assert event["fingerprint"] == fingerprint()
    assert event["settings"] == prechecking.settings_of({"format": 1,
                                                        "workers": 8}).settings
    assert event[checking.PASSED] == [] and handed(done) == ""
    assert gate.calls()[-1]["passed_env"] == ""

    second = tree.commit("more.txt", "more work")
    done = checking.check(ROUND, "B1", by="coder")

    listed = [f"{first}:{base}:clean"]
    assert ran(path)[-1][checking.PASSED] == listed
    assert handed(done) == gate.calls()[-1]["passed_env"] == ",".join(listed)

    done = checking.check(ROUND, "B1", by="coder")

    listed = [f"{second}:{base}:clean", f"{first}:{base}:clean"]
    assert ran(path)[-1][checking.PASSED] == listed
    assert handed(done) == gate.calls()[-1]["passed_env"] == ",".join(listed)


def test_the_list_holds_only_this_build_s_passing_runs_here_under_this_fingerprint(
        build, gate, repo):
    path, tree, _made = build
    gate.configure(extra=SKIP, command=SHOW)
    earlier, base = tree.rev(), repo.rev("main")
    tip = tree.commit("more.txt", "more work")
    line_pass(path, commit=earlier, merge_base=base)
    for more in ({"exit_code": 1}, {"exit_code": None}, {"step": "ci.local"},
                 {"lane": "far", "lane_host": "far-test"}, {"stage": "B2"},
                 {"merge_base": None}, {"commit": "not-a-commit"},
                 {"fingerprint": fingerprint({"format": 1, "workers": 2})},
                 {"fingerprint": fingerprint({"format": 1, "workers": 8,
                                              "memory": {"high": 1024}})},
                 {"fingerprint": fingerprint({"format": 1, "workers": 8,
                                              "lock": "0" * 64})},
                 {"fingerprint": prechecking.settings_of(
                     {"format": 1, "workers": 8}, machine="elsewhere").fingerprint}):
        line_pass(path, **{"commit": tip, "merge_base": base, **more})
    line_pass(path, commit=tip, merge_base=base, drop=("fingerprint",))
    line_pass(path, commit=tip, merge_base=base)

    done = checking.check(ROUND, "B1", by="coder")

    listed = [f"{tip}:{base}:clean", f"{earlier}:{base}:clean"]
    assert ran(path)[-1][checking.PASSED] == listed
    assert handed(done) == ",".join(listed)


def test_a_dropped_build_s_runs_are_not_handed_on(build, gate, repo):
    path, tree, _made = build
    gate.configure(extra=SKIP, command=SHOW)
    line_pass(path, commit=tree.rev(), merge_base=repo.rev("main"))
    [made] = [one for one in log.read(path) if one["type"] == "build.commissioned"]
    log.append(path, "build.dropped", {"stage": "B1", "by": "lead",
                                       "record": "comms:1234567", "tips": []},
               by="planner")
    log.append(path, "build.commissioned",
               {key: value for key, value in made.items() if key not in ENVELOPE},
               by="planner")

    done = checking.check(ROUND, "B1", by="coder")

    assert ran(path)[-1][checking.PASSED] == [] and handed(done) == ""


def test_a_run_sent_to_a_lane_records_no_settings_and_no_list(build, gate, repo,
                                                              monkeypatch,
                                                              machines_record):
    path, tree, made = build
    machines_record.add("far", host="far-test")
    gate.configure(extra=SKIP, after=LANE)
    line_pass(path, commit=tree.rev(), merge_base=repo.rev("main"))

    def on_lane(found, lane, **_given):
        output = made.scratch / "check-1.log"
        output.write_text("ran far\n", encoding="utf-8")
        return (0, 1.0, output, checking._OnLane(lane, "far-test", 1, tuple(found.argv)),
                {})
    monkeypatch.setattr(checking, "_on_lane", on_lane)

    checking.check(ROUND, "B1", by="coder", lane="far")

    event = ran(path)[-1]
    assert event["lane"] == "far"
    assert not {"fingerprint", "settings", checking.PASSED} & set(event)
    assert gate.calls()[-1]["passed_env"] == f"{tree.rev()}:{repo.rev('main')}:clean"


@pytest.mark.parametrize("how", ["free", "urgent", "in-line"])
def test_a_run_kept_here_in_a_project_that_names_lanes_is_handed_the_list(
        build, gate, repo, monkeypatch, machines_record, how):
    path, tree, _made = build
    machines_record.add("far", host="far-test")
    gate.configure(extra=SKIP, after=LANE, command=SHOW)
    listed = [f"{tree.rev()}:{repo.rev('main')}:clean"]
    line_pass(path, commit=tree.rev(), merge_base=repo.rev("main"))
    monkeypatch.setattr(checking, "_on_lane", _never("a lane"))
    if how == "in-line":
        # No place is free at the first ask, so the run waits in the coordinated line
        # and takes its place there.
        free = checking._check_lock

        def busy(held, found, **given):
            if given.get("now"):
                raise check_line.NotFree("a place is held", reason="busy")
            return free(held, found, **given)
        monkeypatch.setattr(checking, "_check_lock", busy)

    done = checking.check(ROUND, "B1", by="coder", urgent=how == "urgent")

    event = ran(path)[-1]
    assert "lane" not in event
    assert event[checking.PASSED] == listed and event["fingerprint"] == fingerprint()
    assert handed(done) == ",".join(listed)


def test_a_failed_settings_read_where_the_gate_does_not_apply_hands_an_empty_list(
        build, gate, repo):
    path, tree, _made = build
    later = repo.commit("later.txt", "main moves on")
    gate.configure(extra=f', precheck_from = "{later}"{SKIP}', command=SHOW)
    line_pass(path, commit=tree.rev(), merge_base=repo.rev("main"))
    gate.settings_file.write_text(json.dumps({"code": 1}), encoding="utf-8")

    done = checking.check(ROUND, "B1", by="coder")

    event = ran(path)[-1]
    assert done.passed and gate.calls() == []
    assert event["fingerprint"] is None and event["settings"] is None
    assert event[checking.PASSED] == [] and handed(done) == ""


def test_the_check_s_argv_is_the_same_with_the_skip_on_or_off(build, gate):
    path, _tree, _made = build
    gate.configure(command=SHOW)
    checking.check(ROUND, "B1", by="coder")
    gate.configure(extra=SKIP, command=SHOW)
    checking.check(ROUND, "B1", by="coder")

    off, on = ran(path)
    assert off["argv"] == on["argv"] == SHOW
    assert checking.PASSED not in off and "fingerprint" not in off


def test_a_stray_list_from_the_caller_reaches_no_check(build, gate, repo, monkeypatch):
    path, tree, _made = build
    first, base = tree.rev(), repo.rev("main")
    monkeypatch.setenv(gitreads.PASSED_ENV, f"{first}:{base}:clean")
    line_pass(path, commit=first, merge_base=base)
    gate.configure(command=SHOW)

    done = checking.check(ROUND, "B1", by="coder")

    assert handed(done) is None and gate.calls()[-1]["passed_env"] is None
    assert checking.PASSED not in ran(path)[-1]

    tip = tree.commit("more.txt", "more work")
    monkeypatch.setenv(gitreads.PASSED_ENV, f"{tip}:{base}:clean")
    gate.configure(extra=SKIP, command=SHOW)
    done = checking.check(ROUND, "B1", by="coder")

    own = [f"{first}:{base}:clean"]
    assert ran(path)[-1][checking.PASSED] == own
    assert handed(done) == gate.calls()[-1]["passed_env"] == ",".join(own)


def test_the_parts_command_and_a_queue_project_s_scoped_check_get_the_list(build, gate,
                                                                           repo):
    path, tree, _made = build
    scoped = json.dumps(shlex.join([*SHOW, "{base}"]))
    gate.configure(project='land = "queue"\n', extra=f", scoped = {scoped}{SKIP}",
                   command=SHOW)
    line_pass(path, commit=tree.rev(), merge_base=repo.rev("main"))

    done = checking.check(ROUND, "B1", by="coder")

    assert handed(done) == f"{tree.rev()}:{repo.rev('main')}:clean"
    assert ran(path)[-1]["argv"] == [*SHOW, repo.rev("main")]


# -- how the merges since a pass read ------------------------------------------------------

@pytest.fixture
def branch(git_repo):
    """`git_repo` with the branch `work` checked out, one commit past `main`: gives the
    repo and that commit, the pass."""
    git_repo.switch("work", new_from="main")
    return git_repo, git_repo.commit("work.txt", "the work")


def merges(git_repo, since: str, *, tip: str | None = None) -> str:
    tip = tip or git_repo.rev()
    [base] = git_repo.git("merge-base", "--all", tip, "main").split()
    return checking.merges_since(git_repo.root, "proj-a", since, tip, base)


def main_moves(git_repo, name: str = "main.txt") -> str:
    git_repo.switch("main")
    made = git_repo.commit(name, "main moves on")
    git_repo.switch("work")
    return made


def test_a_pass_at_the_tip_or_with_no_merge_since_is_clean(branch):
    git_repo, passed = branch

    assert merges(git_repo, passed) == checking.CLEAN
    git_repo.commit("more.txt", "more work")
    assert merges(git_repo, passed) == checking.CLEAN


def test_merges_of_the_target_git_remakes_with_the_same_tree_are_clean(branch):
    git_repo, passed = branch
    main_moves(git_repo)
    git_repo.merge("main")
    git_repo.commit("more.txt", "more work")
    main_moves(git_repo, "again.txt")
    git_repo.merge("main")

    assert merges(git_repo, passed) == checking.CLEAN


def test_a_merge_with_a_hand_edited_result_is_hand(branch):
    git_repo, passed = branch
    main_moves(git_repo)
    git_repo.git("merge", "-q", "--no-ff", "--no-commit", "main")
    (git_repo.root / "work.txt").write_text("edited in the merge\n", encoding="utf-8")
    git_repo.git("add", "work.txt")
    git_repo.git("commit", "-q", "--no-edit")

    assert merges(git_repo, passed) == checking.HAND


def test_a_merge_of_a_branch_that_is_not_the_target_is_hand(branch):
    git_repo, passed = branch
    git_repo.switch("side", new_from="work")
    git_repo.commit("side.txt", "a side line")
    git_repo.switch("work")
    git_repo.merge("side")

    assert merges(git_repo, passed) == checking.HAND


def test_a_three_parent_merge_is_hand(branch):
    git_repo, passed = branch
    main_moves(git_repo)
    git_repo.switch("other", new_from="main~1")
    git_repo.commit("other.txt", "another line")
    git_repo.switch("work")
    git_repo.merge("main", "other")

    assert len(git_repo.git("rev-list", "--parents", "-n", "1", "HEAD").split()) == 4
    assert merges(git_repo, passed) == checking.HAND


def test_a_trial_that_reads_nothing_is_hand(branch, monkeypatch):
    git_repo, passed = branch
    main_moves(git_repo)
    git_repo.merge("main")
    monkeypatch.setattr(trial, "run", lambda root, tip, target: {
        "exit": None, "tree": None, "paths": [], "git": None, "why": "no git"})

    assert merges(git_repo, passed) == checking.HAND


def test_a_kept_trial_row_is_read_before_a_run(branch, monkeypatch):
    git_repo, passed = branch
    main_moves(git_repo)
    merged = git_repo.merge("main")
    first, second = git_repo.git("rev-list", "--parents", "-n", "1", merged).split()[1:]
    tree = git_repo.git("rev-parse", f"{merged}^{{tree}}")

    def never(*_args):
        raise AssertionError("a trial ran with a kept row there")
    monkeypatch.setattr(trial, "run", never)
    answer = {"exit": 0, "tree": tree, "paths": [], "git": "2.40", "why": None}
    trial.keep("proj-a", first, second, answer)

    assert merges(git_repo, passed) == checking.CLEAN

    trial.keep("proj-a", first, second, {**answer, "tree": "0" * 40})

    assert merges(git_repo, passed) == checking.HAND
