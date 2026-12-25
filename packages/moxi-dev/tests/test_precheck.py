"""The stateless moxi-dev pre-check command."""

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from moxi import proc
from moxi_dev import cap, check, durations, gitcalls, passes, precheck, scope, testing
from test_check import (  # noqa: F401 -- the repo fixture
    LOG, Runs, commit_file, git, program, released_since, repo, run_check, silent)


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


def ended_holder() -> dict:
    """The pid and start of a real process that has ended."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])
    found = proc.identity(child.pid)
    child.wait()
    assert found is not None
    return {"pid": child.pid, "started": found.started}


def capped(code: int = 0, memory: str = "not capped (test)", signum: int | None = None
           ) -> cap.Capped:
    return cap.Capped(code=code, memory=memory, figures=None, signum=signum)


def fake_part(*, ok: bool = True):
    """A `_run_capped` stand-in that writes a static part's result as the inner does."""
    def fake(context_path, root, selected):
        context = precheck._read_json(context_path)
        entry = {"base": context["base"], "cut": False, "kind": selected.kind,
                 "ok": ok, "step": selected.id.split(":", 1)[-1]}
        body = {"entry": entry, "part": selected.id, "run": context["run"],
                "tip": context["tip"]}
        precheck._write_json(precheck._result_path(root, selected.id), body)
        return capped(0 if ok else 1), body
    return fake


def last_object(out: str) -> dict:
    return json.loads(out.strip().splitlines()[-1])


# --- the plan --------------------------------------------------------------------------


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


def test_a_plan_with_only_empty_shards_owes_the_package_with_or_without_a_bound(
        repo, monkeypatch):
    commit_file(repo, "packages/sessions/src/moxi_sessions/change.py")
    run = durations.PackageRun(tiers="plain", tests={"a": {"call": 100.0}})
    monkeypatch.setattr(precheck, "_latest_duration", lambda root, package: run)
    monkeypatch.setenv(scope.WORKERS_ENV, "2")
    given = handed(repo, ("sessions",))
    for k in (1, 2):
        given.append(part(repo, f"tests:sessions:{k}/2",
                          {"browser": "none", "kind": "tests", "ok": True,
                           "package": "sessions", "selected": 0, "shard": f"{k}/2"}))
    fallback = precheck.Part("tests:sessions:1/1", "tests", "sessions", "1/1")
    assert precheck.plan(repo, "main", given, bound_s=100).owed == (fallback,)
    assert precheck.plan(repo, "main", given).owed == (fallback,)

    given = handed(repo, ("sessions",))
    given.append(part(repo, "tests:sessions:1/1",
                      {"browser": "none", "kind": "tests", "ok": True,
                       "package": "sessions", "selected": 0, "shard": "1/1"}))
    assert precheck.plan(repo, "main", given, bound_s=100).owed == ()
    assert precheck.plan(repo, "main", given).owed == ()


@pytest.mark.parametrize("selected", [1, 0, None, "missing"])
def test_a_cut_shard_that_cannot_split_and_an_unsplittable_cut_run_detached(repo, selected):
    commit_file(repo, "packages/sessions/src/moxi_sessions/change.py")
    given = handed(repo, ("sessions",))
    entry = {"browser": "none", "cut": True, "kind": "tests", "ok": False,
             "package": "sessions", "selected": selected, "shard": "1/1"}
    if selected == "missing":
        del entry["selected"]
    given.append(part(repo, "tests:sessions:1/1", entry))
    planned = precheck.plan(repo, "main", given)
    assert planned.owed == (precheck.Part("tests:sessions:1/1", "tests", "sessions",
                                          "1/1", detached=True),)
    given = handed(repo, ("sessions",))
    given[0]["entry"].update(ok=False, cut=True)
    planned = precheck.plan(repo, "main", given)
    assert planned.owed[0] == precheck.Part("static:tags", "static", detached=True)


@pytest.mark.parametrize("entry", [{"ok": True}, {"ok": False},
                                   {"ok": False, "cut": True}])
def test_a_recorded_part_for_a_step_the_check_has_not_still_reads_and_is_not_owed(
        repo, capsys, entry):
    assert "renames" not in check.STATIC_STEPS
    given = handed(repo)
    given.append(part(repo, "static:renames", {"kind": "static", "step": "renames", **entry}))
    assert precheck.plan(repo, "main", given).owed == ()
    assert precheck.show(repo, "main", given, json_output=True) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True
    owing = [one for one in given if one["part"] != "static:tags"]
    with pytest.raises(precheck.PrecheckError, match="does not owe"):
        precheck.run(repo, "main", owing, "static:renames", bound_s=None,
                     json_output=False)


def test_a_plan_with_a_step_the_record_has_no_part_for_owes_that_step(repo, monkeypatch):
    """A record made by this plan, read by a plan whose step list holds one more step:
    that step is owed, and the record's own parts still read as passed."""
    given = handed(repo)
    monkeypatch.setattr(check, "STATIC_STEPS", (*check.STATIC_STEPS[:4], "renames",
                                                *check.STATIC_STEPS[4:]))
    assert precheck.plan(repo, "main", given).owed == (
        precheck.Part("static:renames", "static"),)


# --- show ------------------------------------------------------------------------------


def test_show_codes_passed_owed_dirty_and_bad_parts(repo, capsys):
    assert precheck.show(repo, "main", handed(repo), json_output=True) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True
    assert precheck.show(repo, "main", [], json_output=True) == 1
    assert json.loads(capsys.readouterr().out)["owed"]
    (repo / "dirty").write_text("x")
    assert precheck.show(repo, "main", [], json_output=True) == 2
    body = json.loads(capsys.readouterr().out)
    assert "commit or stash" in body["why"] and body["passed"] is False
    assert body["fix"].startswith("commit or stash")


