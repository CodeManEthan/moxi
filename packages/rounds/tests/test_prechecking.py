"""`precheck`: one part of a build's pre-check, run through the command the project names
and recorded only when its result carries the run id rounds made for it; the settings
fingerprint; the build's line passes handed to it with `skip_passed`; and the config keys
that turn it on."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from moxi import files
from moxi_dev.testing import PROC_WAIT_S, wait_for

from moxi_rounds import (check_temp, checking, commissioning, gitreads, log, opening, places,
                         prechecking, settings)
from moxi_rounds import state as states
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused

from test_project_settings import project, refusal

ROUND = "proj-a/a-round"


def sh(path) -> str:
    """`path` as a configured command line spells it: rounds splits those lines with POSIX
    quoting on every system, which on Windows takes a backslash as an escape."""
    return shlex.quote(Path(path).as_posix())


PY = sh(sys.executable)

PART = textwrap.dedent("""
    import json, os, sys
    plan = json.load(open(sys.argv[1], encoding="utf-8"))
    record = {"argv": sys.argv[2:], "cwd": os.getcwd(),
              "run": os.environ.get("MOXI_ROUNDS_PRECHECK_RUN"),
              "git": sorted(name for name in os.environ if name.startswith("GIT_")),
              "passed": os.environ.get("MOXI_ROUNDS_PASSED"),
              "temp": os.environ.get("PYTEST_DEBUG_TEMPROOT"),
              "stdin": [json.loads(line) for line in sys.stdin if line.strip()]}
    with open(plan["record"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\\n")
    for action in plan.get("do", []):
        exec(action)
    run = record["run"] if plan.get("run", "env") == "env" else plan.get("run")
    print("moxi-dev precheck: the part's own line")
    if "raw" in plan:
        print(plan["raw"])
    else:
        print(json.dumps({"part": plan.get("part", "static:tags"), "run": run,
                          "entry": plan.get("entry", {"kind": "static", "ok": True}),
                          "owed": plan.get("owed", []),
                          "detached": plan.get("code", 0) == 3}))
    sys.exit(plan.get("code", 0))
""")

SETTINGS = textwrap.dedent("""
    import json, sys, time
    plan = json.load(open(sys.argv[1], encoding="utf-8"))
    time.sleep(plan.get("sleep_s", 0))
    print(plan.get("raw", json.dumps(plan.get("object", {"format": 1, "workers": 8}))))
    print(plan.get("stderr", ""), file=sys.stderr)
    sys.stderr.flush()
    sys.stderr.buffer.write(bytes.fromhex(plan.get("stderr_hex", "")))
    sys.exit(plan.get("code", 0))
""")


@pytest.fixture
def repo(git_repo, tmp_path):
    """The project `proj-a`, whose root is the test's git repo, keeping its rounds under
    a notes folder of its own."""
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


class Kit:
    """The fake part and settings commands of one test: `plan(**fields)` sets what the
    part's command does next, `settings_plan(**fields)` what the settings command does,
    and `calls()` reads what each run of the part's command was given."""

    def __init__(self, root: Path, write_config):
        self.root = root
        self.records = root / "calls.jsonl"
        self.part_plan = root / "part-plan.json"
        self.settings_file = root / "settings-plan.json"
        (root / "part.py").write_text(PART, encoding="utf-8")
        (root / "settings.py").write_text(SETTINGS, encoding="utf-8")
        self.write_config = write_config
        self.plan()
        self.settings_plan()

    def configure(self, *, extra: str = "", run_words: str | None = None,
                  timeout_s: int | None = None) -> None:
        run = run_words or (f"{PY} {sh(self.root / 'part.py')} {sh(self.part_plan)} "
                            "--base {base} --round {round} {part}")
        reading = f"{PY} {sh(self.root / 'settings.py')} {sh(self.settings_file)}"
        fields = [f"command = {json.dumps(PY + ' -c pass')}",
                  f"precheck = {json.dumps(PY + ' -c pass')}",
                  f"precheck_run = {json.dumps(run)}", f"settings = {json.dumps(reading)}"]
        if timeout_s is not None:
            fields.append(f"timeout_s = {timeout_s}")
        self.write_config(f"[projects.proj-a]\ncheck = {{ {', '.join(fields)}{extra} }}\n")

    def plan(self, **fields) -> None:
        self.part_plan.write_text(json.dumps({"record": str(self.records), **fields}),
                                  encoding="utf-8")

    def settings_plan(self, **fields) -> None:
        self.settings_file.write_text(json.dumps(fields), encoding="utf-8")

    def calls(self) -> list[dict]:
        if not self.records.exists():
            return []
        return [json.loads(line) for line in self.records.read_text().splitlines()]


@pytest.fixture
def kit(tmp_path, write_config) -> Kit:
    root = tmp_path / "fakes"
    root.mkdir()
    made = Kit(root, write_config)
    made.configure()
    return made


@pytest.fixture
def build(repo, tmp_path, capsys, kit):
    """The round, in the `fix` flow, with B1 on the branch `work` commissioned and one
    commit made on it. Returns `(round log, worktree repo, the commission)`."""
    opening.open_round(ROUND, description="a placeholder round", by="planner",
                       flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []},
               by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    tree = type(repo)(made.worktree)
    tree.commit("work.txt", "the work")
    capsys.readouterr()
    return path, tree, made


def of(path: Path, kind: str = prechecking.RAN) -> list[dict]:
    return [one for one in log.read(path) if one["type"] == kind]


def the_fingerprint(command: dict | None = None) -> str:
    return prechecking.settings_of(command or {"format": 1, "workers": 8}).fingerprint


def refused(path: Path, **given) -> str:
    before = path.read_bytes()
    with pytest.raises(Refused) as caught:
        prechecking.precheck(ROUND, "B1", by="coder", **given)
    assert path.read_bytes() == before
    return str(caught.value)


# -- the run and its record ----------------------------------------------------------------

def test_a_part_runs_in_the_worktree_and_its_result_is_recorded(build, kit, repo):
    path, tree, made = build
    kit.plan(part="static:tags", entry={"kind": "static", "step": "tags", "ok": True},
             owed=["stamps"])

    done = prechecking.precheck(ROUND, "B1", by="coder")

    [call] = kit.calls()
    assert call["cwd"] == str(made.worktree)
    assert call["argv"] == ["--base", repo.rev("main"), "--round", ROUND, "next"]
    assert call["stdin"] == [] and call["git"] == []
    [event] = of(path)
    assert {key: event[key] for key in ("stage", "build", "commit", "merge_base", "part",
                                        "run", "exit_code", "fingerprint", "settings",
                                        "entry")} == {
        "stage": "B1", "build": made.event["n"], "commit": tree.rev(),
        "merge_base": repo.rev("main"), "part": "static:tags", "run": call["run"],
        "exit_code": 0, "fingerprint": the_fingerprint(),
        "settings": {"machine": places.host(), "command": {"format": 1, "workers": 8}},
        "entry": {"kind": "static", "step": "tags", "ok": True}}
    assert event["argv"][-1] == "next" and isinstance(event["duration_s"], float)
    output = Path(places.expand_home(event["output"]))
    assert output == made.scratch / "precheck-1.log"
    assert "the part's own line" in output.read_text()
    assert done.recorded == event and done.owed == 1
    assert done.lines == ("moxi-dev precheck: the part's own line",)


def test_a_missing_scratch_dir_is_recreated_and_the_part_runs(build, kit, capsys):
    _path, _tree, made = build
    marker = places.read_marker(made.scratch / places.SCRATCH_MARKER)
    shutil.rmtree(made.scratch)

    assert main(["precheck", ROUND, "B1"]) == 0

    restored = places.read_marker(made.scratch / places.SCRATCH_MARKER)
    assert restored is not None and marker is not None and restored.build == marker.build
    assert restored.names(round=ROUND, stage="B1", repo="proj-a", branch="work")
    assert sorted(one.name for one in made.scratch.iterdir()) == [
        places.SCRATCH_MARKER, "precheck-1.log"]
    assert (f"the scratch folder {made.scratch} of B1 was missing; made it again, empty. "
            "rounds removes it when the build ends; never remove it yourself"
            in capsys.readouterr().out)


def test_a_missing_worktree_still_refuses(build, kit):
    path, _tree, made = build
    shutil.rmtree(made.worktree)

    said = refused(path)

    assert f"the worktree {made.worktree} of B1 is not there" in said
    assert kit.calls() == []


def test_a_part_asked_for_fills_part_and_each_run_writes_a_new_output_file(build, kit):
    path, _tree, made = build
    kit.plan(part="tests:rounds:2/4", entry={"kind": "tests", "ok": True})

    prechecking.precheck(ROUND, "B1", by="coder", part="tests:rounds:2/4")
    prechecking.precheck(ROUND, "B1", by="coder", part="tests:rounds:2/4")

    assert [one["argv"][-1] for one in kit.calls()] == ["tests:rounds:2/4"] * 2
    assert [Path(places.expand_home(one["output"])).name for one in of(path)] == [
        "precheck-1.log", "precheck-2.log"]
    assert (made.scratch / "precheck-2.log").is_file()


def test_the_command_is_handed_only_the_parts_recorded_at_the_tip_base_and_fingerprint(
        build, kit, repo):
    path, tree, made = build
    kit.plan(part="static:tags", entry={"kind": "static", "step": "tags", "ok": True})
    prechecking.precheck(ROUND, "B1", by="coder")
    tip, base = tree.rev(), repo.rev("main")
    common = {"stage": "B1", "build": made.event["n"], "part": "static:refs", "run": "0" * 16,
              "entry": {"kind": "static", "step": "refs", "ok": True}}
    for odd in ({"commit": "1" * 40, "merge_base": base, "fingerprint": the_fingerprint()},
                {"commit": tip, "merge_base": "2" * 40, "fingerprint": the_fingerprint()},
                {"commit": tip, "merge_base": base, "fingerprint": "3" * 64},
                {"commit": tip, "merge_base": base, "fingerprint": the_fingerprint(),
                 "build": made.event["n"] + 1000}):
        log.append(path, prechecking.RAN, {**common, **odd}, by="someone")

    prechecking.precheck(ROUND, "B1", by="coder")

    assert kit.calls()[-1]["stdin"] == [
        {"kind": "static", "step": "tags", "ok": True, "commit": tip, "base": base}]


def test_another_settings_reading_hands_none_of_the_parts_recorded_before(build, kit):
    path, _tree, _made = build
    prechecking.precheck(ROUND, "B1", by="coder")
    kit.settings_plan(object={"format": 1, "workers": 4})

    prechecking.precheck(ROUND, "B1", by="coder")

    assert kit.calls()[-1]["stdin"] == []
    assert [one["fingerprint"] for one in of(path)] == [
        the_fingerprint(), the_fingerprint({"format": 1, "workers": 4})]


def test_a_failed_part_is_recorded_and_the_verb_exits_as_the_command_did(build, kit,
                                                                          capsys):
    path, _tree, _made = build
    kit.plan(part="tests:rounds:1/1", entry={"kind": "tests", "ok": False, "cut": True},
             code=1, owed=["tests:rounds:1/1"])

    assert main(["precheck", ROUND, "B1"]) == 1

    [event] = of(path)
    assert event["exit_code"] == 1 and event["entry"]["ok"] is False
    said = capsys.readouterr().out
    assert (f"moxi rounds precheck: B1 of {ROUND} at {event['commit'][:12]}: "
            f"tests:rounds:1/1 cut, recorded | owed 1 | next: moxi rounds precheck {ROUND} "
            "B1") in said
    assert "output: " in said


def test_the_verb_prints_the_part_s_line_then_its_own(build, kit, capsys):
    _path, tree, _made = build
    kit.plan(part="stamps", entry={"kind": "stamps", "ok": True}, owed=["lint", "x"])

    assert main(["precheck", ROUND, "B1"]) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines == ["moxi-dev precheck: the part's own line",
                     f"moxi rounds precheck: B1 of {ROUND} at {tree.rev()[:12]}: stamps "
                     f"pass, recorded | owed 2 | next: moxi rounds precheck {ROUND} B1"]


def test_with_nothing_owed_nothing_is_recorded_and_the_check_is_named(build, kit, capsys):
    path, tree, _made = build
    kit.plan(part=None, entry=None)

    assert main(["precheck", ROUND, "B1"]) == 0

    assert of(path) == []
    assert (f"nothing owed at {tree.rev()[:12]}; moxi rounds check {ROUND} B1 may take its "
            "place") in capsys.readouterr().out


@pytest.mark.parametrize("owed, count", [(["lint", "x", "y"], 3), (3, 3), (0, 0)])
def test_owed_is_read_as_a_count_or_a_list(build, kit, capsys, owed, count):
    kit.plan(part="stamps", entry={"kind": "stamps", "ok": True}, owed=owed)

    assert main(["precheck", ROUND, "B1"]) == 0

    assert f"stamps pass, recorded | owed {count} | next: " in capsys.readouterr().out


def test_a_part_that_could_not_run_records_nothing_and_exits_2(build, kit, capsys):
    path, _tree, made = build
    kit.plan(part=None, entry=None, code=2,
             do=["print('an earlier line', file=sys.stderr)",
                 "print('changes not committed: work.txt', file=sys.stderr)"])

    assert main(["precheck", ROUND, "B1"]) == 2

    assert of(path) == []
    said = capsys.readouterr().out
    assert ("could not run (exit 2): changes not committed: work.txt, so nothing is "
            "recorded") in said
    assert "an earlier line" not in said
    assert f"output: {made.scratch / 'precheck-1.log'}" in said


@pytest.mark.parametrize("byte", [b"\xff", b"\x97"], ids=["not-utf-8", "code-page-dash"])
def test_output_that_is_not_utf_8_is_read_with_the_byte_replaced(build, kit, capsys,
                                                                  byte):
    path, _tree, made = build
    tail = b"FAILED test_x.py::test_y - a " + byte + b" b\n"
    kit.plan(part="tests:rounds:1/1", entry={"kind": "tests", "ok": False}, code=1,
             do=[f"sys.stdout.buffer.write({tail!r}); sys.stdout.flush()",
                 f"sys.stderr.buffer.write({tail!r}); sys.stderr.flush()"])

    assert main(["precheck", ROUND, "B1"]) == 1

    [event] = of(path)
    assert event["exit_code"] == 1
    assert "FAILED test_x.py::test_y - a \ufffd b" in capsys.readouterr().out
    assert (made.scratch / "precheck-1.log").read_text(encoding="utf-8").count(
        "a \ufffd b") == 2


def test_with_no_round_the_verb_finds_the_build_from_its_worktree(build, kit, monkeypatch):
    path, _tree, made = build
    monkeypatch.chdir(made.worktree)

    assert main(["precheck"]) == 0

    assert of(path)[0]["stage"] == "B1"


def test_a_round_named_with_no_stage_and_part_with_wait_are_refused(build, kit):
    assert main(["precheck", ROUND]) == 2
    assert main(["precheck", ROUND, "B1", "--part", "stamps", "--wait"]) == 2


def test_the_verb_takes_no_place_of_the_check_lock(build, kit, holder):
    path, _tree, _made = build
    holder(checking.lock_file())

    prechecking.precheck(ROUND, "B1", by="coder")

    assert len(of(path)) == 1


# -- the run id ----------------------------------------------------------------------------

def test_each_call_hands_a_new_run_id_over_the_caller_s(build, kit, monkeypatch):
    path, _tree, _made = build
    monkeypatch.setenv(prechecking.RUN_ENV, "f" * 16)

    prechecking.precheck(ROUND, "B1", by="coder")
    prechecking.precheck(ROUND, "B1", by="coder")

    runs = [one["run"] for one in kit.calls()]
    assert len(set(runs)) == 2 and "f" * 16 not in runs
    assert all(places.is_build_id(one) for one in runs)
    assert [one["run"] for one in of(path)] == runs


def test_the_run_id_is_made_by_the_build_id_generator(build, kit, monkeypatch):
    path, _tree, _made = build
    monkeypatch.setattr(prechecking.places, "new_build_id", lambda: "a1" * 8)

    prechecking.precheck(ROUND, "B1", by="coder")

    assert kit.calls()[0]["run"] == "a1" * 8 and of(path)[0]["run"] == "a1" * 8


@pytest.mark.parametrize("run", [None, "b2" * 8])
def test_a_direct_result_with_another_run_id_records_nothing(build, kit, run):
    path, _tree, _made = build
    kit.plan(run=run)

    assert "is not the run rounds started in this call" in refused(path)


def test_a_part_started_detached_is_recorded_as_started(build, kit, repo, capsys):
    path, tree, made = build
    kit.plan(part="static:renames", code=3, entry=None)

    assert main(["precheck", ROUND, "B1"]) == 3

    [event] = of(path, prechecking.STARTED)
    assert event == {**event, "stage": "B1", "build": made.event["n"], "commit": tree.rev(),
                     "merge_base": repo.rev("main"), "part": "static:renames",
                     "fingerprint": the_fingerprint(), "run": kit.calls()[0]["run"]}
    assert of(path) == []
    assert (f"running detached: static:renames; wait with moxi rounds precheck {ROUND} B1 "
            "--wait") in capsys.readouterr().out


#: Leaves a file in the part's own temp folder.
LEAVE = "open(os.path.join(record['temp'], 'left'), 'w').close()"


def temp_dirs(place_dir: Path) -> list[str]:
    return sorted(one.name for one in place_dir.glob(f"{check_temp.DIR_PREFIX}*"))


def test_a_part_has_a_temp_dir_of_its_own_gone_once_it_passes(build, kit, own_check_temp):
    kit.plan(do=[LEAVE])

    prechecking.precheck(ROUND, "B1", by="coder")

    [call] = kit.calls()
    assert Path(call["temp"]).parent == Path(os.path.realpath(own_check_temp))
    assert temp_dirs(own_check_temp) == []


def test_a_part_that_fails_keeps_its_temp_dir(build, kit, own_check_temp):
    _path, _tree, made = build
    kit.plan(do=[LEAVE], code=1)

    prechecking.precheck(ROUND, "B1", by="coder")

    [call] = kit.calls()
    name = Path(call["temp"]).name
    assert temp_dirs(own_check_temp) == [name, f"{name}.kept"]
    kept = json.loads((own_check_temp / f"{name}.kept").read_text(encoding="utf-8"))
    assert (kept["cwd"], kept["output"]) == (str(made.worktree),
                                             str(made.scratch / "precheck-1.log"))


def test_a_part_that_runs_on_detached_leaves_its_temp_dir_unlocked(build, kit,
                                                                   own_check_temp):
    kit.plan(do=[LEAVE], code=3)

    prechecking.precheck(ROUND, "B1", by="coder")

    [call] = kit.calls()
    name = Path(call["temp"]).name
    assert temp_dirs(own_check_temp) == [name, f"{name}.lock"]
    assert not files.lock_held(own_check_temp / f"{name}.lock")


def test_two_parts_at_once_have_a_temp_dir_each(build, kit, own_check_temp, tmp_path):
    """The second part runs, in a process of its own, while the first still does."""
    started, go = tmp_path / "started", tmp_path / "go"
    kit.plan(do=[LEAVE, f"open({str(started)!r}, 'w').close()",
                 "import time\nuntil = time.monotonic() + 60\n"
                 f"while not os.path.exists({str(go)!r}) and time.monotonic() < until:\n"
                 "    time.sleep(0.02)",
                 "assert os.path.exists(os.path.join(record['temp'], 'left'))"])
    code = textwrap.dedent(f"""
        import sys
        from moxi_rounds import check_temp, prechecking
        check_temp.SHORT_PLACE = {str(own_check_temp)!r}
        done = prechecking.precheck({ROUND!r}, "B1", by="coder")
        sys.exit(0 if done.recorded else 1)
        """)
    first = subprocess.Popen([sys.executable, "-c", code])
    try:
        wait_for(started.exists, PROC_WAIT_S, what="the first part to start")
        kit.plan(do=[LEAVE])
        prechecking.precheck(ROUND, "B1", by="coder")
        one, other = (Path(call["temp"]) for call in kit.calls())
        assert one != other
        assert (one / "left").exists() and not other.exists()
    finally:
        go.touch()
        assert first.wait(PROC_WAIT_S) == 0
    assert temp_dirs(own_check_temp) == []


def started_part(path: Path, kit: Kit, part: str = "static:renames") -> str:
    kit.plan(part=part, code=3, entry=None)
    prechecking.precheck(ROUND, "B1", by="coder")
    [event] = of(path, prechecking.STARTED)
    return event["run"]


def test_wait_records_the_started_part_once_it_ends_and_only_once(build, kit, capsys):
    path, _tree, _made = build
    run = started_part(path, kit)
    kit.plan(part="static:renames", run=run, code=3, entry=None)

    assert main(["precheck", ROUND, "B1", "--wait"]) == 3
    assert of(path) == []
    assert "still running: static:renames" in capsys.readouterr().out

    kit.plan(part="static:renames", run=run,
             entry={"kind": "static", "step": "renames", "ok": True})
    assert main(["precheck", ROUND, "B1", "--wait"]) == 0
    [event] = of(path)
    assert event["run"] == run and event["part"] == "static:renames"
    assert kit.calls()[-1]["argv"][-1] == prechecking.WAIT

    assert main(["precheck", ROUND, "B1", "--wait"]) == 0
    assert len(of(path)) == 1
    assert "static:renames pass, recorded before" in capsys.readouterr().out


@pytest.mark.parametrize("run", [None, "c3" * 8])
def test_a_hand_run_after_rounds_start_is_refused_by_wait_and_the_part_stays_owed(
        build, kit, run):
    path, _tree, _made = build
    started_part(path, kit)
    kit.plan(part="static:renames", run=run,
             entry={"kind": "static", "step": "renames", "ok": True})

    said = refused(path, wait=True)

    assert ("the result in the worktree is not the run rounds started for static:renames"
            in said)
    assert f"start it again with moxi rounds precheck {ROUND} B1" in said
    assert of(path) == []


def test_wait_on_a_part_rounds_never_started_records_nothing(build, kit):
    path, _tree, _made = build
    started_part(path, kit)
    kit.plan(part="static:refs", run="d4" * 8,
             entry={"kind": "static", "step": "refs", "ok": True})

    assert "the pre-check part could not be read" in refused(path, wait=True)


def test_a_part_started_at_another_settings_reading_is_not_waited_on(build, kit):
    path, _tree, _made = build
    run = started_part(path, kit)
    kit.settings_plan(object={"format": 1, "workers": 2})
    kit.plan(part="static:renames", run=run,
             entry={"kind": "static", "step": "renames", "ok": True})

    assert "could not be read" in refused(path, wait=True)


# -- what records nothing ------------------------------------------------------------------

def test_a_commit_made_during_the_run_records_nothing(build, kit):
    path, _tree, _made = build
    kit.plan(do=['import subprocess; subprocess.run(["git", "-c", "user.name=coder", "-c", '
                 '"user.email=coder@example.test", "commit", "-q", "--allow-empty", "-m", '
                 '"during"], check=True)'])

    said = refused(path)

    assert "moved" in said and "nothing is recorded" in said


def test_a_file_left_in_the_worktree_by_the_run_records_nothing(build, kit):
    path, _tree, _made = build
    kit.plan(do=["open('left.txt', 'w').write('left')"])

    assert "changed while the pre-check part ran" in refused(path)


@pytest.mark.parametrize("plan", [
    {"raw": "not json"},
    {"raw": "[1, 2]"},
    {"code": 5},
    {"part": 7},
    {"entry": "passed"},
    {"part": None, "code": 1},
])
def test_output_that_does_not_parse_records_nothing(build, kit, plan):
    path, _tree, _made = build
    kit.plan(**plan)

    assert "the pre-check part could not be read" in refused(path)


def test_a_part_it_did_not_name_records_nothing(build, kit):
    path, _tree, _made = build
    kit.plan(part="static:refs")

    assert "could not be read" in refused(path, part="static:tags")


def test_a_run_the_caller_interrupts_records_nothing(build, kit, monkeypatch):
    path, _tree, _made = build
    before = path.read_bytes()
    real = prechecking.proc.run

    def interrupted(argv, **kwargs):
        if "part.py" in " ".join(map(str, argv)):
            raise KeyboardInterrupt
        return real(argv, **kwargs)

    monkeypatch.setattr(prechecking.proc, "run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        prechecking.precheck(ROUND, "B1", by="coder")

    assert path.read_bytes() == before


def test_a_part_past_its_limit_records_nothing(build, kit):
    path, _tree, _made = build
    kit.configure(timeout_s=1)
    kit.plan(do=["import time; time.sleep(30)"])

    assert "ran past its limit of 1 s, so nothing is recorded" in refused(path)


# -- what it refuses before the run --------------------------------------------------------

def test_a_table_without_the_pre_check_keys_is_refused_with_nothing_run(build, kit,
                                                                        write_config):
    path, _tree, _made = build
    write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(PY)} }}\n")

    assert "proj-a names no pre-check" in refused(path)
    assert kit.calls() == []


