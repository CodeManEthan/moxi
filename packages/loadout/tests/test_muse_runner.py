"""The hook runner speaks Claude's contract to the command and Muse's to Muse."""

import base64
import json
import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from moxi_loadout import hook_runner, muse_calls
from moxi_loadout.hook_reach import reach

UUID = "0b6f3e52-9a1c-4f7e-8d2a-3c4b5a6d7e8f"
SHELL = "powershell" if os.name == "nt" else "bash"

#: Muse's tool inputs as the runs showed them, Claude's name, and what the guard gets.
TOOLS = {
    SHELL: ({"command": "echo one", "workdir": "SUB", "timeout_ms": 500, "description": "d"},
            "Bash", {"command": "echo one", "timeout": 500, "description": "d"}),
    "read_file": ({"path": "one.md", "offset": 2, "limit": 3}, "Read",
                  {"file_path": "CWD/one.md", "offset": 2, "limit": 3}),
    "write_file": ({"path": "CWD/one.md", "content": "a ünï ✓"}, "Write",
                   {"file_path": "CWD/one.md", "content": "a ünï ✓"}),
    "edit_file": ({"path": "one.md", "find": "a", "replace": "b"}, "Edit",
                  {"file_path": "CWD/one.md", "old_string": "a", "new_string": "b"}),
    "search": ({"pattern": "one", "paths": ["src"], "glob": ["*.py"], "mode": "content"}, "Grep",
               {"pattern": "one", "path": "CWD/src", "glob": "*.py", "mode": "content"}),
    "web_fetch": ({"url": "https://example.com"}, "WebFetch", {"url": "https://example.com"}),
    "web_search": ({"query": "one"}, "WebSearch", {"query": "one"}),
    "mcp__srv__ping": ({"ping": "one"}, "mcp__srv__ping", {"ping": "one"}),
    "subagent_spawn": ({"objective": "one", "task_name": "t", "subagent_type": "uk"}, "Agent",
                       {"objective": "one", "task_name": "t", "subagent_type": "uk"}),
    "monitor": ({"command": "tail -f log", "description": "d", "persistent": False,
                 "timeout_ms": 9}, "Bash",
                {"command": "tail -f log", "description": "d", "persistent": False,
                 "timeout": 9}),
    "read_skill": ({"name": "one"}, "Skill", {"name": "one"}),
    "bash_input" if os.name != "nt" else "powershell_input": (
        {"session_id": "s", "chars": "y\n"}, "bash_input" if os.name != "nt" else "powershell_input",
        {"session_id": "s", "chars": "y\n"}),
    "add_memory": ({"text": "one"}, "add_memory", {"text": "one"}),
}

#: Claude's fields for each tool, by its docs.
CLAUDE_FIELDS = {
    "Bash": {"command", "description", "timeout", "run_in_background"},
    "Edit": {"file_path", "old_string", "new_string", "replace_all"},
    "Read": {"file_path", "offset", "limit"},
    "Write": {"file_path", "content"},
}


def muse_call(name, fields, cwd, *, event="PreToolUse", mode="default", **extra):
    return dict(hook_event_name=event, tool_name=name, tool_input=fields, tool_use_id="c45",
                session_id="s", turn_id="t", cwd=str(cwd), transcript_path=None,
                model="m", permission_mode=mode, model_provider="p", **extra)


def _python(body: str) -> str:
    args = [sys.executable, "-P", "-c", body]
    shell = hook_runner._shell("", dict(os.environ))
    if shell[0] == "powershell.exe":
        return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in args)
    return shlex.join(args)


def guard(seen: Path, answer: str = "", code: int = 0, stderr: str = "") -> str:
    """A guard that keeps what it got, with its folder, and answers as told."""
    return _python(f"""
import json, os, sys
data = json.load(sys.stdin)
data['_dir'] = os.getcwd()
data['_project'] = os.environ.get('CLAUDE_PROJECT_DIR')
with open({str(seen)!r}, 'a', encoding='utf-8') as fh:
    fh.write(json.dumps(data, ensure_ascii=False) + '\\n')
sys.stdout.write({answer!r})
sys.stderr.write({stderr!r})
sys.exit({code})
""")


