from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from moxi_launcher import catalog, children, presets, run_limit
from moxi_launcher.compose import Context, claude
from moxi_launcher.presets import Request

RUN_LIMIT_ENV = "MOXI_TURNS_RUN_LIMIT"
SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"


def fake_turns(covers=("claude",)):
    def stamp(seconds, calls, handoff_to=None):
        data = {"s": seconds, "calls": calls}
        if handoff_to:
            data["handoff"] = handoff_to
        return json.dumps(data, separators=(",", ":"))

    return SimpleNamespace(RUN_LIMIT_ENV=RUN_LIMIT_ENV, run_limit_stamp=stamp,
                           run_limit_covers=lambda harness: harness in covers)


@pytest.fixture(autouse=True)
def turns_api(monkeypatch):
    monkeypatch.setattr(run_limit, "_turns", lambda: fake_turns())
    monkeypatch.setattr(presets, "_host_installed", lambda: True)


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
def test_a_seat_run_limit_on_codex_is_refused_unreachable(name):
    with pytest.raises(run_limit.RunLimitRefused) as caught:
        resolve(f'[seat.s]\nharness = "codex"\n{name} = 5\n', seat="s")
    assert caught.value.code == "run-limit-unreachable"
    assert "turns' run-limit guard does not judge codex calls" in caught.value.problem


def test_a_codex_child_run_limit_is_refused_unreachable():
    got = children.check_child_problems(
        "probe", {"target": ["slot"], "lifetime": "until-report", "run_limit_s": 60},
        "codex", available=every, conditions=every)
    limits = [problem for problem in got if "run_limit_s" in problem.problem]
    assert [problem.code for problem in limits] == ["run-limit-unreachable"]


# -- a run limit is enforced or refused ------------------------------------------------


def refused_why(harness, **settings):
    with pytest.raises(run_limit.RunLimitRefused) as caught:
        run_limit.refuse(harness, {"run_limit_calls": 6, **settings})
    assert caught.value.code == run_limit.UNREACHABLE == "run-limit-unreachable"
    return caught.value.problem


def test_turns_absent_refuses_a_run_limit(monkeypatch):
    monkeypatch.setattr(run_limit, "_turns", lambda: None)
    assert "turns is not installed" in refused_why("claude")


def test_a_plain_harness_refuses_a_run_limit():
    assert "turns does not reach grok sessions" in refused_why("grok")


@pytest.mark.parametrize("target", ["terminal", "slot", "headless"])
def test_codex_is_refused_while_turns_guard_judges_claude_only(target):
    assert "does not judge codex calls" in refused_why("codex", target=target)


def test_codex_resolved_to_exec_or_interactive_is_refused(monkeypatch):
    monkeypatch.setattr(run_limit, "_turns", lambda: fake_turns(("claude", "codex")))
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    assert "runs as exec" in refused_why("codex", target="headless")
    assert "runs as interactive" in refused_why("codex", target="terminal")
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    # Beside a turns too old to give its host's refusal, where Python has no Unix sockets.
    monkeypatch.setattr(presets, "headless_without_sockets", lambda: True)
    assert "runs as exec" in refused_why("codex", target="headless")


def test_codex_resolved_to_host_passes_once_turns_guard_covers_it(monkeypatch):
    """Whether or not Python has Unix sockets, beside a turns that gives no reason."""
    monkeypatch.setattr(run_limit, "_turns", lambda: fake_turns(("claude", "codex")))
    monkeypatch.setattr(presets, "unix_sockets", lambda: False)
    for target in ("terminal", "slot", "headless"):
        run_limit.refuse("codex", {"run_limit_calls": 6, "target": target})


def test_claude_passes_attended_and_headless_with_the_full_endpoint():
    assert run_limit.headless_claude_full_endpoint() is True
    for target in ("terminal", "slot", "headless"):
        run_limit.refuse("claude", {"run_limit_s": 60, "target": target})


def test_headless_claude_with_a_guards_only_endpoint_is_refused(monkeypatch):
    monkeypatch.setattr(run_limit, "headless_claude_full_endpoint", lambda: False)
    assert "guards only" in refused_why("claude", target="headless")
    run_limit.refuse("claude", {"run_limit_s": 60, "target": "slot"})


def test_an_unlimited_launch_is_never_refused(monkeypatch):
    monkeypatch.setattr(run_limit, "_turns", lambda: None)
    run_limit.refuse("grok", {"run_limit_s": 0, "run_limit_calls": 0})


def test_the_stamp_names_the_launchs_handoff_file():
    stamped = run_limit.stamps({"run_limit_calls": 6, "handoff_to": "/q/j/3.md"})
    assert json.loads(stamped[RUN_LIMIT_ENV]) == {"s": 0, "calls": 6, "handoff": "/q/j/3.md"}
    old = SimpleNamespace(RUN_LIMIT_ENV=RUN_LIMIT_ENV,
                          run_limit_stamp=lambda seconds, calls: f"{seconds},{calls}")
    import moxi_launcher.run_limit as module

    module_turns = module._turns
    try:
        module._turns = lambda: old
        assert run_limit.stamps({"run_limit_calls": 6, "handoff_to": "/h"}) == \
            {RUN_LIMIT_ENV: "0,6"}
    finally:
        module._turns = module_turns


def test_a_claude_child_passes_at_each_of_its_places():
    got = children.check_child_problems(
        "probe", {"target": ["slot", "headless"], "lifetime": "until-report",
                  "run_limit_calls": 6}, "claude", available=every, conditions=every)
    assert not [p for p in got if p.code == "run-limit-unreachable"]


def test_the_queue_refuses_an_unreachable_limit_at_add(monkeypatch):
    from moxi_launcher import queue

    with pytest.raises(queue.QueueRefused) as caught:
        queue.check_row(["codex"], "run_limit_calls", 6, "headless")
    assert caught.value.code == "run-limit-unreachable"
    assert queue.check_row(["claude"], "run_limit_calls", 6, "headless") == 6
    monkeypatch.setattr(run_limit, "headless_claude_full_endpoint", lambda: False)
    with pytest.raises(queue.QueueRefused):
        queue.check_row(["claude"], "run_limit_calls", 6, "headless")
    assert queue.check_row(["claude"], "run_limit_calls", 6, "slot") == 6


def test_a_rotation_entry_whose_preset_sets_an_unreachable_limit_is_refused():
    from moxi_launcher import rotation

    write('[seat.cb]\nharness = "codex"\nrun_limit_calls = 300\nrun_limit_s = 5400\n'
          '[seat.cl]\nharness = "claude"\nrun_limit_calls = 300\n'
          '[rotation.codex]\npreset = "seat.cb"\noff_posture = true\n'
          '[rotation.claude]\npreset = "seat.cl"\n')
    found = presets.read()
    problems = rotation.check(found, available=every)
    codes = {(p.where, p.code) for p in problems if p.code == "run-limit-unreachable"}
    assert [where for where, _ in codes] == [rotation.entries(found)[0].where]
    with pytest.raises(presets.Unsaved):
        rotation.save("codex2", {"preset": "seat.cb", "off_posture": True},
                      available=every)
