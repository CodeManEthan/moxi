from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from moxi_launcher import catalog, children, presets, run_limit
from moxi_launcher.compose import Context, claude
from moxi_launcher.presets import Request

RUN_LIMIT_ENV = "MOXI_TURNS_RUN_LIMIT"
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


@pytest.fixture(autouse=True)
def turns_api(monkeypatch):
    monkeypatch.setattr(run_limit, "_turns",
                        lambda: SimpleNamespace(
                            RUN_LIMIT_ENV=RUN_LIMIT_ENV,
                            run_limit_stamp=lambda seconds, calls: json.dumps(
                                {"s": seconds, "calls": calls}, separators=(",", ":"))))


def every(_name: str) -> bool:
    return True


def write(text: str) -> None:
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def resolve(text: str = "", **request):
    write(text)
    request.setdefault("cwd", "/work")
    return presets.resolve(Request(**request), presets=presets.read(), available=every)


def compose(**values):
    ctx = Context(request_id="r1", session_id=SID, actor="ann", runs_dir="/state/runs",
                  moxi="moxi", modules=frozenset({"turns"}))
    return claude.compose({"harness": "claude", "cwd": "/work", **values}, ctx)


@pytest.mark.parametrize(("name", "value"), [("run_limit_s", 60),
                                               ("run_limit_calls", 8)])
def test_a_launch_resolves_each_run_limit(name, value):
    got = resolve(f'[seat.s]\nharness = "claude"\n{name} = {value}\n', seat="s")
    assert got.values[name] == value


@pytest.mark.parametrize("name", run_limit.LIMITS)
def test_a_negative_run_limit_is_refused(name):
    with pytest.raises(catalog.BadValue) as caught:
        resolve(f'[seat.s]\nharness = "claude"\n{name} = -1\n', seat="s")
    assert caught.value.row == name and "cannot be negative" in caught.value.problem


def test_a_limited_launch_stamps_both_numbers():
    got = compose(run_limit_s=60, run_limit_calls=8)
    assert json.loads(got.env[RUN_LIMIT_ENV]) == {"s": 60, "calls": 8}


def test_an_unlimited_launch_has_no_stamp():
    assert RUN_LIMIT_ENV not in compose().env


def test_a_limit_needs_turns_run_limit_guard(monkeypatch):
    monkeypatch.setattr(run_limit, "_turns", lambda: SimpleNamespace())
    with pytest.raises(run_limit.RunLimitRefused) as caught:
        compose(run_limit_s=60)
    assert "run-limit guard" in caught.value.problem


def test_a_fork_child_may_set_run_limits():
    got = children.check_child(
        "probe", {"target": ["slot"], "lifetime": "until-report",
                  "run_limit_s": 60, "run_limit_calls": 8}, "claude",
        available=every, conditions=every)
    assert got.settings["rows"] == {"run_limit_s": 60, "run_limit_calls": 8}


def test_a_limited_child_needs_turns():
    with pytest.raises(children.ChildRefused) as caught:
        children.check_child(
            "probe", {"target": ["slot"], "lifetime": "until-report",
                      "run_limit_calls": 8}, "claude",
            available=lambda name: name != "turns", conditions=every)
    assert caught.value.code == "child-needs" and "run limit" in caught.value.problem


@pytest.mark.parametrize("name", run_limit.LIMITS)
def test_a_seat_run_limit_on_codex_is_refused_not_yet(name):
    with pytest.raises(run_limit.RunLimitRefused) as caught:
        resolve(f'[seat.s]\nharness = "codex"\n{name} = 5\n', seat="s")
    assert caught.value.code == "not-yet"


def test_a_codex_child_run_limit_is_refused_not_yet():
    got = children.check_child_problems(
        "probe", {"target": ["slot"], "lifetime": "until-report", "run_limit_s": 60},
        "codex", available=every, conditions=every)
    limits = [problem for problem in got if "run_limit_s" in problem.problem]
    assert [problem.code for problem in limits] == ["not-yet"]
