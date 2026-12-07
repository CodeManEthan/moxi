"""The list of passing checks a check is handed, `MOXI_ROUNDS_PASSED`, never reaches a
command rounds runs from the caller's environment: each command below is a recording one
that writes what it saw of the variable, run with a stray value in rounds' own
environment."""

from __future__ import annotations

import json
import os
import shlex
import stat
import sys
import textwrap
from pathlib import Path

import pytest

from moxi_rounds import (checking, ci, commissioning, finishing, gitreads, log, opening,
                         prechecking, queue_ci, rebuilding, serving)
from moxi_rounds import settings as own

from test_check import build  # noqa: F401 -- fixture
from test_finish_actions import ROUND, configure, ready, repo  # noqa: F401 -- fixtures

PY = sys.executable
#: A list such as rounds hands a check, naming a commit at which a package would stand.
STRAY = f"{'a' * 40}:{'b' * 40}:clean"
FLOW = ".github/workflows/ci.yml"

#: The recording command: `record.py LABEL OUT [TIP]` appends what it saw of the
#: variable to OUT, then prints what a command of its kind prints.
RECORD = textwrap.dedent("""
    import json, os, sys
    label, out = sys.argv[1], sys.argv[2]
    with open(out, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"label": label,
                             "passed": os.environ.get("MOXI_ROUNDS_PASSED")}) + "\\n")
    if label == "gate":
        print(json.dumps({"passed": True, "tip": sys.argv[3]}))
    elif label == "settings":
        print(json.dumps({"format": 1}))
    elif label == "part":
        print(json.dumps({"part": "static:tags", "entry": {"ok": True}, "owed": [],
                          "run": os.environ.get("MOXI_ROUNDS_PRECHECK_RUN")}))
    elif label == "status":
        print("[]")
    elif label == "ids":
        print(json.dumps([{"id": 11, "path": sys.argv[3]}]))
    else:
        print("ran")
""")


class Recorder:
    """The recording command's words for each label, and what each run of it saw."""

    def __init__(self, root: Path):
        self.script = root / "record.py"
        self.script.write_text(RECORD, encoding="utf-8")
        self.out = root / "seen.jsonl"

    def words(self, label: str, *more: str) -> list[str]:
        return [PY, str(self.script), label, str(self.out), *more]

    def line(self, label: str, *more: str) -> str:
        return shlex.join(self.words(label, *more))

    def seen(self) -> dict[str, list]:
        found: dict[str, list] = {}
        if self.out.exists():
            for line in self.out.read_text(encoding="utf-8").splitlines():
                one = json.loads(line)
                found.setdefault(one["label"], []).append(one["passed"])
        return found


@pytest.fixture
def recorder(tmp_path, monkeypatch) -> Recorder:
    """The recording command, with a stray list in this process's environment."""
    monkeypatch.setenv(gitreads.PASSED_ENV, STRAY)
    root = tmp_path / "recorder"
    root.mkdir()
    return Recorder(root)


def gated(recorder: Recorder, *, check: str | None = None, more: str = "") -> str:
    """proj-a's check table, with the gate, its settings and its parts' command all the
    recording command."""
    fields = {"command": check or recorder.line("check"),
              "precheck": recorder.line("gate", "{tip}"),
              "precheck_run": recorder.line("part"),
              "settings": recorder.line("settings")}
    table = ", ".join(f"{key} = {json.dumps(value)}" for key, value in fields.items())
    return f"[projects.proj-a]\ncheck = {{ {table} }}\n{more}"


def test_git_env_drops_the_variable_and_every_git_variable(monkeypatch):
    monkeypatch.setenv(gitreads.PASSED_ENV, STRAY)
    monkeypatch.setenv("GIT_DIR", "/elsewhere")
    monkeypatch.setenv("MOXI_ROUNDS_OTHER", "kept")

    env = gitreads.git_env()

    assert gitreads.PASSED_ENV not in env and "GIT_DIR" not in env
    assert env["MOXI_ROUNDS_OTHER"] == "kept"
    assert os.environ[gitreads.PASSED_ENV] == STRAY


def test_the_gate_its_settings_and_a_local_check_see_none(build, recorder, write_config):
    write_config(gated(recorder))

    assert checking.check(ROUND, "B1", by="coder").passed

    assert recorder.seen() == {"settings": [None], "gate": [None], "check": [None]}


