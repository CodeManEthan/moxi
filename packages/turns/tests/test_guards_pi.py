"""turns' guards on Pi: each Pi tool judged by its field, a call a `codemode` script makes
judged as the model's own, the removal patterns the extension's own shell tools, the table
Pi's endpoint sends, the stand-ins in a stamped Pi session, and no ask step on Pi."""

from __future__ import annotations

import json
import re

import pytest

import removal_cases
from moxi_turns import pi_endpoint
from moxi_turns import run_limit as rl
from moxi_turns import tool_list as tl
from moxi_turns.guards import (GUARDS, HARNESSES, Deny, Found, Guard, Loaded, On, ToolCall,
                               seen, touched_files)
from moxi_turns.guards import removal
from moxi_turns.guards.run import GuardRunner, decide

BY_NAME = {g.name: g for g in GUARDS}
SHIPPED = {g.name: Found(f"turns.{g.name}", g, "module", module="turns") for g in GUARDS}
#: A command the removal guard refuses: an `rm` with a `*` after a change of folder.
RM_AFTER_CD = "cd build && rm -rf *"


@pytest.fixture(autouse=True)
def own_marks(monkeypatch, tmp_path):
    """Run-limit marks in the test's own folder."""
    rl._reset()
    monkeypatch.setattr(rl, "store_dir", lambda harness, env=None: tmp_path / "marks" / harness)
    yield
    rl._reset()


def pi_call(tool: str, tool_input: dict, **kw) -> ToolCall:
    """A Pi call as the extension sends it, the model's or a `codemode` script's alike:
    the tool's own name and input, and no agent id (Pi has no subagents)."""
    return ToolCall(harness="pi", session_id="pi-s1", agent_id=None, tool=tool,
                    tool_use_id=kw.pop("tool_use_id", "call_1"), input=tool_input, **kw)


def runner(env: dict, loaded: Loaded, tmp_path) -> GuardRunner:
    return GuardRunner("pi", env=env, settings=lambda: ([], 3000),
                       load=lambda _on: loaded, record=lambda *a: None,
                       clear=lambda *a: None, seen_path=tmp_path / "seen.json")


# -- the table's rows --------------------------------------------------------------------

def test_pi_is_the_last_harness_a_guard_may_name():
    assert HARNESSES[-1] == "pi"
    assert Guard("g", {"pi": ("read", "mcp__srv__tool")}, deny="no").problems() == []


def test_the_shipped_guards_name_pis_tools():
    assert BY_NAME["removal"].patterns("pi") == ("bash", "powershell")
    assert BY_NAME["kill"].patterns("pi") == ("bash", "powershell")
    assert BY_NAME["tool-list"].patterns("pi") == ("*",)
    assert BY_NAME["run-limit"].patterns("pi") == ("*",)
    # Pi has no subagent tool and no question tool, so these name nothing there.
    assert BY_NAME["no-nested-agents"].patterns("pi") == ()
    assert BY_NAME["question-mode"].patterns("pi") == ()
    assert all(g.problems() == [] for g in GUARDS)


def test_the_removal_patterns_are_the_extensions_shell_tools():
    source = pi_endpoint.extension_path().read_text("utf-8")
    found = re.search(r"^const SHELL_TOOLS = (.*)$", source, re.MULTILINE)
    assert found is not None
    assert tuple(json.loads(found.group(1))) == BY_NAME["removal"].patterns("pi")


def test_an_ask_step_guard_naming_a_pi_pattern_is_refused():
    g = Guard("g", {"claude": ("Bash",), "pi": ("bash",)}, deny="no", step="ask")
    assert g.problems() == ["turns has no ask step on pi"]
    assert Guard("g", {"pi": ("bash",)}, deny="no").problems() == []


# -- each tool by its field --------------------------------------------------------------

@pytest.mark.parametrize("tool", ["bash", "powershell"])
def test_removal_judges_a_pi_shell_call_by_its_command(tool):
    got = removal.judge(pi_call(tool, {"command": RM_AFTER_CD}))
    assert isinstance(got, Deny) and got.reason == removal.REASON_T_UNWATCHED
    assert removal.judge(pi_call(tool, {"command": "rm -rf build/out"})) is None
    assert removal.judge(pi_call(tool, {"command": 3})) is None


@pytest.mark.parametrize("label,command,expect", removal_cases.CASES,
                         ids=[c[0] for c in removal_cases.CASES])
def test_removal_judges_on_pi_as_on_codex(label, command, expect):
    codex = removal.refusal(command, "codex")
    assert (codex is not None) == (expect == "T")
    assert removal.refusal(command, "pi") == codex


def test_pis_write_is_read_by_path_and_content():
    [f] = touched_files(pi_call("write", {"path": "src/a.py", "content": "x = 1\n"}))
    assert (f.path, f.kind, f.text) == ("src/a.py", "write", "x = 1\n")
    assert touched_files(pi_call("write", {"path": "a"})) == ()
    assert touched_files(pi_call("write", {"file_path": "a", "content": "x"})) == ()