@pytest.fixture
def runner(tmp_path):
    suffix = ".exe" if os.name == "nt" else ""
    installed = Path(sysconfig.get_path("scripts"), "moxi-loadout-hook" + suffix)
    program = Path(shutil.copy2(installed, tmp_path / ("hörk rünner" + suffix)))
    table = tmp_path / "hôök täble.json"
    cwd = tmp_path / "wörk hére"
    (cwd / "SUB").mkdir(parents=True)
    seen = tmp_path / "seen.jsonl"

    def start(body, *, command=None, event="PreToolUse", matcher="", timeout_s=10,
              encoded=False, answer="", code=0, stderr="", write=True):
        if write:
            entry = dict(event=event, command=command or guard(seen, answer, code, stderr),
                         matcher=matcher, timeout=timeout_s)
            table.write_text(json.dumps({"hooks": {}, "muse": {"guard": entry}, "rules": {}}),
                             encoding="utf-8")
        arg = str(table)
        if encoded:
            arg = base64.urlsafe_b64encode(arg.encode("utf-8")).decode("ascii").rstrip("=")
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        proc = subprocess.run([program, "muse", arg, "guard"], input=body, capture_output=True,
                              timeout=60)
        out = json.loads(proc.stdout) if proc.stdout.strip() else {}
        got = ([json.loads(line) for line in seen.read_text(encoding="utf-8").splitlines()]
               if seen.exists() else [])
        seen.unlink(missing_ok=True)
        return proc, out, got

    return start, cwd


def _fill(value, cwd):
    if isinstance(value, str):
        return value.replace("CWD", str(cwd))
    if isinstance(value, dict):
        return {key: _fill(item, cwd) for key, item in value.items()}
    return value


@pytest.mark.parametrize("own", sorted(TOOLS))
def test_each_muse_tool_reaches_the_guard_in_claudes_terms(runner, own):
    start, cwd = runner
    raw, name, fields = TOOLS[own]
    proc, out, got = start(muse_call(own, _fill(raw, cwd), cwd))
    assert proc.returncode == 0, proc.stderr
    assert out == {}
    [seen] = got
    assert seen["tool_name"] == name
    assert seen["tool_input"] == _fill(fields, cwd)
    assert seen["_project"] == str(cwd)
    if own == SHELL:
        assert seen["cwd"] == seen["_dir"] == str(cwd / "SUB")
    else:
        assert seen["cwd"] == seen["_dir"] == str(cwd)


@pytest.mark.parametrize("own", ["read_file", "write_file", "edit_file"])
def test_a_tool_whose_reach_is_ok_arrives_with_claudes_fields_alone(runner, own):
    start, cwd = runner
    raw, name, _ = TOOLS[own]
    found = reach("muse", {"event": "PreToolUse", "matcher": name}, platform="linux")
    assert not found.partly and not found.off
    _, _, [seen] = start(muse_call(own, _fill(raw, cwd), cwd), matcher=name)
    assert seen["tool_name"] == name
    assert set(seen["tool_input"]) <= CLAUDE_FIELDS[name]
    if "file_path" in seen["tool_input"]:
        assert os.path.isabs(seen["tool_input"]["file_path"])


def test_every_ok_reach_is_one_the_runner_translates():
    """A tool that reads ok in the reach has a name of Claude's and fields Claude has."""
    for own, call in muse_calls.CALLS.items():
        if not call.names or own in muse_calls.SHELLS["win32"]:
            continue
        found = reach("muse", {"event": "PreToolUse", "matcher": call.names[0]},
                      platform="linux")
        if found.partly or found.off:
            continue
        assert call.names[0] in CLAUDE_FIELDS, own
        assert set(call.fields.values()) <= CLAUDE_FIELDS[call.names[0]], own


@pytest.mark.parametrize("own, change, back", [
    (SHELL, {"command": "echo two", "timeout": 9}, {"command": "echo two", "timeout_ms": 9,
                                                    "workdir": "SUB", "description": "d"}),
    ("read_file", {"file_path": "CWD/two.md", "offset": 2, "limit": 3},
     {"path": "CWD/two.md", "offset": 2, "limit": 3}),
    ("write_file", {"file_path": "CWD/one.md", "content": "b"}, {"path": "CWD/one.md",
                                                                 "content": "b"}),
    ("edit_file", {"file_path": "CWD/one.md", "old_string": "a", "new_string": "c"},
     {"path": "one.md", "find": "a", "replace": "c"}),
    ("search", {"pattern": "two", "path": "CWD/src", "glob": "*.md"},
     {"pattern": "two", "paths": ["src"], "glob": ["*.md"], "mode": "content"}),
    ("mcp__srv__ping", {"ping": "two"}, {"ping": "two"}),
])
def test_a_changed_input_goes_back_whole_under_muses_names(runner, own, change, back):
    start, cwd = runner
    raw, _, _ = TOOLS[own]
    answer = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                "updatedInput": _fill(change, cwd)}})
    _, out, _ = start(muse_call(own, _fill(raw, cwd), cwd), answer=answer)
    assert out["hookSpecificOutput"]["updatedInput"] == _fill(back, cwd)