def test_show_names_the_base_given_and_commands_a_hand_can_run(repo, capsys):
    commit_file(repo, "packages/sessions/src/moxi_sessions/one.py")
    git(repo, "branch", "mark")
    commit_file(repo, "packages/sessions/src/moxi_sessions/two.py")
    mark = git(repo, "rev-parse", "mark").strip()
    assert precheck.show(repo, "mark", [], json_output=True) == 1
    body = json.loads(capsys.readouterr().out)
    assert body["base"] == mark
    commands = [one["command"] for one in body["owed"]]
    assert commands and all(f"--base {mark}" in command for command in commands)
    assert all("--parts" not in command for command in commands)
    assert commands[0].startswith("uv run --locked moxi-dev precheck run next")
    assert f"uv run --locked moxi-dev precheck show --base {mark} exits 0" in body["fix"]
    assert "--parts" not in body["fix"]
    assert precheck.show(repo, "mark", [], json_output=False) == 1
    out = capsys.readouterr().out
    assert f"next: uv run --locked moxi-dev precheck run next --base {mark}\n" in out


def test_show_json_prints_an_object_whenever_it_cannot_tell(repo, tmp_path, monkeypatch,
                                                           capsys):
    assert precheck.show(repo, "no-such-rev", [], json_output=True) == 2
    body = json.loads(capsys.readouterr().out)
    assert "no merge base" in body["why"] and "--base" in body["fix"]
    assert "stash" not in body["fix"]

    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "stdin", io.StringIO("not json\n"))
    assert precheck.main(["show", "--json", "--parts", "-"]) == 2
    body = json.loads(capsys.readouterr().out)
    assert body["passed"] is False and "line 1 is not JSON" in body["why"]
    assert "--parts -" in body["fix"]

    elsewhere = tmp_path / "not-git"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    assert precheck.main(["show", "--json"]) == 2
    body = json.loads(capsys.readouterr().out)
    assert "not in a git checkout" in body["why"] and "git checkout" in body["fix"]


# --- settings --------------------------------------------------------------------------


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


def test_settings_memory_follows_the_cap_figures(repo, monkeypatch):
    commit_file(repo, "uv.lock", "lock\n")
    monkeypatch.setattr(precheck.cap.scope, "skip_reason", lambda found, host: None)
    monkeypatch.setattr(precheck.cap.scope, "find_host", lambda system: "host")
    one = precheck.settings(repo, {scope.MEMORY_HIGH_ENV: "4000",
                                   scope.MEMORY_MAX_ENV: "5000"})
    other = precheck.settings(repo, {scope.MEMORY_HIGH_ENV: "4000",
                                     scope.MEMORY_MAX_ENV: "6000"})
    assert one["memory"] == {"high_mib": 4000, "max_mib": 5000}
    assert other["memory"] == {"high_mib": 4000, "max_mib": 6000}


def test_settings_hold_the_python_the_project_asks_for_and_the_tiers_the_check_sets(
        repo, monkeypatch):
    commit_file(repo, "uv.lock", "lock\n")
    monkeypatch.setattr(precheck.cap, "memory_setting",
                        lambda env, workers: (None, "test"))
    before = precheck.settings(repo, {})
    assert before["python"] == check.PYTHON
    # The check's environment, once lint has made it, changes nothing.
    env_dir = repo / check.ENV_DIR
    env_dir.mkdir(parents=True)
    (env_dir / "pyvenv.cfg").write_text(
        "home = /x/bin\nimplementation = CPython\nuv = 0.13.7\nversion_info = 3.12.13\n"
        "include-system-site-packages = false\n")
    assert precheck.settings(repo, {}) == before
    # The caller's tiers never reach a suite, so they don't change the settings.
    assert precheck.settings(repo, {testing.TIERS_ENV: "all"})["tiers"] == ""
    steps = check._Steps(repo, check.load_workspace(repo), ["-n", "1"], {}, Runs(),
                         lambda *a: [], check.Result(), changed=["a"])
    work = repo / "work"
    work.mkdir()
    assert steps.selection_env(work).get(testing.TIERS_ENV, "") == \
        precheck.settings(repo, {})["tiers"]


# --- run and wait ----------------------------------------------------------------------


def test_run_echoes_the_rounds_id_and_null_when_it_is_unset(repo, monkeypatch, capsys):
    monkeypatch.setattr(precheck, "_run_capped", fake_part())
    monkeypatch.setenv(precheck.RUN_ENV, "abc123")
    assert precheck.run(repo, "main", [], "next", bound_s=10, json_output=True) == 0
    body = last_object(capsys.readouterr().out)
    assert body["run"] == "abc123" and body["part"] == "static:tags"
    monkeypatch.delenv(precheck.RUN_ENV)
    assert precheck.run(repo, "main", [], "next", bound_s=10, json_output=True) == 0
    assert last_object(capsys.readouterr().out)["run"] is None


def test_a_second_run_is_refused_and_part_file_names_are_portable(repo):
    selected = precheck.Part("tests:rounds:2/4", "tests", "rounds", "2/4")
    precheck._reserve(repo, selected, None, detached=False)
    with pytest.raises(precheck.PrecheckError, match="already runs"):
        precheck._reserve(repo, selected, None, detached=False)
    assert precheck._file_name(selected.id) == "tests.rounds.2of4"
    assert precheck._log_path(repo, selected.id).name == "tests.rounds.2of4.log"