def test_a_worktree_with_changes_not_committed_is_refused_with_nothing_run(build, kit):
    path, _tree, made = build
    (made.worktree / "loose.txt").write_text("loose\n")

    assert "holds changes not committed" in refused(path)
    assert kit.calls() == []


def test_a_build_the_pre_check_does_not_apply_to_is_refused_with_nothing_run(build, kit,
                                                                             repo):
    path, _tree, _made = build
    repo.commit("later.txt", "on main after the build's base")
    kit.configure(extra=f', precheck_from = "{repo.rev("main")}"')

    said = refused(path)

    assert ("the pre-check does not apply to this build: its merge-base is before "
            "check.precheck_from") in said
    assert kit.calls() == []


def test_a_build_whose_merge_base_holds_precheck_from_runs(build, kit, repo):
    path, _tree, _made = build
    kit.configure(extra=f', precheck_from = "{repo.rev("main")}"')

    prechecking.precheck(ROUND, "B1", by="coder")

    assert len(of(path)) == 1


def test_a_precheck_from_git_can_t_find_is_refused(build, kit):
    path, _tree, _made = build
    kit.configure(extra=f', precheck_from = "{"e" * 40}"')

    assert "check.precheck_from names no commit of the repo" in refused(path)
    assert kit.calls() == []