def test_the_parts_command_sees_none(build, recorder, write_config):
    write_config(gated(recorder))

    done = prechecking.precheck(ROUND, "B1", by="coder")

    assert done.recorded is not None
    assert recorder.seen() == {"settings": [None], "part": [None]}


def test_a_command_step_of_the_users_own_sees_none(repo, recorder, write_config,
                                                    tmp_path, capsys):
    write_config(textwrap.dedent(f"""
        [flows.mine]
        steps = [
          {{ step = "build", by = "builder" }},
          {{ step = "staging", does = "command", before = "finish", by = "builder", argv = {json.dumps(recorder.words("step"))} }},
          {{ step = "finish", by = "builder" }},
        ]
    """))
    opening.open_round(ROUND, description="a placeholder round", by="planner", flow="mine")
    path = log.round_log(tmp_path / "notes" / "rounds" / "a-round")
    log.append(path, "stage.declared",
               {"id": "B1", "repo": "proj-a", "branch": "work", "after": []}, by="planner")
    made = commissioning.commission(ROUND, "B1", builder="coder", by="planner")
    type(repo)(made.worktree).commit("work.txt", "the work")

    assert checking.check(ROUND, "B1", by="coder", step="staging").passed

    assert recorder.seen() == {"step": [None]}


def ci_table(recorder: Recorder) -> str:
    return (f"ci = {{ workflows = [{json.dumps(FLOW)}], "
            f"local = {{ command = {json.dumps(recorder.line('local'))} }}, "
            f"status = {json.dumps(recorder.words('status'))}, "
            f"ids = {json.dumps(recorder.words('ids', FLOW))}, remote = \"origin\" }}\n")


def test_a_check_by_ci_its_push_local_part_and_reads_see_none(build, recorder, repo,
                                                              write_config):
    hooks = Path(repo.git("rev-parse", "--git-common-dir"))
    hooks = (hooks if hooks.is_absolute() else repo.root / hooks) / "hooks"
    hooks.mkdir(exist_ok=True)
    hook = hooks / "pre-push"
    hook.write_text("#!/bin/sh\nexec " + shlex.join(
        [Path(PY).as_posix(), recorder.script.as_posix(), "push",
         recorder.out.as_posix()]) + "\n", encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IXUSR)
    write_config(gated(recorder, more=ci_table(recorder)))

    checking.check(ROUND, "B1", by="coder")

    assert recorder.seen() == {"settings": [None], "gate": [None], "push": [None],
                               "local": [None], "ids": [None], "status": [None]}


def test_the_landers_local_part_sees_none(recorder, repo, write_config, tmp_path):
    write_config(f"[projects.proj-a]\ncheck = {{ command = \"true\" }}\n"
                 + ci_table(recorder))
    found = ci.declared(own.load(), "proj-a")

    ran = queue_ci.QueueCi(found, local_log=tmp_path / "local.log").local(
        repo.root, dict(round=ROUND, stage="B1", repo="proj-a", base=repo.rev("main")))

    assert ran.exit_code == 0
    assert recorder.seen() == {"local": [None]}


def test_a_lanes_far_side_preflight_sees_none(recorder, tmp_path):
    assert serving.preflight([recorder.line("preflight")], tmp_path) is None

    assert recorder.seen() == {"preflight": [None]}


def test_a_lanes_far_side_run_sees_none(recorder, tmp_path, fenced):
    from moxi_rounds import check_line

    fields = dict(check_line.me(), round=ROUND, stage="B1", step="check", repo="proj-a")
    with check_line.slot(checking.lock_file(), fields) as taken:
        code, _duration_s = checking.run_held(taken, recorder.words("far"), cwd=tmp_path,
                                              output=tmp_path / "far.log", timeout_s=60)

    assert code == 0 and recorder.seen() == {"far": [None]}


def test_finish_s_command_sees_none(ready, recorder, configure):
    action = {"do": "command", "id": "say", "argv": recorder.words("finish")}
    configure('{ do = "merge" }', "{ " + ", ".join(
        f"{key} = {json.dumps(value)}" for key, value in action.items()) + " }")

    finishing.finish(ROUND, "B1", by="coder")

    assert recorder.seen() == {"finish": [None]}


def test_a_rebuild_s_commands_see_none(recorder, repo):
    failed, _output = rebuilding.run_commands(
        repo.root, {"commands": [recorder.line("rebuild")], "timeout_s": 60})

    assert failed is None and recorder.seen() == {"rebuild": [None]}
