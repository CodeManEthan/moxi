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


def test_the_judges_modules_load_in_turn_on_one_thread_before_any_is_asked(monkeypatch):
    seen = []
    module = types.ModuleType("one_call_judge")
    module.judge = lambda call: seen.append("judged")
    module.first = lambda call: seen.append((call.tool, threading.current_thread().name))
    module.broken = lambda call: 1 / 0
    monkeypatch.setitem(sys.modules, "one_call_judge", module)
    space = types.SimpleNamespace(LOADS_FIRST={"g": "one_call_judge:first",
                                               "h": "one_call_judge:broken",
                                               "i": "one_call_judge:first"})
    on = tuple(On(found(name, space=space, judge="one_call_judge:judge"), ("list",))
               for name in ("g", "h", "i"))
    runner = GuardRunner("codex", env={}, settings=lambda: ([], 3000), watched=False,
                         load=lambda listed: Loaded(on=on), warms=False,
                         record=lambda *a: None, clear=lambda *a: None)
    call = ToolCall("codex", "s", None, "Bash", "c", {"command": "ls"}, "/", None, {})
    try:
        runner.reload()
        assert runner._warm is None
        runner.load_judges(call, ["mod.g", "mod.h", "mod.i"])
        answer = runner.ask(call, ["mod.g", "mod.h", "mod.i"])
    finally:
        runner.close()
    assert answer.breaks == ()
    assert seen == [("Bash", "turns-guard-load")] * 2 + ["judged"] * 3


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


#: A module that waits as it is imported, one that takes longer to import than its judge has
#: time, and one that waits in the function its guard names in `LOADS_FIRST`.
WAITS = "import one_call_hold\none_call_hold.gate.wait(30)\ndef judge(call): return None\n"
SLOW = ("import time\ntime.sleep(0.6)\nfrom moxi_turns.guards import Deny\n"
        "def judge(call): return Deny('the other guard refuses')\n")
LATE = ("def first(call): import {name}_waits\n"
        "def judge(call): import {name}_waits\n")
#: Each harness's name of the call these tests ask about.
SHELL = {"claude": "Bash", "codex": "Bash", "grok": "Shell", "opencode": "bash"}


@pytest.fixture()
def checked(tmp_path, monkeypatch, request):
    """`checked(rows, ...)` is one check's answer with those guards on, and the reasons it
    logged. A row is `waits` (its judge's module waits), `late` (what it imports as it
    judges waits), `slow` or `file` (they refuse), with its `on_error` after a colon."""
    name = f"one_call_{abs(hash(request.node.nodeid))}"
    before = set(threading.enumerate())
    hold = types.ModuleType("one_call_hold")
    hold.gate = threading.Event()
    monkeypatch.setitem(sys.modules, "one_call_hold", hold)
    monkeypatch.syspath_prepend(str(tmp_path))
    for kind, text in (("waits", WAITS), ("slow", SLOW), ("late", LATE)):
        (tmp_path / f"{name}_{kind}.py").write_text(text.format(name=name), encoding="utf-8")
    calls = {harness: (tool,) for harness, tool in SHELL.items()}
    own = types.SimpleNamespace(judge=lambda call: guards.Deny("the other guard refuses"))
    space = types.SimpleNamespace(LOADS_FIRST={"late": f"{name}_late:first"})

    def row(text):
        kind, _, on_error = text.partition(":")
        fields = {"calls": calls, "on_error": on_error or "allow"}
        if kind == "file":
            guard = Guard(name=kind, judge=":judge", **fields)
            return On(Found("own", guard, "py", path="/own.py", space=own), ("list",))
        return On(found(kind, space=space, judge=f"{name}_{kind}:judge", **fields), ("list",))

    def check(rows, *, harness="codex", env=None, wait_s=3.0):
        why = []
        runner = GuardRunner(harness, env=env or {}, settings=lambda: ([], 3000),
                             watched=False, load=lambda listed: Loaded(on=tuple(map(row, rows))),
                             warms=False, seen_path=tmp_path / "seen.json",
                             in_endpoint=harness != "claude",
                             record=lambda text, *a: why.append(text), clear=lambda *a: None)
        call = {"session_id": "s", "tool_name": SHELL[harness], "tool_input": {"command": "ls"},
                "tool_use_id": "c", "cwd": str(tmp_path), "hook_event_name": "PreToolUse"}
        raw, out = json.dumps(call), io.StringIO()
        stream = io.BytesIO(raw.encode()) if harness == "claude" else io.StringIO(raw)
        guards_ping.run(harness, stream=stream, out=out, guards=runner, wait_s=wait_s,
                        env=env or {}, placed={}, seen_path=tmp_path / "seen.json")
        return out.getvalue(), " ".join(why)

    yield check
    hold.gate.set()
    # Only the threads this test started: a thread an earlier test left is not waited on.
    for worker in set(threading.enumerate()) - before:
        if worker.name.startswith("turns-guard"):
            worker.join(5)
    for kind in ("waits", "slow", "late"):
        sys.modules.pop(f"{name}_{kind}", None)


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("rows", [("waits", "slow"), ("waits", "file"), ("late", "slow")])
def test_a_guard_whose_modules_do_not_load_leaves_the_others_to_judge(checked, rows, turned):
    said, why = checked(rows[::-1] if turned else rows)
    assert "the other guard refuses" in said
    assert f"guard mod.{rows[0]} could not check" in why and "it took longer than" in why
    assert why.count("could not check") == 1


@pytest.mark.parametrize("harness,env", [
    ("claude", {}), ("grok", {}), ("grok", {"MOXI_TURNS_GROK_HOST": "1"}), ("opencode", {})])
def test_every_harnesss_check_asks_the_others_beside_a_guard_that_does_not_load(
        checked, harness, env):
    said, why = checked(("waits", "slow"), harness=harness, env=env)
    assert "the other guard refuses" in said
    assert "guard mod.waits could not check" in why


@pytest.mark.parametrize("kind", ["late", "waits"])
@pytest.mark.parametrize("on_error,said", [
    ("allow", "[turns] guard mod.{} could not check this call (it took longer than"),
    ("deny", "turns could not check this call with guard mod.{} (it took longer than")])
def test_a_guard_whose_modules_do_not_load_breaks_at_its_bound_with_its_line(
        checked, caplog, kind, on_error, said):
    answer, _why = checked((f"{kind}:{on_error}",), wait_s=1.5)
    assert said.format(kind) in answer
    assert ('"permissionDecision":"deny"' in answer) is (on_error == "deny")
    assert f"the modules of mod.{kind}'s judge were still loading" in caplog.text


def test_an_import_longer_than_its_judges_bound_still_counts(checked):
    said, why = checked(("slow",), wait_s=2.0)
    assert "the other guard refuses" in said and why == ""


#: The modules a check of a plain call loads, by package: each guards file and what it
#: imports at its top. A guard that needs more imports it in its judge, or names it in
#: `LOADS_FIRST`.
PLAIN_CALL = {
    "moxi": "_guard _guard_impl _harness_rows _mark _win accounts config exit files github "
            "harnesses modules names owned paths proc",
    "moxi_browsers": "engines guard guards lock module places records stores urls",
    "moxi_cloud": "guards module settings triggers",
    "moxi_launcher": "declare_guard guards queue_foreground scope_leave starters wake "
                     "writing_rules",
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