def test_a_stage_never_commissioned_is_refused(repo, kit, tmp_path):
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="fix")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")

    assert "B1 of proj-a/a-round was never commissioned" in refused(path)


# -- the settings fingerprint --------------------------------------------------------------

def test_the_fingerprint_is_the_sha256_of_the_machine_and_the_command_s_object():
    command = {"format": 1, "workers": 8, "lock": "ab" * 32}
    expected = hashlib.sha256(json.dumps(
        {"machine": "box-1", "command": command}, sort_keys=True,
        separators=(",", ":")).encode()).hexdigest()

    made = prechecking.settings_of(command, machine="box-1")

    assert made.fingerprint == expected
    assert made.settings == {"machine": "box-1", "command": command}


@pytest.mark.parametrize("change", [
    {"workers": 4}, {"format": 2}, {"lock": "cd" * 32}, {"memory": "none: CI"},
    {"python": "cpython 3.13.1"},
])
def test_a_change_to_any_field_gives_another_fingerprint(change):
    command = {"format": 1, "workers": 8, "lock": "ab" * 32}

    assert prechecking.settings_of({**command, **change}, machine="box-1").fingerprint != (
        prechecking.settings_of(command, machine="box-1").fingerprint)


def test_another_machine_gives_another_fingerprint_and_key_order_gives_none():
    command = {"format": 1, "workers": 8}
    turned = dict(reversed(list(command.items())))

    one = prechecking.settings_of(command, machine="box-1").fingerprint
    assert prechecking.settings_of(turned, machine="box-1").fingerprint == one
    assert prechecking.settings_of(command, machine="box-2").fingerprint != one