def test_liveness_is_the_pid_and_its_start():
    me = precheck._holder(os.getpid())
    assert precheck._alive(me)
    assert not precheck._alive(ended_holder())
    assert not precheck._alive({**me, "started": me["started"] - 3600})   # a reused pid
    assert not precheck._alive({"pid": os.getpid()})                     # no start read


def test_a_dead_detached_run_does_not_block_a_hand_run(repo):
    selected = precheck.Part("static:tags", "static", detached=True)
    precheck._write_json(precheck._active_path(repo),
                         {"detached": True, "part": selected.id, "run": "old",
                          **ended_holder()})
    precheck._reserve(repo, selected, None, detached=True)
    assert precheck._read_json(precheck._active_path(repo))["run"] is None


def start_detached(root: Path, part_id: str, run_id: str, holder: dict) -> None:
    precheck._write_json(precheck._active_path(root),
                         {"detached": True, "part": part_id, "run": run_id, **holder})
    precheck._write_json(precheck._detached_path(root),
                         {"part": part_id, "run": run_id, "tip": identity(root)[0]})


def write_result(root: Path, part_id: str, run_id: str | None, *, ok: bool = True,
                 tip: str | None = None) -> None:
    precheck._write_json(precheck._result_path(root, part_id),
                         {"entry": {"base": identity(root)[1], "kind": "static", "ok": ok,
                                    "step": part_id.split(":", 1)[1]},
                          "part": part_id, "run": run_id,
                          "tip": tip or identity(root)[0]})


def test_wait_reports_a_running_part_then_its_ended_or_failed_result(repo, capsys):
    start_detached(repo, "static:tags", "started", precheck._holder(os.getpid()))
    assert precheck._wait(repo, "main", [], bound_s=10, json_output=True) == 3
    body = last_object(capsys.readouterr().out)
    assert body["run"] == "started" and body["detached"] is True

    start_detached(repo, "static:tags", "started", ended_holder())
    write_result(repo, "static:tags", "started")
    assert precheck._wait(repo, "main", [], bound_s=10, json_output=True) == 0
    assert last_object(capsys.readouterr().out)["run"] == "started"
    assert not precheck._active_path(repo).exists()
    assert not precheck._detached_path(repo).exists()

    start_detached(repo, "static:refs", "again", ended_holder())
    write_result(repo, "static:refs", "again", ok=False)
    assert precheck._wait(repo, "main", [], bound_s=10, json_output=True) == 1
    body = last_object(capsys.readouterr().out)
    assert body["entry"]["ok"] is False and body["run"] == "again"


def test_wait_refuses_a_part_that_wrote_nothing_or_whose_tip_moved(repo):
    with pytest.raises(precheck.PrecheckError, match="no detached"):
        precheck._wait(repo, "main", [], bound_s=10, json_output=True)
    start_detached(repo, "static:tags", "started", ended_holder())
    with pytest.raises(precheck.PrecheckError, match="wrote no result"):
        precheck._wait(repo, "main", [], bound_s=10, json_output=True)
    start_detached(repo, "static:tags", "started", ended_holder())
    write_result(repo, "static:tags", "started", tip="0" * 40)
    with pytest.raises(precheck.PrecheckError, match="tip or worktree changed"):
        precheck._wait(repo, "main", [], bound_s=10, json_output=True)
    assert not precheck._result_path(repo, "static:tags").exists()
    start_detached(repo, "static:tags", "started", ended_holder())
    write_result(repo, "static:tags", "started")
    body = precheck._read_json(precheck._result_path(repo, "static:tags"))
    precheck._write_json(precheck._result_path(repo, "static:tags"), {**body, "moved": True})
    with pytest.raises(precheck.PrecheckError, match="tip or worktree changed"):
        precheck._wait(repo, "main", [], bound_s=10, json_output=True)


def test_a_detached_part_whose_tree_git_gave_no_answer_for_is_not_said_to_have_moved(
        repo, monkeypatch):
    start_detached(repo, "static:tags", "started", ended_holder())
    write_result(repo, "static:tags", "started")
    context = repo / "context.json"
    precheck._write_json(context, {
        "root": str(repo), "tip": identity(repo)[0], "base": identity(repo)[1], "run": "started",
        "part": dataclasses.asdict(precheck.Part("static:tags", "static", "tags"))})
    monkeypatch.setattr(precheck, "_run_capped", fake_part())
    with monkeypatch.context() as patch:
        patch.setattr(gitcalls, "TIMEOUT_S", 0)
        precheck._detached(context)
    context.unlink()
    precheck._active_path(repo).unlink()
    with pytest.raises(precheck.PrecheckError, match="isn't known .*gave no answer in 0 s"):
        precheck._wait(repo, "main", [], bound_s=10, json_output=True)


def test_show_json_tells_a_git_without_an_answer_from_a_wrong_place(repo, monkeypatch, capsys):
    monkeypatch.chdir(repo)
    monkeypatch.setattr(gitcalls, "TIMEOUT_S", 0)
    assert precheck.main(["show", "--json"]) == 2
    body = json.loads(capsys.readouterr().out)
    assert "git gave no answer in 0 seconds" in body["why"]
    assert "not in a git checkout" not in body["why"] and body["fix"] == precheck.FIX_AGAIN
    with pytest.raises(check.GitError):
        precheck._base(repo, "main")


