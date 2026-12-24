"""A runner that judges one call and ends: it loads what the call needs, and before the
judges' time starts."""

from __future__ import annotations

import sys
import threading
import types

import pytest

from moxi_turns import guards
from moxi_turns.guards import Found, Guard, Loaded, On, ToolCall
from moxi_turns.guards.run import GuardRunner


def found(name, *, space=None, **fields):
    fields = {"calls": {"codex": ("Bash",)}, "judge": "json:loads", **fields}
    return Found(f"mod.{name}", Guard(name=name, **fields), "module", module="mod",
                 space=space)


def needed(found_guard, *, tool="Bash", agent_id=None, command="ls", env=None):
    """Whether a runner given one Codex call asks the loader about `found_guard`."""
    asked = []

    class Runner(GuardRunner):
        def _default_load(self, on):
            needs = self._needs()
            asked.append(needs is None or needs(found_guard))
            return Loaded()

    runner = Runner("codex", env=env or {}, settings=lambda: ([], 3000), watched=False,
                    warms=False)
    try:
        runner.reload((tool, agent_id, {"command": command}))
    finally:
        runner.close()
    return asked == [True]


@pytest.mark.parametrize("fields,call,want", [
    ({}, {}, True),
    ({}, {"tool": "apply_patch"}, False),
    ({"calls": {"claude": ("Bash",)}}, {}, False),
    ({"who": "agents"}, {}, False),
    ({"who": "agents"}, {"agent_id": "a1"}, True),
    ({"who": "main"}, {"agent_id": "a1"}, False),
    ({"match": {"command": "kill"}}, {}, False),
    ({"match": {"command": "kill"}}, {"command": "kill 5"}, True),
    ({"match": {"command": "("}}, {}, True),
    ({"step": "ask", "calls": {"claude": ("Bash",)}}, {}, True),
])
def test_one_call_needs_the_guards_that_could_cover_it(fields, call, want):
    assert needed(found("g", **fields), **call) is want


def test_a_call_that_names_a_shell_in_a_launched_codex_needs_every_guard():
    env = {"MOXI_LAUNCHER_REQUEST": "r1"}
    other = found("g", calls={"claude": ("Bash",)})
    assert needed(other, command="bash -i", env=env) is True
    assert needed(other, command="ls", env=env) is False


def test_the_loader_reads_neither_switch_nor_sessions_of_a_guard_it_has_no_need_of():
    rows = types.SimpleNamespace(GUARDS=(
        Guard(name="off", calls={"codex": ("Bash",)}, judge="json:loads", switch="x.on"),
        Guard(name="far", calls={"codex": ("Bash",)}, judge="json:loads",
              sessions="json:loads")))
    entry = types.SimpleNamespace(name="mod", load=lambda: rows)

    def read(*args):
        pytest.fail(f"{args} was read")

    got = guards.load([], entries=[entry], switches=read, sessions=read,
                      needs=lambda f: False)
    assert [f.id for f in got.skipped] == ["mod.off", "mod.far"]
    assert (got.on, got.off, got.problems) == ((), (), ())


def test_a_judges_modules_load_on_the_callers_thread_before_it_is_asked(monkeypatch):
    seen = []
    module = types.ModuleType("one_call_judge")
    module.judge = lambda call: seen.append("judged")
    module.first = lambda call: seen.append((call.tool, threading.current_thread()))
    module.broken = lambda call: 1 / 0
    monkeypatch.setitem(sys.modules, "one_call_judge", module)
    space = types.SimpleNamespace(LOADS_FIRST={"g": "one_call_judge:first",
                                               "h": "one_call_judge:broken"})
    on = tuple(On(found(name, space=space, judge="one_call_judge:judge"), ("list",))
               for name in ("g", "h"))
    runner = GuardRunner("codex", env={}, settings=lambda: ([], 3000), watched=False,
                         load=lambda listed: Loaded(on=on), warms=False,
                         record=lambda *a: None, clear=lambda *a: None)
    call = ToolCall("codex", "s", None, "Bash", "c", {"command": "ls"}, "/", None, {})
    try:
        runner.reload()
        assert runner._warm is None
        runner.load_judges(call, ["mod.g", "mod.h"])
        assert seen == [("Bash", threading.current_thread())]
        answer = runner.ask(call, ["mod.g", "mod.h"])
    finally:
        runner.close()
    assert answer.breaks == () and seen.count("judged") == 2


def test_a_judge_that_does_not_import_breaks_its_guard_after_load_judges():
    on = (On(found("g", judge="no_such_module_here:judge"), ("list",)),)
    runner = GuardRunner("codex", env={}, settings=lambda: ([], 3000), watched=False,
                         load=lambda listed: Loaded(on=on), warms=False,
                         record=lambda *a: None, clear=lambda *a: None)
    call = ToolCall("codex", "s", None, "Bash", "c", {"command": "ls"}, "/", None, {})
    try:
        runner.reload()
        runner.load_judges(call, ["mod.g"])
        answer = runner.ask(call, ["mod.g"])
    finally:
        runner.close()
    assert "its module did not load: ModuleNotFoundError" in answer.breaks[0].why