def test_the_machine_is_this_machine_s_name(monkeypatch):
    monkeypatch.setattr(places, "host", lambda: "box-3")

    assert prechecking.settings_of({"format": 1}).settings["machine"] == "box-3"


@pytest.mark.parametrize("plan, words", [
    ({"code": 1, "stderr": "no precheck verb here"}, "exit 1: no precheck verb here"),
    ({"raw": "not an object", "stderr": "said this"},
     "its last line is no JSON object: said this"),
    ({"raw": "[1]"}, "its last line is no JSON object"),
])
def test_a_settings_command_that_fails_refuses_and_records_nothing(build, kit, plan, words):
    path, _tree, _made = build
    kit.settings_plan(**plan)

    said = refused(path)

    assert f"the check's settings could not be read: {words}" in said
    assert kit.calls() == []


def test_a_settings_command_whose_stderr_is_not_utf_8_refuses_with_the_byte_replaced(
        build, kit):
    path, _tree, _made = build
    kit.settings_plan(code=1, stderr_hex=b"no settings \x97 here\n".hex())

    said = refused(path)

    assert "the check's settings could not be read: exit 1: no settings \ufffd here" in said
    assert kit.calls() == []


def test_a_settings_command_past_its_limit_refuses_and_records_nothing(build, kit,
                                                                       monkeypatch):
    path, _tree, _made = build
    monkeypatch.setattr(prechecking, "SETTINGS_TIMEOUT_S", 1.0)
    kit.settings_plan(sleep_s=30)

    assert "ran past its limit of 1 s" in refused(path)
    assert kit.calls() == []


