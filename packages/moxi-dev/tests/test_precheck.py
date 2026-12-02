"""The stateless moxi-dev pre-check command."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from moxi_dev import check, durations, precheck, scope
from test_check import Runs, commit_file, git, repo  # noqa: F401 -- the repo fixture


def identity(root: Path) -> tuple[str, str]:
    return (git(root, "rev-parse", "HEAD").strip(),
            git(root, "merge-base", "main", "HEAD").strip())


def handed(root: Path, packages: tuple[str, ...] = ()) -> list[dict]:
    tip, base = identity(root)
    found = [{"base": base, "commit": tip,
              "entry": {"base": base, "kind": "static", "ok": True, "step": step},
              "part": f"static:{step}"} for step in check.STATIC_STEPS]
    found.append({"base": base, "commit": tip,
                  "entry": {"base": base, "kind": "stamps", "ok": True},
                  "part": "stamps"})
    found.append({"base": base, "commit": tip,
                  "entry": {"base": base, "kind": "lint", "ok": True,
                            "packages": [{"commands": 2, "ok": True, "package": package}
                                         for package in packages]},
                  "part": "lint"})
    return found


def part(root: Path, part_id: str, entry: dict) -> dict:
    tip, base = identity(root)
    return {"base": base, "commit": tip, "entry": {"base": base, **entry}, "part": part_id}


def test_the_plan_uses_the_touched_pick_and_a_complete_join_passes(repo):
    commit_file(repo, "packages/sessions/src/moxi_sessions/change.py")
    given = handed(repo, ("sessions",))
    given.append(part(repo, "tests:sessions:1/1",
                      {"browser": "none", "kind": "tests", "ok": True,
                       "package": "sessions", "selected": 12, "shard": "1/1"}))
    found = precheck.plan(repo, "main", given)
    assert found.packages == ("sessions",) and found.owed == ()


def test_duration_planning_uses_a_power_of_two_and_a_cut_shard_splits(repo, monkeypatch):
    commit_file(repo, "packages/sessions/src/moxi_sessions/change.py")
    run = durations.PackageRun(tiers="plain", tests={"a": {"call": 100.0}})
    monkeypatch.setattr(precheck, "_latest_duration", lambda root, package: run)
    monkeypatch.setenv(scope.WORKERS_ENV, "2")
    given = handed(repo, ("sessions",))
    planned = precheck.plan(repo, "main", given, bound_s=100)
    assert [one.id for one in planned.owed] == ["tests:sessions:1/2", "tests:sessions:2/2"]
    given.append(part(repo, "tests:sessions:1/2",
                      {"browser": "none", "cut": True, "kind": "tests", "ok": False,
                       "package": "sessions", "selected": 20, "shard": "1/2"}))
    split = precheck.plan(repo, "main", given, bound_s=100)
    assert [one.id for one in split.owed] == ["tests:sessions:2/2",
                                              "tests:sessions:1/4",
                                              "tests:sessions:3/4"]


def test_a_one_test_cut_and_an_unsplittable_cut_run_detached(repo):
    commit_file(repo, "packages/sessions/src/moxi_sessions/change.py")
    given = handed(repo, ("sessions",))
    given.append(part(repo, "tests:sessions:1/1",
                      {"browser": "none", "cut": True, "kind": "tests", "ok": False,
                       "package": "sessions", "selected": 1, "shard": "1/1"}))
    planned = precheck.plan(repo, "main", given)
    assert planned.owed == (precheck.Part("tests:sessions:1/1", "tests", "sessions",
                                          "1/1", detached=True),)
    given = handed(repo, ("sessions",))
    given[0]["entry"].update(ok=False, cut=True)
    planned = precheck.plan(repo, "main", given)
    assert planned.owed[0] == precheck.Part("static:tags", "static", detached=True)


def test_show_codes_passed_owed_dirty_and_bad_parts(repo, capsys):
    assert precheck.show(repo, "main", handed(repo), json_output=True) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True
    assert precheck.show(repo, "main", [], json_output=True) == 1
    assert json.loads(capsys.readouterr().out)["owed"]
    (repo / "dirty").write_text("x")
    assert precheck.show(repo, "main", [], json_output=True) == 2
    assert "commit or stash" in json.loads(capsys.readouterr().out)["why"]


def test_settings_names_every_fingerprint_reading(repo, monkeypatch):
    commit_file(repo, "uv.lock", "lock\n")
    monkeypatch.setattr(precheck.cap, "memory_setting",
                        lambda env, workers: (scope.Figures(workers, 1000, 1200), None))
    monkeypatch.setattr(check, "DIST_ARGS", ("--dist", "worksteal"))
    monkeypatch.setattr(check, "cpu_count", lambda: 8)
    first = precheck.settings(repo, {})
    assert first == {"dist": ["--dist", "worksteal"],
                     "extras": ["--all-packages", "--all-extras", "--all-groups"],
                     "format": 1,
                     "lock": first["lock"],
                     "memory": {"high_mib": 1000, "max_mib": 1200},
                     "python": first["python"], "tiers": "", "workers": 8}
    (repo / "uv.lock").write_text("changed")
    assert precheck.settings(repo, {})["lock"] != first["lock"]
    assert precheck.settings(repo, {scope.WORKERS_ENV: "3"})["workers"] == 3


def test_run_echoes_the_rounds_id_and_null_when_it_is_unset(repo, monkeypatch, capsys):
    def fake(context_path, root, selected):
        context = precheck._read_json(context_path)
        entry = {"base": context["base"], "cut": False, "kind": selected.kind,
                 "ok": True, "step": selected.id.split(":", 1)[-1]}
        body = {"entry": entry, "part": selected.id, "run": context["run"]}
        precheck._write_json(precheck._result_path(root, selected.id), body)
        return 0, body

    monkeypatch.setattr(precheck, "_run_capped", fake)
    monkeypatch.setenv(precheck.RUN_ENV, "abc123")
    assert precheck.run(repo, "main", [], "next", bound_s=10, json_output=True) == 0
    body = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert body["run"] == "abc123" and body["part"] == "static:tags"
    monkeypatch.delenv(precheck.RUN_ENV)
    assert precheck.run(repo, "main", [], "next", bound_s=10, json_output=True) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["run"] is None


def test_a_second_run_is_refused_and_part_file_names_are_portable(repo):
    selected = precheck.Part("tests:rounds:2/4", "tests", "rounds", "2/4")
    precheck._reserve(repo, selected, None, detached=False)
    with pytest.raises(precheck.PrecheckError, match="already runs"):
        precheck._reserve(repo, selected, None, detached=False)
    assert precheck._file_name(selected.id) == "tests.rounds.2of4"
    assert precheck._log_path(repo, selected.id).name == "tests.rounds.2of4.log"


def test_wait_keeps_the_detached_run_id_and_reports_a_running_part(repo, capsys):
    selected = precheck.Part("static:tags", "static", detached=True)
    precheck._write_json(precheck._active_path(repo),
                         {"detached": True, "part": selected.id, "pid": os.getpid(),
                          "run": "started"})
    assert precheck._wait(repo, "main", [], bound_s=10, json_output=True) == 3
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["run"] == "started"
    precheck._write_json(precheck._active_path(repo),
                         {"detached": True, "part": selected.id, "pid": 2**30,
                          "run": "started"})
    precheck._write_json(precheck._result_path(repo, selected.id),
                         {"entry": {"base": identity(repo)[1], "kind": "static",
                                    "ok": True, "step": "tags"},
                          "part": selected.id, "run": "started"})
    assert precheck._wait(repo, "main", [], bound_s=10, json_output=True) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["run"] == "started"
    assert not precheck._active_path(repo).exists()


def test_a_dead_detached_run_does_not_block_a_hand_run(repo):
    selected = precheck.Part("static:tags", "static", detached=True)
    precheck._write_json(precheck._active_path(repo),
                         {"detached": True, "part": selected.id, "pid": 2**30,
                          "run": "old"})
    precheck._reserve(repo, selected, None, detached=True)
    assert precheck._read_json(precheck._active_path(repo))["run"] is None


def test_a_tip_that_moves_while_a_part_runs_keeps_no_result(repo, monkeypatch):
    def move(context_path, root, selected):
        context = precheck._read_json(context_path)
        entry = {"base": context["base"], "kind": selected.kind, "ok": True,
                 "step": "tags"}
        body = {"entry": entry, "part": selected.id, "run": context["run"]}
        precheck._write_json(precheck._result_path(root, selected.id), body)
        commit_file(root, "moved", "moved\n")
        return 0, body

    monkeypatch.setattr(precheck, "_run_capped", move)
    with pytest.raises(precheck.PrecheckError, match="tip or worktree changed"):
        precheck.run(repo, "main", [], "next", bound_s=10, json_output=True)
    assert not precheck._result_path(repo, "static:tags").exists()


def test_show_and_settings_write_nothing(repo, monkeypatch, capsys):
    commit_file(repo, "uv.lock", "lock\n")
    before = set(repo.rglob("*"))
    assert precheck.show(repo, "main", handed(repo), json_output=True) == 0
    capsys.readouterr()
    monkeypatch.setattr(precheck.cap, "memory_setting",
                        lambda env, workers: (scope.Figures(workers, 1000, 1200), None))
    precheck.settings(repo, {})
    assert set(repo.rglob("*")) == before