def test_a_hand_run_after_a_detached_part_ended_is_what_wait_prints(repo, monkeypatch,
                                                                    capsys):
    start_detached(repo, "static:tags", "rounds-id", ended_holder())
    write_result(repo, "static:tags", "rounds-id")
    monkeypatch.setattr(precheck, "_run_capped", fake_part())
    monkeypatch.setenv(precheck.RUN_ENV, "hand-id")
    assert precheck.run(repo, "main", [], "static:tags", bound_s=10, json_output=True) == 0
    assert last_object(capsys.readouterr().out)["run"] == "hand-id"
    assert precheck._wait(repo, "main", [], bound_s=10, json_output=True) == 0
    assert last_object(capsys.readouterr().out)["run"] == "hand-id"


def test_a_tip_that_moves_while_a_part_runs_keeps_no_result(repo, monkeypatch):
    def move(context_path, root, selected):
        outcome, body = fake_part()(context_path, root, selected)
        commit_file(root, "moved", "moved\n")
        return outcome, body

    monkeypatch.setattr(precheck, "_run_capped", move)
    with pytest.raises(precheck.PrecheckError, match="tip or worktree changed"):
        precheck.run(repo, "main", [], "next", bound_s=10, json_output=True)
    assert not precheck._result_path(repo, "static:tags").exists()


@pytest.mark.parametrize("ending", ["memory", "signal"])
def test_a_part_ended_for_memory_or_by_a_signal_prints_a_failed_result(repo, monkeypatch,
                                                                     capsys, ending):
    figures = {"memory": capped(1, "killed at its cap (max 9.3G, peak 9.3G)"),
               "signal": capped(137, "not capped (not Linux)")}[ending]
    monkeypatch.setattr(precheck.cap, "run", lambda *a, **k: figures)
    monkeypatch.setenv(precheck.RUN_ENV, "id")
    assert precheck.run(repo, "main", [], "next", bound_s=10, json_output=True) == 1
    out = capsys.readouterr().out
    body = last_object(out)
    assert body["part"] == "static:tags" and body["run"] == "id"
    assert body["entry"]["ok"] is False and body["entry"]["memory"] == figures.memory
    assert "moxi-dev precheck: static:tags fail" in out


def test_an_interrupted_part_prints_and_keeps_nothing(repo, monkeypatch, capsys):
    def interrupted(context_path, root, selected):
        fake_part()(context_path, root, selected)
        return capped(130, signum=2), {}

    monkeypatch.setattr(precheck, "_run_capped", interrupted)
    assert precheck.run(repo, "main", [], "next", bound_s=10, json_output=True) == 130
    captured = capsys.readouterr()
    assert captured.out == "" and "interrupted" in captured.err
    assert not precheck._result_path(repo, "static:tags").exists()


def test_a_part_that_could_not_run_says_why(repo, monkeypatch, capsys):
    monkeypatch.setattr(precheck.cap, "run", lambda *a, **k: capped(
        2, "not capped (the scope could not be made)"))
    assert precheck.run(repo, "main", [], "next", bound_s=10, json_output=True) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "static:tags could not run" in captured.err


def test_show_and_settings_write_nothing(repo, monkeypatch, capsys):
    commit_file(repo, "uv.lock", "lock\n")
    before = set(repo.rglob("*"))
    assert precheck.show(repo, "main", handed(repo), json_output=True) == 0
    capsys.readouterr()
    monkeypatch.setattr(precheck.cap, "memory_setting",
                        lambda env, workers: (scope.Figures(workers, 1000, 1200), None))
    precheck.settings(repo, {})
    assert set(repo.rglob("*")) == before


# --- the real part path ----------------------------------------------------------------


def outside_run_dir(root: Path) -> dict[str, bytes]:
    """Every file of the worktree but git's own and the pre-check's run files."""
    own = root / precheck.RUN_DIR
    return {str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*")
            if path.is_file() and ".git" not in path.relative_to(root).parts
            and own not in path.parents}


@pytest.fixture
def uncapped(monkeypatch):
    """Parts run as on a system with no memory scope."""
    monkeypatch.setenv(scope.MEMORY_MAX_ENV, "none")


def test_a_real_part_runs_through_the_cap_the_bound_and_the_inner(repo, uncapped,
                                                                  monkeypatch, capsys):
    monkeypatch.setenv(precheck.RUN_ENV, "real-id")
    given = [one for one in handed(repo) if one["part"] != "static:release"]
    before = outside_run_dir(repo)
    code = precheck.run(repo, "main", given, "next", bound_s=120, json_output=True)
    out = capsys.readouterr().out
    body = last_object(out)
    assert code in (0, 1), out
    assert body["part"] == "static:release" and body["run"] == "real-id"
    assert body["entry"]["memory"].startswith("not capped")
    log = Path(body["entry"]["log"])
    assert log.parent == repo / precheck.RUN_DIR
    assert body["entry"]["log_sha256"] == hashlib.sha256(log.read_bytes()).hexdigest()
    assert outside_run_dir(repo) == before
    assert not precheck._active_path(repo).exists()


def test_a_part_cut_at_its_bound_prints_its_log_tail_and_path(repo, uncapped, capsys):
    code = precheck.run(repo, "main", [], "next", bound_s=0.05, json_output=True)
    out = capsys.readouterr().out
    body = last_object(out)
    assert code == 1 and body["entry"]["cut"] is True and body["entry"]["ok"] is False
    log = precheck._log_path(repo, "static:tags")
    assert body["entry"]["log"] == str(log)
    assert "ran past its 0.05 s bound" in log.read_text()
    assert f"moxi-dev precheck: full output: {log}" in out
    assert "static:tags cut" in out
    # A static part cut at the bound runs detached next.
    given = [part(repo, "static:tags", body["entry"])]
    assert precheck.plan(repo, "main", given).owed[0].detached