# -- the config keys -----------------------------------------------------------------------

@pytest.mark.parametrize("body, key, words", [
    ('precheck = "g", precheck_run = "run"', "check.settings",
     "is missing, and precheck needs it"),
    ('precheck = "g", settings = "settings"', "check.precheck_run",
     "is missing, and precheck needs it"),
    ('precheck_run = "run", settings = "s"', "check.precheck",
     "is missing, and precheck_run needs it"),
    ('precheck = "g"', "check.precheck_run", "is missing, and precheck needs it"),
    ('precheck_run = "run"', "check.precheck", "is missing, and precheck_run needs it"),
    ('settings = "settings"', "check.precheck", "is missing, and settings needs it"),
    ('precheck = "g", precheck_run = "", settings = "s"', "check.precheck_run",
     "splits into no command"),
    ('precheck = "g", precheck_run = "r", settings = 3', "check.settings",
     "is not a command line"),
    ('precheck = "", precheck_run = "r", settings = "s"', "check.precheck",
     "splits into no command"),
    ('precheck = "g", precheck_run = "r", settings = "s", precheck_from = "abc"',
     "check.precheck_from", "not a commit written as 40 hex digits"),
    ('precheck = "g", precheck_run = "r", settings = "s", skip_passed = "yes"',
     "check.skip_passed", "is a string, not true or false"),
    ("skip_passed = true", "check.skip_passed",
     "hands on passes recorded under the settings fingerprint, which the table doesn't "
     "read"),
    (f'precheck_from = "{"a" * 40}"', "check.precheck_from",
     "names a commit for a pre-check the table doesn't run"),
    ('precheck = "g", precheck_run = "r", settings = "s", precheck_timeout_s = 0',
     "check.precheck_timeout_s", "is not a number of seconds"),
    ('precheck = "g", precheck_run = "r", settings = "s", precheck_timeout_s = 1.5',
     "check.precheck_timeout_s", "is not a number of seconds"),
    ("precheck_timeout_s = 30", "check.precheck_timeout_s",
     "sets a limit for a pre-check the table doesn't run"),
])
def test_the_pre_check_keys_come_together(body, key, words):
    error = refusal(project(f'check = {{ command = "make", {body} }}'))

    assert error.key == f"projects.proj-a.{key}" and words in error.problem