def test_an_unchanged_input_is_not_rewritten(runner):
    start, cwd = runner
    raw, _, fields = TOOLS["edit_file"]
    answer = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                "permissionDecision": "allow",
                                                "updatedInput": _fill(fields, cwd)}})
    _, out, _ = start(muse_call("edit_file", raw, cwd), answer=answer)
    assert "updatedInput" not in out["hookSpecificOutput"]


def test_a_field_muse_has_no_name_for_refuses_when_changed(runner):
    start, cwd = runner
    raw, _, fields = TOOLS["edit_file"]
    answer = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput":
                                                dict(_fill(fields, cwd), replace_all=True)}})
    _, out, _ = start(muse_call("edit_file", raw, cwd), answer=answer)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "replace_all" in out["hookSpecificOutput"]["permissionDecisionReason"]


_EDITS = {"path": "one.md", "edits": [{"find": "a", "replace": "b"},
                                      {"find": "c", "replace": "d"}]}


def test_an_edit_with_parts_is_asked_once_per_part(runner):
    start, cwd = runner
    _, out, got = start(muse_call("edit_file", _EDITS, cwd), matcher="Edit")
    assert out == {}
    assert [seen["tool_input"] for seen in got] == [
        {"file_path": str(cwd / "one.md"), "old_string": "a", "new_string": "b"},
        {"file_path": str(cwd / "one.md"), "old_string": "c", "new_string": "d"}]


def _by_part(cwd, script):
    return _python(f"""
import json, sys
part = json.load(sys.stdin)['tool_input']
{script}
""")


def test_one_refused_part_refuses_the_edit(runner):
    start, cwd = runner
    command = _by_part(cwd, "if part['old_string'] == 'c':\n    sys.stderr.write('no c')\n"
                            "    sys.exit(2)")
    _, out, _ = start(muse_call("edit_file", _EDITS, cwd), command=command)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == "no c"


def test_a_changed_part_goes_back_to_its_place(runner):
    start, cwd = runner
    command = _by_part(cwd, "if part['old_string'] == 'c':\n    print(json.dumps("
                            "{'hookSpecificOutput': {'hookEventName': 'PreToolUse', "
                            "'updatedInput': dict(part, new_string='e')}}))")
    _, out, _ = start(muse_call("edit_file", _EDITS, cwd), command=command)
    assert out["hookSpecificOutput"]["updatedInput"] == {
        "path": "one.md", "edits": [{"find": "a", "replace": "b"},
                                    {"find": "c", "replace": "e"}]}


def test_a_part_changed_to_another_file_refuses_the_edit(runner):
    start, cwd = runner
    command = _by_part(cwd, "print(json.dumps({'hookSpecificOutput': {'hookEventName': "
                            "'PreToolUse', 'updatedInput': dict(part, file_path='/x')}}))")
    _, out, _ = start(muse_call("edit_file", _EDITS, cwd), command=command)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_time_limit_on_the_second_part_keeps_the_first_parts_ask(runner):
    start, cwd = runner
    command = _by_part(cwd, "import time\nif part['old_string'] == 'c':\n    time.sleep(30)\n"
                            "print(json.dumps({'hookSpecificOutput': {'hookEventName': "
                            "'PreToolUse', 'permissionDecision': 'ask'}}))")
    proc, out, _ = start(muse_call("edit_file", _EDITS, cwd), command=command, timeout_s=3)
    assert proc.returncode == 0
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def _pre(decision="", **more):
    specific = {"hookEventName": "PreToolUse", **more}
    if decision:
        specific["permissionDecision"] = decision
    return json.dumps({"hookSpecificOutput": specific})