def test_pis_edit_is_read_by_path_and_each_edits_new_text():
    edits = [{"oldText": "a", "newText": "one"}, {"oldText": "b", "newText": "two"}]
    [f] = touched_files(pi_call("edit", {"path": "src/a.py", "edits": edits}))
    assert (f.path, f.kind, f.text) == ("src/a.py", "write", "one\ntwo")
    # As Pi takes them: a single edit for the list, and a top-level pair as one more.
    [single] = touched_files(pi_call("edit", {"path": "a", "edits": edits[0]}))
    assert single.text == "one"
    [legacy] = touched_files(pi_call("edit", {"path": "a", "oldText": "c", "newText": "3"}))
    assert legacy.text == "3"
    [both] = touched_files(pi_call("edit", {"path": "a", "edits": edits[:1],
                                            "oldText": "c", "newText": "3"}))
    assert both.text == "one\n3"
    for bad in ({"path": "a", "edits": []}, {"path": "a", "edits": [{"oldText": "a"}]},
                {"path": "a", "edits": "not a list"}, {"edits": edits},
                {"path": "", "edits": edits}):
        assert touched_files(pi_call("edit", bad)) == (), bad


def test_other_harnesses_writers_read_as_before():
    claude = ToolCall(harness="claude", session_id="s", agent_id=None, tool="Edit",
                      input={"file_path": "a", "new_string": "n"})
    assert [(f.path, f.text) for f in touched_files(claude)] == [("a", "n")]
    # Pi's names are Pi's alone.
    opencode_edit = ToolCall(harness="opencode", session_id="s", agent_id=None, tool="edit",
                             input={"path": "a", "edits": [{"newText": "n"}]})
    assert touched_files(opencode_edit) == ()


# -- a codemode script's calls -----------------------------------------------------------

def test_a_nested_codemode_call_is_matched_and_refused_like_the_models(tmp_path):
    loaded = Loaded(on=(On(SHIPPED["removal"], ("switch",)),))
    r = runner({}, loaded, tmp_path)
    try:
        r.reload()
        # The extension sends a call inside a codemode script under the tool's own name.
        nested = pi_call("bash", {"command": RM_AFTER_CD}, tool_use_id="call_1/1")
        model = pi_call("bash", {"command": RM_AFTER_CD})
        for call in (nested, model):
            d = decide(r.entries, call.tool, call.agent_id, call.input)
            assert d.covering == ("turns.removal",) and d.ask == ("turns.removal",)
            got = r.ask(call, d.ask)
            assert got.deny == removal.REASON_T_UNWATCHED
        # codemode's own call is not a shell call, so removal doesn't cover it.
        own = decide(r.entries, "codemode", None, {"code": "await bash({command: 'ls'})"})
        assert own.covering == ()
    finally:
        r.close()


# -- the table Pi's endpoint sends -------------------------------------------------------

def test_pis_table_lists_removal_tool_list_and_run_limit_when_they_are_on(tmp_path):
    env = {tl.TOOLS_ENV: tl.stamp(["read"], str(tmp_path)),
           rl.RUN_LIMIT_ENV: rl.run_limit_stamp(60, 10)}
    loaded = Loaded(on=(On(SHIPPED["removal"], ("switch",)),
                        On(SHIPPED["tool-list"], ("sessions",)),
                        On(SHIPPED["run-limit"], ("sessions",))))
    r = runner(env, loaded, tmp_path)
    try:
        table = r.reload()
        by_id = {e["id"]: e for e in table}
        assert set(by_id) == {"turns.removal", tl.GUARD_ID, rl.GUARD_ID}
        assert by_id["turns.removal"]["calls"] == ["bash", "powershell"]
        assert by_id[tl.GUARD_ID]["calls"] == ["*"] and by_id[rl.GUARD_ID]["calls"] == ["*"]
        assert r.stand_in == []
    finally:
        r.close()


def test_a_stamped_pi_session_whose_table_lacks_the_guards_gets_their_stand_ins(tmp_path):
    env = {tl.TOOLS_ENV: tl.stamp(["read", rl.REPORT_COMMAND], str(tmp_path)),
           rl.RUN_LIMIT_ENV: rl.run_limit_stamp(60, 10)}
    r = runner(env, Loaded(), tmp_path)
    try:
        table = r.reload()
        ids = [e["id"] for e in table]
        assert ids == ["stand-in:tool_list", "stand-in:run_limit"]
        assert table[0]["deny"] == tl.NO_GUARD and table[0]["calls"] == ["*"]
        assert table[1]["calls"] == ["*"] and table[1]["judge"] is True
        # Pi gets entries, not names for a runner.
        assert r.stand_in == []
        read = pi_call("read", {"path": "a"}, env=env, turn_started_at=100.0)
        assert decide(r.entries, "read", None, {"path": "a"}).deny == tl.NO_GUARD
        assert r.ask(read, ["stand-in:run_limit"]).deny == rl.NO_GUARD
        assert rl.run_limit_reached("pi", "pi-s1") is True
    finally:
        r.close()


def test_the_removal_stand_in_covers_pis_shell_tools():
    # turns' config doesn't read, and the record says removal was on.
    [entry, *rest] = seen.stand_ins({"removal": True}, Loaded(), "pi", config_ok=False)
    assert rest == []
    assert entry.id == seen.STAND_IN_PREFIX + "removal"
    leg = entry.to_leg()
    assert leg["calls"] == ["bash", "powershell"]
    assert leg["deny"] == seen.STAND_IN_REASONS["removal"]
    assert decide([entry], "bash", None, {"command": RM_AFTER_CD}).deny == \
        seen.STAND_IN_REASONS["removal"]
    assert decide([entry], "read", None, {"path": "a"}).covering == ()
    # No-nested-agents names nothing on Pi, so its fact has no stand-in there.
    assert seen.stand_ins({"no_nested_agents": True}, Loaded(), "pi", config_ok=False) == []
