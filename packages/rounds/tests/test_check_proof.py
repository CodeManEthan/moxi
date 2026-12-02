"""Commit proof read before a build's check runs."""

from __future__ import annotations

import json
import shlex
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi_rounds import checking, commissioning, log, opening, proof_gate
from moxi_rounds.cli import main
from moxi_rounds.errors import Refused

ROUND = "proj-a/a-round"
PY = sys.executable


@pytest.fixture
def repo(git_repo, tmp_path):
    from moxi import cli

    assert cli.main(["projects", "add", "proj-a", "--root", str(git_repo.root)]) == 0
    assert cli.main(["projects", "set", "proj-a", "--notes-root",
                     str(tmp_path / "notes")]) == 0
    return git_repo


@pytest.fixture
def declare(write_config, tmp_path):
    def set_check(code: str) -> Path:
        script = tmp_path / "check.py"
        script.write_text(textwrap.dedent(code), encoding="utf-8")
        command = shlex.join([PY, str(script)])
        write_config(f"[projects.proj-a]\ncheck = {{ command = {json.dumps(command)} }}\n")
        return script

    return set_check


@pytest.fixture
def build(repo, tmp_path, capsys):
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


def _commit(commit: str, *, proved: bool, fix: str = ""):
    return SimpleNamespace(commit=commit, proved=proved, fix=fix)


def _proof(*, present: bool = True, problem: str | None = None, commits=()):
    commits = tuple(commits)
    return SimpleNamespace(present=present, problem=problem, commits=commits,
                           unproved=tuple(one for one in commits if not one.proved))


def _api(monkeypatch, answer):
    calls = []

    def read(worktree, range_):
        calls.append((worktree, range_))
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(proof_gate, "_repo_api",
                        lambda: SimpleNamespace(proof=read))
    return calls


def _marker(declare, tmp_path) -> Path:
    marker = tmp_path / "ran"
    declare(f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')")
    return marker


def _ran(path: Path) -> list[dict]:
    return [one for one in log.read(path) if one["type"] == "check.ran"]


def test_two_unproved_commits_refuse_before_the_check_runs(
        build, declare, repo, tmp_path, monkeypatch):
    path, tree, _made = build
    marker = _marker(declare, tmp_path)
    commits = (_commit("1" * 40, proved=False, fix="fix the first"),
               _commit("2" * 40, proved=False, fix="fix the second"))
    calls = _api(monkeypatch, _proof(commits=commits))

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    assert [(one.reason, one.fix) for one in caught.value.unmet] == [
        ("the commit 111111111111 has no commit proof", "fix the first"),
        ("the commit 222222222222 has no commit proof", "fix the second")]
    assert calls == [(tree.root, f"{repo.rev('main')}..{tree.rev()}")]
    assert not marker.exists() and _ran(path) == []


def test_a_proved_range_runs_the_check(build, declare, tmp_path, monkeypatch):
    path, _tree, _made = build
    marker = _marker(declare, tmp_path)
    _api(monkeypatch, _proof(commits=(_commit("1" * 40, proved=True),)))

    checking.check(ROUND, "B1", by="coder")

    assert marker.read_text() == "ran" and len(_ran(path)) == 1


def test_a_repo_without_the_piece_runs_the_check(
        build, declare, tmp_path, monkeypatch):
    path, _tree, _made = build
    marker = _marker(declare, tmp_path)
    _api(monkeypatch, _proof(present=False))

    checking.check(ROUND, "B1", by="coder")

    assert marker.exists() and len(_ran(path)) == 1


def test_a_proof_problem_refuses_with_its_command(
        build, declare, tmp_path, monkeypatch):
    path, _tree, _made = build
    marker = _marker(declare, tmp_path)
    problem = ("commit proof needs repo/commit-proof-record; add it with: "
               "moxi repo git-hooks add work repo/commit-proof")
    _api(monkeypatch, _proof(problem=problem))

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    [unmet] = caught.value.unmet
    assert unmet.reason == problem
    assert unmet.fix == "moxi repo git-hooks add work repo/commit-proof"
    assert not marker.exists() and _ran(path) == []


def test_the_real_repo_api_refuses_an_unproved_commit_before_the_check(
        build, declare, tmp_path):
    from moxi import modules

    found = modules.load("repo", interface=2)
    assert found.ok, found
    repo_api = found.api
    path, tree, _made = build
    marker = _marker(declare, tmp_path)
    repo_api.add(tree.root, repo_api.COMMIT_PROOF)
    unproved = tree.root / "unproved.txt"
    unproved.write_text("unproved\n", encoding="utf-8")
    tree.git("add", "--", unproved.name)
    tree.git("commit", "-q", "--no-verify", "-m", "unproved")

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    [unmet] = caught.value.unmet
    assert unmet.reason == f"the commit {tree.rev()[:12]} has no commit proof"
    assert "git commit --amend" in unmet.fix
    assert not marker.exists() and _ran(path) == []


def test_an_absent_repo_module_runs_the_check(
        build, declare, tmp_path, monkeypatch):
    path, _tree, _made = build
    marker = _marker(declare, tmp_path)
    monkeypatch.setattr(proof_gate, "_repo_api", lambda: None)

    checking.check(ROUND, "B1", by="coder")

    assert marker.exists() and len(_ran(path)) == 1


def test_a_failed_proof_read_refuses_before_the_check_runs(
        build, declare, tmp_path, monkeypatch):
    path, _tree, _made = build
    marker = _marker(declare, tmp_path)
    _api(monkeypatch, RuntimeError("the record is torn"))

    with pytest.raises(Refused) as caught:
        checking.check(ROUND, "B1", by="coder")

    [unmet] = caught.value.unmet
    assert unmet.reason == "the commit proof could not be read: the record is torn"
    assert unmet.fix == "moxi doctor repo"
    assert not marker.exists() and _ran(path) == []


def test_the_command_prints_each_unproved_commit_fix(
        build, declare, tmp_path, monkeypatch, capsys):
    path, _tree, _made = build
    marker = _marker(declare, tmp_path)
    commits = (_commit("a" * 40, proved=False, fix="repair alpha"),
               _commit("b" * 40, proved=False, fix="repair beta"))
    _api(monkeypatch, _proof(commits=commits))

    assert main(["check", ROUND, "B1"]) == 3

    output = capsys.readouterr().err
    assert "repair alpha" in output and "repair beta" in output
    assert not marker.exists() and _ran(path) == []