def test_a_table_with_the_pre_check_keys_is_accepted():
    assert settings.check_text(project(
        'check = { command = "make", precheck = "show --base {base}", '
        'precheck_run = "run --base {base} {part}", '
        f'settings = "settings --json", precheck_from = "{"a" * 40}", '
        "precheck_timeout_s = 60, skip_passed = true }")) is None


def test_the_settings_command_runs_under_the_table_s_limit(build, kit):
    path, _tree, _made = build
    kit.configure(extra=", precheck_timeout_s = 1")
    kit.settings_plan(sleep_s=30)

    assert "ran past its limit of 1 s" in refused(path)
    assert kit.calls() == []


# -- the line passes handed to it ---------------------------------------------------------

def line_pass(path: Path, *, commit: str, merge_base: str, **more) -> None:
    """Append a `check.ran` of B1 that passed here under this machine's fingerprint."""
    log.append(path, checking.RAN, {
        "stage": "B1", "step": "check", "commit": commit, "merge_base": merge_base,
        "argv": ["check"], "exit_code": 0, "duration_s": 1.0, "output": "check-0.log",
        "fingerprint": the_fingerprint(), **more}, by="coder")


def test_with_the_skip_on_the_part_s_command_is_handed_the_build_s_line_passes(
        build, kit, repo, monkeypatch):
    path, tree, _made = build
    monkeypatch.setenv(gitreads.PASSED_ENV, "a stray list")
    kit.configure(extra=", skip_passed = true")
    first, base = tree.rev(), repo.rev("main")
    line_pass(path, commit=first, merge_base=base)
    line_pass(path, commit=first, merge_base=base, exit_code=1)
    line_pass(path, commit=first, merge_base=base,
              fingerprint=the_fingerprint({"format": 1, "workers": 2}))
    tip = tree.commit("more.txt", "more work")
    line_pass(path, commit=tip, merge_base=base)

    prechecking.precheck(ROUND, "B1", by="coder")

    assert kit.calls()[-1]["passed"] == f"{tip}:{base}:clean,{first}:{base}:clean"
    assert "passed" not in of(path)[-1]