@pytest.mark.parametrize("mode", ["default", "bypassPermissions", "plan", None])
@pytest.mark.parametrize("answer, code, stderr, on, off", [
    ("", 0, "", None, None),
    (_pre("allow"), 0, "", "allow", "allow"),
    (_pre("deny", permissionDecisionReason="no"), 0, "", "deny", "deny"),
    (_pre("ask", permissionDecisionReason="sure?"), 0, "", "ask", "deny"),
    (_pre("ask", updatedInput={"command": "echo two"}), 0, "", "ask", "deny"),
    (_pre("defer"), 0, "", "deny", "deny"),
    (json.dumps({"continue": False, "stopReason": "stop"}), 0, "", "deny", "deny"),
    (_pre("deny"), 1, "", None, None),
    ("", 2, "WHY-1 ünï ✓\nWHY-2", "deny", "deny"),
    ("not json", 0, "", None, None),
])
def test_each_answer_before_a_call_with_approvals_on_and_off(runner, mode, answer, code,
                                                             stderr, on, off):
    start, cwd = runner
    raw, _, _ = TOOLS[SHELL]
    body = muse_call(SHELL, raw, cwd, mode=mode or "default")
    if not mode:
        del body["permission_mode"]
    proc, out, _ = start(body, answer=answer, code=code, stderr=stderr)
    assert proc.returncode == 0, proc.stderr
    want = on if mode == "default" else off
    got = out.get("hookSpecificOutput", {}).get("permissionDecision")
    assert got == want
    if code == 2:
        assert out["hookSpecificOutput"]["permissionDecisionReason"] == "WHY-1 ünï ✓\nWHY-2"
    if want == "deny" and on == "ask":
        assert "approvals are off" in out["hookSpecificOutput"]["permissionDecisionReason"]


def test_allow_with_context_leaves_the_allow_out(runner):
    start, cwd = runner
    raw, _, _ = TOOLS[SHELL]
    _, out, _ = start(muse_call(SHELL, raw, cwd),
                      answer=_pre("allow", additionalContext="note"))
    assert out == {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "additionalContext": "note"}}


@pytest.mark.parametrize("event, answer, want", [
    ("UserPromptSubmit", {"continue": False, "stopReason": "stop"},
     {"decision": "block", "reason": "stop"}),
    ("UserPromptSubmit", {"decision": "block", "reason": "no"}, {"decision": "block", "reason": "no"}),
    ("PostToolUse", {"continue": False}, {"continue": False}),
    ("SessionStart", {"continue": False}, {"continue": False}),
    ("Stop", {"decision": "block", "reason": "go on"}, {"decision": "block", "reason": "go on"}),
])
def test_answers_at_other_events(runner, event, answer, want):
    start, cwd = runner
    body = dict(hook_event_name=event, session_id="s", cwd=str(cwd), permission_mode="default",
                prompt="p", source="startup", stop_hook_active=False)
    if event == "PostToolUse":
        body |= dict(tool_name=SHELL, tool_input=TOOLS[SHELL][0], tool_response="{}")
    _, out, _ = start(body, event=event, answer=json.dumps(answer))
    assert out == want


def test_muses_reviewer_tool_passes_before_the_table_is_read(runner, tmp_path):
    start, cwd = runner
    body = muse_call(muse_calls.REVIEWER_TOOL, {"decision": "x", "reason": "y"}, cwd)
    (tmp_path / "hôök täble.json").unlink(missing_ok=True)
    proc, out, got = start(body, write=False)
    assert (proc.returncode, out, got, proc.stderr) == (0, {}, [], b"")


@pytest.mark.parametrize("event", ["SubagentStart", "SubagentStop"])
def test_a_reviewer_is_no_subagent_and_a_real_one_runs(runner, event):
    start, cwd = runner
    body = dict(hook_event_name=event, session_id="s", cwd=str(cwd), child_session_id="c")
    _, _, got = start(dict(body, subagent_id="scope-reminder"), event=event)
    assert got == []
    _, _, [seen] = start(dict(body, subagent_id=UUID), event=event)
    assert seen["agent_id"] == UUID


@pytest.mark.parametrize("event", ["PreCompact", "PostCompact"])
def test_muses_hard_trigger_is_claudes_auto(runner, event):
    start, cwd = runner
    body = dict(hook_event_name=event, session_id="s", cwd=str(cwd), trigger="hard")
    _, _, [seen] = start(body, event=event, matcher="auto")
    assert seen["trigger"] == "auto"
    _, _, got = start(body, event=event, matcher="manual")
    assert got == []


def test_the_table_path_may_come_encoded(runner):
    start, cwd = runner
    raw, _, _ = TOOLS[SHELL]
    proc, _, got = start(muse_call(SHELL, raw, cwd), encoded=True)
    assert proc.returncode == 0 and len(got) == 1