def test_a_detached_part_ends_and_wait_returns_its_result(repo, uncapped, monkeypatch,
                                                          capsys):
    monkeypatch.setenv(precheck.RUN_ENV, "detached-id")
    given = [part(repo, "static:release", {"cut": True, "kind": "static", "ok": False,
                                           "step": "release"})]
    given += [one for one in handed(repo) if one["part"] != "static:release"]
    assert precheck.run(repo, "main", given, "next", bound_s=10, json_output=True) == 3
    assert last_object(capsys.readouterr().out)["detached"] is True
    deadline = time.monotonic() + 120
    code = 3
    while code == 3 and time.monotonic() < deadline:
        time.sleep(0.2)
        code = precheck._wait(repo, "main", given, bound_s=10, json_output=True)
    body = last_object(capsys.readouterr().out)
    assert code in (0, 1), body
    assert body["part"] == "static:release" and body["run"] == "detached-id"
    assert body["entry"]["step"] == "release"
    assert not precheck._active_path(repo).exists()
    assert not precheck._detached_path(repo).exists()
    # The worktree is free again.
    precheck._reserve(repo, precheck.Part("static:tags", "static"), None, detached=False)


def hanging_test_name(package: Path, n: int, beside: str) -> tuple[str, int, int]:
    """A test name in its own residue mod `n`, apart from `beside`'s: the name, its
    shard's k, and the k of a shard with neither test."""
    def k_of(node: str) -> int:
        return int.from_bytes(hashlib.sha256(node.encode()).digest(), "big") % n + 1

    other = k_of(beside)
    for number in range(100):
        name = f"test_hang_{number}"
        k = k_of(f"tests/test_hang.py::{name}")
        if k != other:
            empty = next(one for one in range(1, n + 1) if one not in (k, other))
            return name, k, empty
    raise AssertionError("no name found")


def bound_for_stacks_after(start_s: float) -> float:
    """The shortest part bound, 12 s at least, whose run writes its stacks twice
    `start_s` after it starts: the part keeps back part of its bound to cut the run, and
    the kit writes the stacks a lead or half the run's bound before that bound
    (`_Steps.stacks_env` in check.py)."""
    bound_s = 12.0
    while True:
        suite_s = bound_s - min(precheck.CUT_MARGIN_S, bound_s / 4)
        if max(suite_s - check.STACKS_LEAD_S, suite_s / 2) >= 2 * start_s:
            return bound_s
        bound_s += 1


