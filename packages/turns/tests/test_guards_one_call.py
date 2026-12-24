"""A runner that judges one call and ends: it loads what the call needs, and before the
judges' time starts."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import types

import pytest

from moxi_turns import guards, guards_ping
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


def test_the_log_names_the_guard_whose_modules_still_load_at_the_wall(
        tmp_path, monkeypatch, caplog):
    release = threading.Event()
    module = types.ModuleType("one_call_judge")
    module.judge = lambda call: None
    module.first = lambda call: release.wait(20)
    monkeypatch.setitem(sys.modules, "one_call_judge", module)
    space = types.SimpleNamespace(LOADS_FIRST={"g": "one_call_judge:first"})
    on = (On(found("f", judge="one_call_judge:judge"), ("list",)),
          On(found("g", space=space, judge="one_call_judge:judge"), ("list",)))
    runner = GuardRunner("codex", env={}, settings=lambda: ([], 3000), watched=False,
                         load=lambda listed: Loaded(on=on), warms=False,
                         seen_path=tmp_path / "seen.json",
                         record=lambda *a: None, clear=lambda *a: None)
    call = {"session_id": "s", "tool_name": "Bash", "tool_input": {"command": "ls"},
            "tool_use_id": "c", "cwd": "/"}
    out = io.StringIO()
    try:
        guards_ping.run("codex", stream=io.StringIO(json.dumps(call)), out=out,
                        guards=runner, wait_s=1.5, seen_path=tmp_path / "seen.json")
    finally:
        release.set()
        for worker in threading.enumerate():
            if worker.name == "turns-guards-ping":
                worker.join(5)
    assert out.getvalue() == ""                         # both guards allow on an error
    assert "the modules of mod.g's judge were still loading" in caplog.text


#: The modules a check of a plain call loads, by package: each guards file and what it
#: imports at its top. A guard that needs more imports it in its judge, or names it in
#: `LOADS_FIRST`.
PLAIN_CALL = {
    "moxi": "_guard _guard_impl _harness_rows _mark _win accounts config exit files "
            "harnesses modules names owned paths proc",
    "moxi_browsers": "engines guard guards lock module places records stores urls",
    "moxi_cloud": "github guards module settings triggers",
    "moxi_launcher": "declare_guard guards queue_foreground scope_leave starters wake",
    "moxi_memory": "guards snapshot_guard",
    "moxi_notes": "guards homeguard",
    "moxi_rounds": "errors events flows folders guards log paths places settings watching",
    "moxi_services": "guards prompt_approval schedule",
    "moxi_sessions": "guards module readguard",
    "moxi_turns": "codex_env config guards guards.plain_shell guards.question guards.run "
                  "guards.seen guards.shell guards_ping hooks hooks.wire module run_limit "
                  "tool_list",
    "moxi_usage": "ceiling guards mark stop",
}


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_a_check_of_a_plain_call_loads_these_modules_only(turns_env, harness):
    code = ("import json, sys\nfrom moxi_turns import guards_ping\n"
            "guards_ping.main(sys.argv[1:])\n"
            "print(json.dumps([n for n in sys.modules if n.startswith('moxi')]))\n")
    call = {"session_id": "s", "tool_name": "Bash" if harness == "codex" else "bash",
            "tool_input": {"command": "ls"}, "tool_use_id": "c", "cwd": str(turns_env)}
    for _ in range(2):                                  # the first writes the record too
        done = subprocess.run(
            [sys.executable, "-c", code, "--guards-only", "--harness", harness],
            input=json.dumps(call), capture_output=True, text=True, timeout=60, check=True)
    pinned = {f"{package}.{name}" for package, names in PLAIN_CALL.items()
              for name in names.split()} | set(PLAIN_CALL)
    more = set(json.loads(done.stdout.splitlines()[-1])) - pinned
    assert not more, f"a plain call now loads {sorted(more)}"