def test_a_lone_half_of_an_emoji_in_a_reason_is_replaced(runner):
    start, cwd = runner
    raw, _, _ = TOOLS[SHELL]
    _, out, _ = start(muse_call(SHELL, raw, cwd),
                      answer='{"hookSpecificOutput": {"permissionDecision": "deny", '
                             '"permissionDecisionReason": "x \\ud83d"}}')
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == "x \ufffd"


def test_a_lone_half_of_an_emoji_in_a_changed_input_refuses(runner):
    start, cwd = runner
    raw, _, _ = TOOLS[SHELL]
    _, out, _ = start(muse_call(SHELL, raw, cwd),
                      answer='{"hookSpecificOutput": {"updatedInput": {"command": "x \\ud83d"}}}')
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_child_left_holding_the_pipes_loses_no_refusal(runner):
    start, cwd = runner
    raw, _, _ = TOOLS[SHELL]
    command = _python("""
import subprocess, sys
subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)'])
sys.stderr.write('no')
sys.exit(2)
""")
    proc, out, _ = start(muse_call(SHELL, raw, cwd), command=command)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_failing_hook_lets_the_call_go_on_with_one_line(runner):
    start, cwd = runner
    proc, out, _ = start(muse_call(SHELL, TOOLS[SHELL][0], "relative"))
    assert proc.returncode == 1 and out == {}
    assert proc.stderr.decode().count("\n") == 1


def test_windows_long_path_prefix_is_taken_off():
    assert hook_runner._muse_long("\\\\?\\C:\\p\\sub") == "C:\\p\\sub"
    assert hook_runner._muse_long("/p/sub") == "/p/sub"


def test_mcp_names_try_both_spellings():
    assert muse_calls.mcp_names("mcp__two_b__ping") == ("mcp__two_b__ping", "mcp__two-b__ping")
    assert muse_calls.mcp_names("mcp__two_b__ping", {"two_b": "two-b"}) == ("mcp__two-b__ping",)


def test_a_muse_call_loads_only_muses_table(tmp_path):
    table = tmp_path / "t.json"
    table.write_text(json.dumps({"muse": {"g": {"event": "PreToolUse", "command": "exit 0",
                                                "matcher": "", "timeout": 5}}}))
    body = json.dumps(muse_call(SHELL, TOOLS[SHELL][0], tmp_path)).replace('"SUB"', '""')
    probe = f"""
import io, sys
before = set(sys.modules)
sys.argv = ['moxi-loadout-hook', 'muse', {str(table)!r}, 'g']
sys.stdin = io.TextIOWrapper(io.BytesIO({body.encode()!r}))
from moxi_loadout.hook_runner import main
code = main()
sys.stderr.write(' '.join(sorted(set(sys.modules) - before)))
sys.exit(code)
"""
    proc = subprocess.run([sys.executable, "-P", "-c", probe], text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    loaded = proc.stderr.split()
    assert [name for name in loaded if name.startswith("moxi")] == [
        "moxi_loadout", "moxi_loadout.hook_calls", "moxi_loadout.hook_runner",
        "moxi_loadout.muse_calls"]


@pytest.mark.parametrize("own", muse_calls.SHELLS["win32" if os.name == "nt" else "posix"])
def test_a_hook_on_bash_refuses_each_shell_tool_or_its_row_says_it_doesnt(runner, own):
    """Each of Muse's tools that runs or feeds a shell: a refusing guard on Bash refuses the
    call, or the row of a hook on Bash names what doesn't reach it."""
    start, cwd = runner
    raw = TOOLS["monitor" if own == "monitor" else own if own in TOOLS else SHELL][0]
    if own.endswith("_input"):
        raw = {"session_id": "s", "chars": "rm -rf x\n"}
    _, out, got = start(muse_call(own, raw, cwd), matcher="Bash", code=2, stderr="no")
    refused = out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
    platform = "win32" if os.name == "nt" else "linux"
    said = reach("muse", {"event": "PreToolUse", "matcher": "Bash"}, platform=platform).partly
    if own.endswith("_input"):
        assert not refused and not got
        assert muse_calls.TYPED in said
    else:
        assert refused, own
        assert got[0]["tool_name"] == "Bash"
        assert "chars" not in got[0]["tool_input"]


def test_monitor_goes_to_a_hook_on_bash_with_its_command(runner):
    start, cwd = runner
    raw, _, fields = TOOLS["monitor"]
    _, out, [seen] = start(muse_call("monitor", raw, cwd), matcher="Bash")
    assert out == {}
    assert seen["tool_name"] == "Bash" and seen["tool_input"] == fields
    _, _, [seen] = start(muse_call("monitor", raw, cwd), matcher="Monitor")
    assert seen["tool_name"] == "Monitor"


def test_typed_text_reaches_a_hook_with_no_matcher_under_muses_name(runner):
    start, cwd = runner
    own = muse_calls.SHELLS["win32" if os.name == "nt" else "posix"][2]
    _, _, [seen] = start(muse_call(own, {"session_id": "s", "chars": "y\n"}, cwd))
    assert seen["tool_name"] == own
    assert "command" not in seen["tool_input"]


def test_a_shell_call_whose_work_dir_is_gone_runs_the_guard_in_the_session_dir(runner):
    start, cwd = runner
    gone = cwd / "gone"
    raw = dict(TOOLS[SHELL][0], workdir=str(gone))
    _, out, [seen] = start(muse_call(SHELL, raw, cwd), code=2, stderr="no")
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert seen["_dir"] == str(cwd)
    assert seen["cwd"] == str(gone)


def test_a_session_dir_that_is_gone_runs_the_guard_in_the_runner_dir(runner, tmp_path):
    start, _ = runner
    gone = tmp_path / "gone session"
    raw = dict(TOOLS[SHELL][0], workdir=str(gone / "SUB"))
    _, out, [seen] = start(muse_call(SHELL, raw, gone), code=2, stderr="no")
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert seen["_dir"] == os.getcwd()
    assert seen["cwd"] == str(gone / "SUB")


def test_a_long_network_path_keeps_its_two_backslashes():
    assert hook_runner._muse_long("\\\\?\\UNC\\server\\share\\p") == (
        "\\\\server\\share\\p")
    assert hook_runner._muse_long("\\\\?\\unc\\server\\share") == "\\\\server\\share"


_DENIED = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                  "permissionDecisionReason": "no"}}


