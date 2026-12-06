"""A scoped check's package pick, its records, and its non-fatal failures."""

from __future__ import annotations

import json
import shlex
import sys
from pathlib import Path

import pytest
from test_check import (  # noqa: F401 -- fixtures
    ROUND,
    STEPPED,
    build,
    ran,
    repo,
    stepped,
)

from moxi_rounds import check_line, checking, ci

PY = sys.executable
PASS = shlex.join([PY, "-c", "print('the check passed')"])


def configure(write_config, *, pick: str | None, timeout_s: float | None = None,
              pick_dir: str | None = None) -> None:
    """Declare a queue project's full and scoped checks, with `pick` when given."""
    pick_text = ""
    if pick is not None:
        fields = [f"command = {json.dumps(pick)}"]
        if timeout_s is not None:
            fields.append(f"timeout_s = {timeout_s}")
        if pick_dir is not None:
            fields.append(f"folder = {json.dumps(pick_dir)}")
        pick_text = ", pick = { " + ", ".join(fields) + " }"
    write_config(
        "[projects.proj-a]\nland = \"queue\"\n"
        f"check = {{ command = {json.dumps(PASS)}, scoped = {json.dumps(PASS)}"
        f"{pick_text} }}\n")


def test_a_scoped_check_records_its_pick(
        build, repo, write_config, monkeypatch, tmp_path):
    path, tree, made = build
    observed = tmp_path / "pick.json"
    script = tmp_path / "pick.py"
    script.write_text(
        "import json, os, pathlib, sys\n"
        "pathlib.Path(sys.argv[1]).write_text(json.dumps("
        "{'cwd': os.getcwd(), 'base': sys.argv[2]}))\n"
        "print(json.dumps({'packages': ['a', 'b']}))\n",
        encoding="utf-8")
    command = shlex.join([PY, str(script), str(observed), "{base}"])
    configure(write_config, pick=command, pick_dir="packages/{name}")
    tickets: list[dict] = []
    holders: list[dict] = []
    original_take = check_line.take
    original_write_holder = check_line.write_holder

    def take(lock_path, fields):
        assert observed.exists(), "the pick runs before the check takes its ticket"
        tickets.append(dict(fields))
        return original_take(lock_path, fields)

    def write_holder(lock_path, fields):
        holders.append(dict(fields))
        return original_write_holder(lock_path, fields)

    monkeypatch.setattr(check_line, "take", take)
    monkeypatch.setattr(check_line, "write_holder", write_holder)

    assert checking.check(ROUND, "B1", by="coder").passed

    assert json.loads(observed.read_text(encoding="utf-8")) == {
        "cwd": str(made.worktree), "base": repo.rev("main")}
    expected = {"pick": ["a", "b"], "pick_folder": "packages/{name}"}
    assert {key: tickets[0][key] for key in expected} == expected
    assert {key: holders[0][key] for key in expected} == expected
    [event] = ran(path)
    assert {key: event[key] for key in expected} == expected
    assert event["commit"] == tree.rev()


@pytest.mark.parametrize(("code", "timeout_s", "why"), [
    ("raise SystemExit(1)", None, "exited 1"),
    ("import time; time.sleep(1)", 0.01, "ran past its limit of 0.01 s"),
    ("print('not json')", None, "printed no JSON object"),
    ('print(\'{"not_packages": []}\')', None, "printed no packages list"),
])
def test_a_pick_that_fails_is_said_once_and_the_check_runs(
        code, timeout_s, why, build, write_config, monkeypatch):
    path, _tree, _made = build
    command = shlex.join([PY, "-c", code])
    configure(write_config, pick=command, timeout_s=timeout_s)
    calls = 0
    original = ci.run_packages

    def run_packages(*args, **kwargs):
        nonlocal calls
        calls += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(ci, "run_packages", run_packages)
    said: list[str] = []

    assert checking.check(ROUND, "B1", by="coder", say=said.append).passed

    assert calls == 1
    assert said == [f"the pick could not be read ({why}); this check's need is its "
                    "repo's figure"]
    [event] = ran(path)
    assert "pick" not in event and "pick_folder" not in event


def test_a_full_check_and_a_project_with_no_pick_run_no_pick(
        build, write_config, tmp_path):
    path, _tree, _made = build
    marker = tmp_path / "pick-ran"
    command = shlex.join([PY, "-c", f"from pathlib import Path; "
                            f"Path({str(marker)!r}).write_text('ran')"])
    configure(write_config, pick=command)

    assert checking.check(ROUND, "B1", by="coder", full=True).passed
    assert not marker.exists()

    configure(write_config, pick=None)
    assert checking.check(ROUND, "B1", by="coder").passed
    assert not marker.exists()
    assert all("pick" not in event and "pick_folder" not in event for event in ran(path))


def test_a_command_step_runs_no_pick(stepped, write_config, tmp_path):
    path, _tree, _made, script = stepped("print('staged')")
    marker = tmp_path / "pick-ran"
    command = shlex.join([PY, "-c", f"import json; from pathlib import Path; "
                            f"Path({str(marker)!r}).write_text('ran'); "
                            "print(json.dumps({'packages': ['a']}))"])
    write_config(
        STEPPED.format(argv=json.dumps([PY, str(script)]), limit="")
        + "[projects.proj-a]\nland = \"queue\"\n"
        f"check = {{ command = {json.dumps(PASS)}, scoped = {json.dumps(PASS)}, "
        f"pick = {{ command = {json.dumps(command)} }} }}\n")

    assert checking.check(ROUND, "B1", by="coder", step="staging").passed
    assert not marker.exists()
    [event] = ran(path)
    assert event["step"] == "staging" and "pick" not in event

    assert checking.check(ROUND, "B1", by="coder").passed
    assert marker.exists()
    assert ran(path)[-1]["pick"] == ["a"]