def test_with_the_skip_on_and_no_pass_the_list_is_empty(build, kit, monkeypatch):
    _path, _tree, _made = build
    monkeypatch.setenv(gitreads.PASSED_ENV, "a stray list")
    kit.configure(extra=", skip_passed = true")

    prechecking.precheck(ROUND, "B1", by="coder")

    assert kit.calls()[-1]["passed"] == ""


def test_with_the_skip_off_the_part_s_command_gets_no_list(build, kit, repo, monkeypatch):
    path, tree, _made = build
    monkeypatch.setenv(gitreads.PASSED_ENV, "a stray list")
    line_pass(path, commit=tree.rev(), merge_base=repo.rev("main"))

    prechecking.precheck(ROUND, "B1", by="coder")

    assert kit.calls()[-1]["passed"] is None


# -- the record ----------------------------------------------------------------------------

def test_the_events_are_kept_and_read_as_the_build_s_readings(build, kit):
    path, tree, _made = build
    kit.plan(part="static:renames", code=3, entry=None)
    prechecking.precheck(ROUND, "B1", by="coder")
    kit.plan(part="static:tags")
    prechecking.precheck(ROUND, "B1", by="coder")

    from moxi_rounds import builds

    state = states.fold(log.read(path))
    [one] = builds.builds(state)
    assert [reading.type for reading in one.readings] == [prechecking.STARTED,
                                                          prechecking.RAN]
    assert {reading.commit for reading in one.readings} == {tree.rev()}