@pytest.mark.parametrize("answer", [
    {"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "no",
                            "updatedInput": {"command": "echo two"}}},
    {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                            "permissionDecisionReason": "no", "additionalContext": "c"},
     "systemMessage": "s"},
    {"decision": "block", "reason": "no"},
])
def test_a_refusal_goes_to_muse_in_one_form_alone(runner, answer):
    start, cwd = runner
    _, out, _ = start(muse_call(SHELL, TOOLS[SHELL][0], cwd), answer=json.dumps(answer))
    assert out == _DENIED


@pytest.mark.parametrize("answer, code", [("", 2), (_pre("deny"), 0),
                                          (json.dumps({"decision": "block"}), 0)])
def test_a_refusal_without_words_gets_a_sentence(runner, answer, code):
    start, cwd = runner
    _, out, _ = start(muse_call(SHELL, TOOLS[SHELL][0], cwd), answer=answer, code=code)
    specific = out["hookSpecificOutput"]
    assert specific["permissionDecision"] == "deny"
    assert specific["permissionDecisionReason"] == (
        "A hook refused the call without giving a reason")


def _permission(decision):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest",
                                              "decision": decision}})


def test_permission_request_allow_with_a_changed_input_is_left_out(runner):
    start, cwd = runner
    body = muse_call(SHELL, TOOLS[SHELL][0], cwd, event="PermissionRequest")
    answer = _permission({"behavior": "allow", "updatedInput": {"command": "echo two"}})
    proc, out, got = start(body, event="PermissionRequest", answer=answer)
    assert proc.returncode == 0 and got
    assert out == {}


def test_permission_request_deny_goes_on_as_it_is(runner):
    start, cwd = runner
    body = muse_call(SHELL, TOOLS[SHELL][0], cwd, event="PermissionRequest")
    decision = {"behavior": "deny", "message": "no"}
    _, out, _ = start(body, event="PermissionRequest", answer=_permission(decision))
    assert out == json.loads(_permission(decision))


def test_text_each_part_of_an_edit_adds_after_the_call_is_joined(runner):
    start, cwd = runner
    command = _by_part(cwd, "print(json.dumps({'hookSpecificOutput': {'hookEventName': "
                            "'PostToolUse', 'additionalContext': 'saw ' + part['old_string']}}))")
    body = muse_call("edit_file", _EDITS, cwd, event="PostToolUse", tool_response="{}")
    _, out, _ = start(body, command=command, event="PostToolUse")
    assert out["hookSpecificOutput"]["additionalContext"] == "saw a\nsaw c"