def test_a_hung_single_test_ends_as_a_recorded_failure_and_never_splits(repo, monkeypatch):
    """The real part: a pytest run of a shard holding one test that never ends."""
    package = repo / "packages/sessions"
    name, k, empty = hanging_test_name(package, 4, "tests/test_it.py::test_it")
    (package / "tests/test_hang.py").write_text(
        f"import time\n\ndef {name}():\n    time.sleep(600)\n")
    (repo / ".gitignore").write_text(".pytest_cache/\n__pycache__/\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "hang")
    venv = Path(sys.prefix)
    monkeypatch.setattr(precheck, "_sync", lambda root, env, run: (venv, {
        **{key: value for key, value in check._base_env(env).items()
           if key not in check.SUITE_DROPPED_ENV},
        "VIRTUAL_ENV": str(venv)}))
    monkeypatch.setenv(scope.WORKERS_ENV, "1")
    monkeypatch.setattr(precheck, "_shard_count", lambda *args: 4)
    tip, base = identity(repo)

    def execute(shard: str, *, bound_s: float | None, detached: bool = False) -> dict:
        one = precheck.Part(f"tests:sessions:{shard}", "tests", "sessions", shard,
                            detached=detached)
        context = {"base": base, "bound_s": bound_s, "packages": ["sessions"],
                   "part": {"detached": detached, "id": one.id, "kind": "tests",
                            "package": "sessions", "shard": shard},
                   "result": str(precheck._result_path(repo, one.id)),
                   "root": str(repo), "run": None, "tip": tip}
        deadline = None if bound_s is None else time.time() + bound_s
        return precheck._execute(context, deadline)

    # The stacks show the hung test only once it runs, so they are written well after
    # the time a run of this shard takes to start here: a run of the empty shard, which
    # starts and collects the same, tells it.
    nothing = execute(f"{empty}/4", bound_s=60)
    assert nothing["ok"] is True and nothing["selected"] == 0 and nothing["cut"] is False
    bound_s = bound_for_stacks_after(nothing["duration_s"])

    cut = execute(f"{k}/4", bound_s=bound_s)
    assert cut["cut"] is True and cut["ok"] is False
    assert cut["selected"] == 1 and cut["duration_s"] < bound_s
    said = Path(cut["log"]).read_text()
    stacks = repo / precheck.RUN_DIR / f"tests.sessions.{k}of4.stacks"
    assert f"tests:sessions:{k}/4: its tests ran past their" in said
    assert str(stacks) in said
    written = {one.name: one.read_text() for one in stacks.iterdir()}
    assert any(name in text for text in written.values()), (
        f"no stacks name {name}; the empty shard ran {nothing['duration_s']} s, the bound"
        f" was {bound_s} s; the stacks: {written}")

    given = handed(repo, ("sessions",))
    given += [part(repo, f"tests:sessions:{k}/4", cut),
              part(repo, f"tests:sessions:{empty}/4", nothing)]
    owed = [one for one in precheck.plan(repo, "main", given).owed]
    assert precheck.Part(f"tests:sessions:{k}/4", "tests", "sessions", f"{k}/4",
                         detached=True) in owed
    assert f"tests:sessions:{empty}/4" not in [one.id for one in owed]

    monkeypatch.setenv(check.SUITE_BOUND_ENV, "6")
    alone = execute(f"{k}/4", bound_s=None, detached=True)
    assert alone["cut"] is True and alone["ok"] is False
    assert "suite bound" in alone["error"]
    given.append(part(repo, f"tests:sessions:{k}/4", alone))
    again = precheck.plan(repo, "main", given).owed
    assert precheck.Part(f"tests:sessions:{k}/4", "tests", "sessions", f"{k}/4",
                         detached=True) in again
    assert all(one.shard is None or one.shard.endswith("/4") for one in again)
    assert not precheck.passes.tests_passed(
        precheck.passes.at(given, tip, base), "sessions", base)


# --- the release part --------------------------------------------------------------------

@pytest.fixture
def in_process(monkeypatch):
    """A part runs as its inner command does, in this process."""
    def execute(context_path, root, selected):
        context = precheck._read_json(context_path)
        entry = precheck._execute(context)
        return capped(0 if entry["ok"] else 1), {
            "entry": entry, "part": selected.id, "run": context["run"], "tip": context["tip"]}

    monkeypatch.setattr(precheck, "_run_capped", execute)


def release_part(repo: Path, base: str, target: str | None) -> tuple[int, int]:
    """The release part's code, and how many lines it says would land under a release."""
    code = precheck.run(repo, base, [], "static:release", bound_s=None, json_output=True,
                        target=target)
    said = precheck._log_path(repo, "static:release").read_text(encoding="utf-8")
    return code, said.count(" lands under ## 0.1.1 (2026-02-01) once merged")


def test_the_release_part_reads_a_release_cut_on_the_target_since_the_fork(
        repo, released_since, in_process):
    entry = "- An entry of its own,\n  wrapped once,\n  and once more.\n"
    entries = "".join(entry.replace("An", f"Number {n}, an") for n in range(7))
    commit_file(repo, LOG, (repo / LOG).read_text().replace("- built\n", entries))
    fork, _ = released_since
    # The merge base shows no release cut since; the target it is given with does.
    assert release_part(repo, fork, None) == (0, 0)
    assert release_part(repo, fork, "main") == (1, 21)
    # A branch as the base is the target too, though the plan keeps the merge base.
    assert release_part(repo, "main", None) == (1, 21)


def test_the_printed_commands_carry_the_target(repo, released_since):
    fork, _ = released_since
    assert precheck.plan(repo, fork, []).words() == f"--base {fork}"
    for one in (precheck.plan(repo, fork, [], target="main"), precheck.plan(repo, "main", [])):
        assert one.words() == f"--base {fork} --target main"


def test_a_target_that_names_no_commit_is_said_and_the_part_runs(
        repo, released_since, in_process, monkeypatch, capsys):
    fork, _ = released_since
    monkeypatch.chdir(repo)
    assert precheck.main(["run", "--base", fork, "--target", "gone", "static:release"]) == 0
    assert (f"moxi-dev precheck: --target gone names no commit here; the release step "
            f"compares CHANGELOG lines with --base {fork} instead") in capsys.readouterr().err


# --- the stamps part --------------------------------------------------------------------

def _npm_args(commands) -> list[list[str]]:
    return [list(cmd[1:]) for cmd in commands if Path(cmd[0]).stem == "npm"]


@pytest.mark.parametrize("rel, node_tests", [
    ("packages/sessions/web/src/page.ts", True),
    ("package-lock.json", True),
    ("packages/sessions/src/moxi_sessions/change.py", False)])
def test_the_stamps_part_runs_the_node_tests_exactly_when_the_check_would(
        repo, monkeypatch, tmp_path, rel, node_tests):
    commit_file(repo, rel)
    (repo / "node_modules").mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    program(bin_dir, "node")
    program(bin_dir, "npm")
    path = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"

    def stamped(root, chosen, result):
        result.stamps = "pass"
        return True
    monkeypatch.setattr(check, "_stamps", stamped)
    one = precheck.plan(repo, "main", [])
    stamps = next(owed for owed in one.owed if owed.kind == "stamps")
    seen = []
    monkeypatch.setattr(precheck._LoggedRun, "__call__",
                        lambda self, cmd, cwd, env, timeout_s=None: seen.append(list(cmd)) or 0)
    monkeypatch.setenv("PATH", path)
    context = {"base": one.base, "bound_s": None, "lint": list(one.linted),
               "packages": list(one.packages), "part": dataclasses.asdict(stamps),
               "result": str(repo / "result.json"), "root": str(repo), "run": None,
               "tip": one.tip}
    entry = precheck._execute(context)
    runs = Runs()
    result = run_check(repo, runs, with_dependents=False, env={"PATH": path})
    expected = [["run", "check"], *([list(check.NODE_TESTS)] if node_tests else [])]
    assert entry["ok"] and result.web == "pass"
    assert _npm_args(seen) == _npm_args(cmd for cmd, _, _ in runs.calls) == expected


# --- the list of line passes -----------------------------------------------------------

LISTS = "from moxi import modules\n\n\ndef test_it():\n    modules.scan()\n"


@pytest.fixture
def listed(repo, monkeypatch):
    """`repo` with a commit that touches sessions (one of whose test files lists the
    installed modules), turns (whose src lists them) and comms: the commit a line pass
    was recorded at."""
    monkeypatch.delenv(check.PASSED_ENV, raising=False)
    # The check's own files are ignored, as the repository's .gitignore has them.
    (repo / ".git" / "info" / "exclude").write_text(".moxi-dev/\n")
    commit_file(repo, "packages/sessions/tests/test_scan.py", LISTS)
    commit_file(repo, "packages/turns/src/moxi_turns/scan.py",
                "from moxi import modules\n\nmodules.scan()\n")
    commit_file(repo, "packages/comms/src/moxi_comms/one.py")
    return repo


def line_pass(root: Path) -> passes.Passed:
    tip, base = identity(root)
    return passes.Passed(tip, base, "clean")


def owed_tests(one: precheck.Plan) -> dict[str, object]:
    """Each package the plan owes tests of: `whole`, or the listing files it runs."""
    found: dict[str, object] = {}
    for owed in one.owed:
        if owed.kind == "tests":
            found[owed.package] = (one.listing[owed.package]
                                   if owed.files == passes.LISTING else "whole")
    return found


def check_runs(root: Path, given: list[passes.Passed]) -> tuple[dict[str, object], list]:
    """What `moxi-dev check` with the same list runs: each suite, `whole` or the files
    named, and the packages it lints."""
    runs, linted = Runs(), []

    def plan(package, work, members):
        linted.append(package.name)
        return []

    env = {"PATH": "/usr/bin", check.PASSED_ENV: passes.list_text(given)}
    result = check.check(root, run=runs, env=env, plan=plan, with_dependents=False)
    assert result.code == 0, result.line()
    suites = {}
    for name, cmd in runs.suites():
        files = [arg for arg in cmd if arg.startswith("tests/")]
        suites[name] = tuple(files) if files else "whole"
    return suites, linted


def test_show_and_check_owe_the_same_on_a_pass_at_an_earlier_commit(listed, capsys):
    earlier = line_pass(listed)
    commit_file(listed, "packages/comms/src/moxi_comms/two.py")
    one = precheck.plan(listed, "main", handed(listed), given=[earlier])
    assert {name: found.how for name, found in one.standing.items()} == {"sessions": "paths"}
    assert owed_tests(one) == {"sessions": ("tests/test_scan.py",), "turns": "whole",
                               "comms": "whole"}
    assert [part.id for part in one.owed if part.package == "sessions"] == [
        "tests:sessions:listing:1/1"]
    assert one.linted == ("turns", "comms")
    suites, linted = check_runs(listed, [earlier])
    assert suites == owed_tests(one) and linted == list(one.linted)
    # The listing part's passing entry is what sessions owes; then it owes nothing.
    given = handed(listed, one.linted)
    given.append(part(listed, "tests:sessions:listing:1/1",
                      {"browser": "none", "files": "listing", "kind": "tests", "ok": True,
                       "package": "sessions", "selected": 1, "shard": "1/1"}))
    assert "sessions" not in owed_tests(precheck.plan(listed, "main", given,
                                                      given=[earlier]))
    # A pass of the whole suite at the tip covers it too.
    given = handed(listed, one.linted)
    given.append(part(listed, "tests:sessions:1/1",
                      {"browser": "none", "kind": "tests", "ok": True,
                       "package": "sessions", "selected": 2, "shard": "1/1"}))
    assert "sessions" not in owed_tests(precheck.plan(listed, "main", given,
                                                      given=[earlier]))


def test_a_pass_git_gives_no_answer_about_leaves_the_suite_owed_and_is_said(listed, silent,
                                                                            capsys):
    earlier = line_pass(listed)
    commit_file(listed, "packages/comms/src/moxi_comms/two.py")
    silent("merge-base", "--is-ancestor")
    capsys.readouterr()
    one = precheck.plan(listed, "main", handed(listed), given=[earlier])
    assert one.standing == {} and owed_tests(one)["sessions"] == "whole"
    out, err = capsys.readouterr()
    assert out == "" and "moxi-dev precheck: sessions: git did not say whether" in err


def test_the_shards_of_a_suite_are_not_guessed_from_a_silent_git(repo, silent):
    assert precheck._shard_count(repo, "cache", 2, 10.0) == 1
    silent("rev-parse", "--path-format=absolute")
    with pytest.raises(precheck.PrecheckError, match="git gave no answer") as caught:
        precheck._shard_count(repo, "cache", 2, 10.0)
    assert caught.value.fix == precheck.FIX_AGAIN


def test_show_and_check_owe_nothing_of_what_stands_at_the_tip(listed):
    here = line_pass(listed)
    one = precheck.plan(listed, "main", handed(listed, ()), given=[here])
    assert {found.how for found in one.standing.values()} == {"tip"}
    assert set(one.standing) == {"sessions", "turns", "comms"}
    assert one.owed == () and one.linted == () and one.listing == {}
    assert check_runs(listed, [here]) == ({}, [])


def test_show_owes_whole_what_doesnt_stand_and_nothing_with_no_listing_files(listed):
    earlier = line_pass(listed)
    commit_file(listed, "packages/sessions/tests/test_scan.py", "def test_it():\n    pass\n")
    commit_file(listed, "packages/cache/src/moxi_cache/one.py")
    one = precheck.plan(listed, "main", handed(listed), given=[earlier])
    # sessions changed; cache wasn't in the pass's pick; comms' set holds cache.
    assert one.standing == {}
    assert owed_tests(one) == check_runs(listed, [earlier])[0]
    git(listed, "reset", "-q", "--hard", "HEAD~2")
    commit_file(listed, "packages/sessions/tests/test_scan.py", "def test_it():\n    pass\n")
    later = line_pass(listed)
    commit_file(listed, "packages/turns/README.txt")
    one = precheck.plan(listed, "main", handed(listed), given=[later])
    # sessions now has no listing file: it stands and owes nothing.
    assert one.standing["sessions"].how == "paths" and "sessions" not in one.listing
    assert owed_tests(one) == {"turns": "whole", "comms": "whole"}
    assert owed_tests(one) == check_runs(listed, [later])[0]


def test_listing_shards_join_by_the_shard_rule(listed, monkeypatch):
    earlier = line_pass(listed)
    commit_file(listed, "packages/comms/src/moxi_comms/two.py")
    run = durations.PackageRun(tiers="plain", tests={
        "tests/test_scan.py::test_it": {"call": 200.0}, "tests/test_it.py::test_it": {
            "call": 9000.0}})
    monkeypatch.setattr(precheck, "_latest_duration", lambda root, package: run)
    monkeypatch.setenv(scope.WORKERS_ENV, "1")
    one = precheck.plan(listed, "main", handed(listed, ("turns", "comms")), 100,
                        given=[earlier])
    # The listing file alone is planned, not the whole suite's 9200 s.
    assert [part.id for part in one.owed if part.package == "sessions"] == [
        f"tests:sessions:listing:{k}/8" for k in range(1, 9)]
    given = handed(listed, ("turns", "comms"))
    for shard in ("1/2", "2/4", "4/4"):
        given.append(part(listed, f"tests:sessions:listing:{shard}",
                          {"browser": "none", "files": "listing", "kind": "tests",
                           "ok": True, "package": "sessions", "selected": 1,
                           "shard": shard}))
    assert passes.tests_passed(passes.at(given, *identity(listed)), "sessions",
                               identity(listed)[1], files=passes.LISTING)
    assert not passes.tests_passed(passes.at(given, *identity(listed)), "sessions",
                                   identity(listed)[1])


def test_show_reads_the_list_from_rounds_and_prints_it_in_every_command(listed, monkeypatch,
                                                                       capsys):
    earlier = line_pass(listed)
    commit_file(listed, "packages/comms/src/moxi_comms/two.py")
    monkeypatch.chdir(listed)
    monkeypatch.setenv(check.PASSED_ENV, passes.list_text([earlier]))
    assert precheck.main(["show", "--json"]) == 1
    body = json.loads(capsys.readouterr().out)
    words = f"--base {identity(listed)[1]} --passed {earlier.text()}"
    assert all(words in one["command"] for one in body["owed"])
    assert f"precheck show {words} exits 0" in body["fix"]
    row = next(one for one in body["packages"] if one["package"] == "sessions")
    assert row == {"at": earlier.commit, "how": "paths", "listing": 1, "owed": [
        "tests:sessions:listing:1/1"], "package": "sessions", "state": "stands"}
    assert precheck.main(["show"]) == 1
    out = capsys.readouterr().out
    assert (f"  sessions stands: the check rounds recorded at {earlier.commit[:12]} covered "
            f"it, and neither sessions, its declared moxi dependencies (2 packages) nor any "
            f"root file changed since; owes its 1 test file that lists installed modules\n"
            in out)
    assert f"next: uv run --locked moxi-dev precheck run next {words}" in out
    # --passed beside the variable is refused.
    assert precheck.main(["show", "--json", "--passed", earlier.text()]) == 2
    body = json.loads(capsys.readouterr().out)
    assert body["why"] == ("rounds handed the list in MOXI_ROUNDS_PASSED; leave out "
                           "--passed") and body["fix"] == "leave out --passed"
    # Without the variable, --passed gives the same list; with neither, nothing stands.
    monkeypatch.delenv(check.PASSED_ENV)
    assert precheck.main(["show", "--json", "--passed", earlier.text()]) == 1
    assert "--passed" in json.loads(capsys.readouterr().out)["fix"]
    assert precheck.main(["show", "--json"]) == 1
    body = json.loads(capsys.readouterr().out)
    assert "--passed" not in body["fix"]
    assert all(one["state"] == "owed" for one in body["packages"])
    assert precheck.main(["show", "--json", "--passed", "nonsense"]) == 2
    assert "is not <commit>:<merge-base>" in json.loads(capsys.readouterr().out)["why"]


def test_a_listing_part_runs_only_the_listing_files(listed, monkeypatch):
    earlier = line_pass(listed)
    commit_file(listed, "packages/comms/src/moxi_comms/two.py")
    one = precheck.plan(listed, "main", handed(listed), given=[earlier])
    selected = next(owed for owed in one.owed if owed.files)
    venv = listed / check.ENV_DIR
    monkeypatch.setattr(check, "sync_suite_env",
                        lambda root, env, run: (venv, {"PATH": "/usr/bin"}))
    seen = []
    monkeypatch.setattr(precheck._LoggedRun, "__call__",
                        lambda self, cmd, cwd, env, timeout_s=None: seen.append(
                            (list(cmd), Path(cwd))) or 0)
    context = {"base": one.base, "bound_s": None, "lint": list(one.linted),
               "packages": list(one.packages), "part": dataclasses.asdict(selected),
               "result": str(listed / "result.json"), "root": str(listed), "run": None,
               "tip": one.tip}
    entry = precheck._execute(context)
    cmd, cwd = seen[-1]
    assert cwd == listed / "packages" / "sessions"
    assert cmd[-1] == "tests/test_scan.py" and "pytest" in cmd
    assert entry["files"] == "listing" and entry["shard"] == "1/1"
