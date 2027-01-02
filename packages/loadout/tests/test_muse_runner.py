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
from loadout_kit import guard_text

from moxi_loadout import hook_files, hook_runner, muse_calls, shell_rules, stores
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
    # Git Bash turns two backslashes in the argument after -c into one, so the source goes
    # in encoded, without a backslash.
    encoded = base64.b64encode(body.encode("utf-8")).decode("ascii")
    args = [sys.executable, "-P", "-c", f"import base64; exec(base64.b64decode('{encoded}'))"]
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
sys.stdout.buffer.write({answer.encode()!r})
sys.stderr.buffer.write({stderr.encode()!r})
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
        return str(cwd / value[4:]) if value.startswith("CWD/") else value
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


@pytest.mark.parametrize("matcher", ["Bash", "Monitor"])
def test_monitor_reaches_a_guard_under_the_name_it_matches(runner, matcher):
    start, cwd = runner
    raw, _, fields = TOOLS["monitor"]
    proc, out, got = start(muse_call("monitor", raw, cwd), matcher=matcher, code=2, stderr="no")
    assert proc.returncode == 0, proc.stderr
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    [seen] = got
    assert seen["tool_name"] == matcher
    assert seen["tool_input"] == fields


@pytest.mark.parametrize("position", range(3))
def test_a_bash_guard_refuses_each_shell_call_or_its_reach_names_the_gap(runner, position):
    start, cwd = runner
    platform = "win32" if os.name == "nt" else sys.platform
    own = muse_calls.SHELLS["win32" if os.name == "nt" else "posix"][position]
    raw, name, fields = TOOLS[own]
    body = muse_call(own, raw, cwd)
    proc, out, got = start(body, matcher="Bash", code=2, stderr="no")
    assert proc.returncode == 0, proc.stderr
    if position != 2:
        assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
        [seen] = got
        assert seen["tool_name"] == "Bash"
        assert seen["tool_input"] == fields
    else:
        assert out == {} and got == []
        found = reach("muse", {"event": "PreToolUse", "matcher": "Bash"}, platform=platform)
        assert "Text typed into a shell that is already running doesn't reach it" in found.partly
        _, _, [seen] = start(body)
        assert seen["tool_name"] == name
        assert seen["tool_input"] == fields


@pytest.mark.parametrize("session_exists", [True, False])
def test_a_guard_runs_when_the_requested_workdir_is_gone(runner, session_exists):
    start, cwd = runner
    session_dir = cwd if session_exists else cwd / "missing session"
    work_dir = session_dir / "missing workdir"
    body = muse_call(SHELL, {"command": "echo no", "workdir": str(work_dir)}, session_dir)
    proc, out, got = start(body, matcher="Bash", code=2)
    assert proc.returncode == 0, proc.stderr
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    [seen] = got
    assert seen["cwd"] == str(work_dir)
    assert seen["_project"] == str(session_dir)
    assert Path(seen["_dir"]).samefile(cwd if session_exists else Path.cwd())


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
    assert guard_text(out["hookSpecificOutput"]["permissionDecisionReason"]) == "no c"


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
    assert proc.returncode == (1 if code == 1 else 0), proc.stderr
    want = on if mode == "default" else off
    got = out.get("hookSpecificOutput", {}).get("permissionDecision")
    assert got == want
    if code == 2:
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        assert guard_text(reason) == "WHY-1 ünï ✓\nWHY-2"
    if want == "deny" and on == "ask":
        assert "approvals are off" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize("mode", ["default", "bypassPermissions"])
def test_an_ask_that_changes_input_is_denied(runner, mode):
    start, cwd = runner
    body = muse_call(SHELL, TOOLS[SHELL][0], cwd, mode=mode)
    proc, out, _ = start(body, answer=_pre("ask", permissionDecisionReason="Check this",
                                           updatedInput={"command": "echo changed"}))
    assert proc.returncode == 0, proc.stderr
    assert out == {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "Check this. The hook changed the tool input while asking "
                                    "for approval, so loadout refuses the call.",
    }}


def test_an_ask_with_unchanged_input_still_asks(runner):
    start, cwd = runner
    body = muse_call(SHELL, TOOLS[SHELL][0], cwd)
    answer = _pre("ask", permissionDecisionReason="Check this",
                  updatedInput={"command": body["tool_input"]["command"]})
    proc, out, _ = start(body, answer=answer)
    assert proc.returncode == 0, proc.stderr
    assert out == json.loads(_pre("ask", permissionDecisionReason="Check this"))


def test_allow_with_context_leaves_the_allow_out(runner):
    start, cwd = runner
    raw, _, _ = TOOLS[SHELL]
    _, out, _ = start(muse_call(SHELL, raw, cwd),
                      answer=_pre("allow", additionalContext="note"))
    assert out == {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "additionalContext": "note"}}


@pytest.mark.parametrize("answer, code, reason", [
    (_pre("deny", permissionDecisionReason="no", updatedInput={"command": "echo yes"}), 0, "no"),
    (json.dumps({"decision": "block", "reason": "old form"}), 0, "old form"),
    ("", 2, "no"),
])
def test_a_pre_tool_refusal_has_only_muses_deny_fields(runner, answer, code, reason):
    start, cwd = runner
    proc, out, _ = start(muse_call(SHELL, TOOLS[SHELL][0], cwd), answer=answer, code=code,
                         stderr=reason if code == 2 else "")
    assert proc.returncode == 0, proc.stderr
    denied = out["hookSpecificOutput"]
    denied["permissionDecisionReason"] = guard_text(denied["permissionDecisionReason"])
    assert out == {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                          "permissionDecision": "deny",
                                          "permissionDecisionReason": reason}}


def test_muse_fills_an_empty_exit_two_reason():
    answer = hook_runner._answer("PreToolUse", 2, b"", b"", None)
    out = hook_runner._muse_limits("PreToolUse", answer, {})
    assert out["hookSpecificOutput"]["permissionDecisionReason"] == "A hook refused the call"


@pytest.mark.parametrize("extra", [
    {"updatedInput": {"command": "echo changed"}},
    {"updatedPermissions": []},
    {"unknownField": "unknown"},
])
def test_a_permission_request_cannot_approve_with_an_unsupported_field(runner, extra):
    start, cwd = runner
    event = "PermissionRequest"
    decision = {"behavior": "allow", **extra}
    answer = {"hookSpecificOutput": {"hookEventName": event, "decision": decision}}
    proc, out, got = start(muse_call(SHELL, TOOLS[SHELL][0], cwd, event=event),
                           event=event, answer=json.dumps(answer))
    assert proc.returncode == 0, proc.stderr
    assert len(got) == 1
    assert out == {}


def test_a_permission_request_can_allow_without_changes(runner):
    start, cwd = runner
    event = "PermissionRequest"
    answer = {"hookSpecificOutput": {"hookEventName": event, "decision": {"behavior": "allow"}}}
    proc, out, _ = start(muse_call(SHELL, TOOLS[SHELL][0], cwd, event=event),
                         event=event, answer=json.dumps(answer))
    assert proc.returncode == 0, proc.stderr
    assert out == answer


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


# Extra fields from Claude's JSON output and each event's decision-control schema.
# Each field is tested separately so a working control cannot hide a dropped answer.
_COMMON_OUTPUT = {
    "suppressOutput": True,
    "systemMessage": "warning",
    "terminalSequence": "notification",
}
_CLAUDE_SPECIFIC_OUTPUT = {
    "PostToolUse": {
        "classifierContext": "note for the classifier",
        "updatedMCPToolOutput": "replacement",
        "updatedToolOutput": "replacement",
    },
    "SessionStart": {
        "initialUserMessage": "first message",
        "reloadSkills": True,
        "sessionTitle": "title",
        "watchPaths": ["/project/example"],
    },
    "UserPromptSubmit": {"sessionTitle": "title", "suppressOriginalPrompt": True},
}
_BLOCK = {"decision": "block", "reason": "refused"}
_STOP = {"continue": False, "stopReason": "stopped"}


_MUSE_ANSWERS = [
    ("PermissionRequest", _STOP, _STOP, False),
    ("PostCompact", _STOP, {}, False),
    ("PostToolUse", _BLOCK, _BLOCK, True),
    ("PostToolUse", _STOP, _STOP, True),
    ("PostToolUseFailure", _STOP, _STOP, True),
    ("PreCompact", _BLOCK, _BLOCK, False),
    ("PreToolUse", _BLOCK, json.loads(_pre("deny", permissionDecisionReason="refused")), True),
    ("SessionEnd", _STOP, {}, False),
    ("SessionStart", _STOP, _STOP, True),
    ("Stop", _BLOCK, _BLOCK, False),
    ("SubagentStart", _STOP, _STOP, True),
    ("SubagentStop", _BLOCK, _BLOCK, False),
    ("UserPromptSubmit", _BLOCK, _BLOCK, True),
    ("UserPromptSubmit", _STOP, {"decision": "block", "reason": "stopped"}, True),
]


def _mixed_muse_answers():
    for event, limit, expected_limit, keeps_context in _MUSE_ANSWERS:
        context = {"additionalContext": "context"}
        wanted_context = {"hookSpecificOutput": {"hookEventName": event, **context}}
        kind = "stop" if "continue" in limit else "block"
        answers = ((kind, limit, {}, expected_limit),
                   ("context", {}, context, wanted_context if keeps_context else {}))
        extras = [("alone", {}, {}), ("unknown", {}, {"unknownField": "unknown"})]
        extras.extend((field, {field: value}, {}) for field, value in _COMMON_OUTPUT.items())
        extras.extend((field, {}, {field: value})
                      for field, value in _CLAUDE_SPECIFIC_OUTPUT.get(event, {}).items())
        for effect, base, output, want in answers:
            for field, top, specific in extras:
                answer = {**base, **top, "hookSpecificOutput": {"hookEventName": event,
                                                               **output, **specific}}
                yield pytest.param(event, answer, want, id=f"{event}-{effect}-{field}")


@pytest.mark.parametrize("event, answer, want", tuple(_mixed_muse_answers()))
def test_muse_rebuilds_limit_and_context_with_mixed_fields(
    tmp_path, monkeypatch, capsysbinary, event, answer, want,
):
    table = tmp_path / "table.json"
    table.write_text(json.dumps({"muse": {"guard": {"event": event, "command": "guard"}}}),
                     encoding="utf-8")
    body = muse_call(SHELL, TOOLS[SHELL][0], tmp_path, event=event, subagent_id=UUID)
    monkeypatch.setattr(hook_runner, "_run_command",
                        lambda *_: (0, json.dumps(answer).encode(), b""))
    assert hook_runner._run_muse(str(table), "guard", json.dumps(body).encode()) == 0
    stdout, stderr = capsysbinary.readouterr()
    assert stderr == b""
    assert (json.loads(stdout) if stdout else {}) == want


@pytest.mark.parametrize("extra", [
    {},
    {"interrupt": True},
    {"unknownField": "unknown"},
    {"updatedInput": {"command": "echo changed"}},
    {"updatedPermissions": []},
])
def test_a_permission_request_keeps_denial_and_message(runner, extra):
    start, cwd = runner
    event = "PermissionRequest"
    deny = {"behavior": "deny", "message": "Do not run this"}
    answer = {"hookSpecificOutput": {"hookEventName": event, "decision": {**deny, **extra}}}
    proc, out, _ = start(muse_call(SHELL, TOOLS[SHELL][0], cwd, event=event),
                         event=event, answer=json.dumps(answer))
    assert proc.returncode == 0, proc.stderr
    assert out == {"hookSpecificOutput": {"hookEventName": event, "decision": deny}}


def test_a_permission_request_denial_survives_a_multi_part_edit(runner):
    start, cwd = runner
    event = "PermissionRequest"
    command = _by_part(cwd, """
decision = {'behavior': 'deny', 'message': 'No a', 'interrupt': True}
if part['old_string'] != 'a':
    decision = {'behavior': 'allow'}
print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PermissionRequest',
                                         'decision': decision}}))
""")
    proc, out, _ = start(muse_call("edit_file", _EDITS, cwd, event=event),
                         event=event, command=command)
    assert proc.returncode == 0, proc.stderr
    assert out == {"hookSpecificOutput": {
        "hookEventName": event, "decision": {"behavior": "deny", "message": "No a"},
    }}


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
    assert hook_runner._muse_long(r"\\?\UNC\server\share\p") == r"\\server\share\p"
    assert hook_runner._muse_long("/p/sub") == "/p/sub"


def test_the_runner_starts_a_guard_in_a_workdir_with_a_long_path_prefix(runner):
    start, cwd = runner
    work_dir = cwd / "SUB"
    raw = {"command": "echo no", "workdir": muse_calls.LONG_PATH + str(work_dir)}
    proc, out, got = start(muse_call(SHELL, raw, cwd), matcher="Bash", code=2)
    assert proc.returncode == 0, proc.stderr
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    [seen] = got
    assert seen["cwd"] == str(work_dir)
    assert Path(seen["_dir"]).samefile(work_dir)


def test_mcp_names_try_both_spellings():
    assert muse_calls.mcp_names("mcp__two_b__ping") == ("mcp__two_b__ping", "mcp__two-b__ping")
    assert muse_calls.mcp_names("mcp__two_b__ping", {"two_b": "two-b"}) == ("mcp__two-b__ping",)


def test_post_tool_use_keeps_context_from_all_edit_parts(runner):
    start, cwd = runner
    raw = {"path": "one.md", "edits": [{"find": "first", "replace": "A"},
                                       {"find": "second", "replace": "B"}]}
    event = "PostToolUse"
    command = _python("""
import json, sys
part = json.load(sys.stdin)['tool_input']['old_string']
print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse',
                                         'additionalContext': part}}))
""")
    proc, out, _ = start(muse_call("edit_file", raw, cwd, event=event), command=command, event=event)
    assert proc.returncode == 0, proc.stderr
    assert out["hookSpecificOutput"]["additionalContext"] == "first\nsecond"


_CMD_DIRS = [
    "two  spaces",
    "a & b&c",
    "Program Files (x86)",
    "50% off",
    "x %PATH% y",
    "x %NOSUCH% y",
    "hey! you!x!",
    "O'Brien d'x",
    "é ü 漢字 ñ",
    "q" * 85,
    "a^b ^c",
    "a,b;c=d e",
    "[a] {b} @c #d $e ~f `g +h",
    "-a .b",
    "a&b",
    "a & (x86) 50% !é! ^t",
]


@pytest.mark.parametrize(("shell", "dirname"),
                         [("cmd.exe", name) for name in _CMD_DIRS] if os.name == "nt"
                         else [(name, "héne O'Brien") for name in ("sh", "bash", "zsh", "fish")])
def test_muses_settings_command_starts_the_runner(runner, tmp_path, monkeypatch, shell, dirname):
    program_shell = shutil.which(shell)
    if program_shell is None:
        pytest.skip(f"{shell} is not installed")
    _, cwd = runner
    table = tmp_path / "tëst O'Brien.json"
    seen = tmp_path / "placed-guard.jsonl"
    line = {"event": "PreToolUse", "command": guard(seen, code=2, stderr="no"),
            "matcher": "Bash", "timeout": 8}
    table.write_text(json.dumps({"muse": {"guard": line}}), encoding="utf-8")
    monkeypatch.setattr(stores, "hooks_path", lambda: table)
    name = hook_files.SCRIPT + (".exe" if os.name == "nt" else "")
    runner_dir = tmp_path / dirname
    runner_dir.mkdir()
    program = Path(shutil.copy2(Path(sysconfig.get_path("scripts"), name), runner_dir / name))
    command = hook_files.runner_command(program, "muse", "guard", windows=os.name == "nt")
    body = json.dumps(muse_call(SHELL, {"command": "echo ignored"}, cwd), ensure_ascii=False)
    argv = (subprocess.list2cmdline([program_shell, "/d", "/c"]) + " " + command
            if os.name == "nt" else [program_shell, "-c", command])
    proc = subprocess.run(argv, input=body.encode(), capture_output=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    [call] = seen.read_text(encoding="utf-8").splitlines()
    assert Path(json.loads(call)["_dir"]).samefile(cwd)


@pytest.mark.parametrize("rules", [False, True], ids=["hook", "permission-rule"])
def test_a_muse_call_loads_only_its_tables(tmp_path, rules):
    table = tmp_path / "t.json"
    table.write_text(json.dumps({"muse": {"g": {"event": "PreToolUse", "command": "exit 0",
                                                "matcher": "", "timeout": 5}},
                                 "rules": {"limit": {"ask": [["git", "status"]]}}}))
    hook = muse_calls.RULES_HOOK if rules else "g"
    fields = {"command": "git status"} if rules else {"command": "echo one"}
    body = json.dumps(muse_call(SHELL, fields, tmp_path))
    probe = f"""
import io, sys
before = set(sys.modules)
sys.argv = ['moxi-loadout-hook', 'muse', {str(table)!r}, {hook!r}]
sys.stdin = io.TextIOWrapper(io.BytesIO({body.encode()!r}))
from moxi_loadout.hook_runner import main
code = main()
sys.stderr.write(' '.join(sorted(set(sys.modules) - before)))
sys.exit(code)
"""
    proc = subprocess.run([sys.executable, "-P", "-c", probe], text=True, capture_output=True,
                          timeout=60)
    assert proc.returncode == 0, proc.stderr
    loaded = proc.stderr.split()
    expected = [
        "moxi_loadout", "moxi_loadout.hook_calls", "moxi_loadout.hook_runner",
        "moxi_loadout.muse_calls"]
    if rules:
        assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"
        expected += ["moxi_loadout.shell_rules", "moxi_turns", "moxi_turns.guards",
                     "moxi_turns.guards.shell"]
    elif os.name == "nt":
        expected.insert(3, "moxi_loadout.hook_windows")
    assert [name for name in loaded if name.startswith("moxi")] == expected


RULES = {
    "ask-git": {"ask": [["git", "status"]]},
    "ask-items": {"ask": [["Get-Item", "one"]]},
    "deny-push": {"deny": [["git", "push"]]},
}


@pytest.mark.parametrize(("dialect", "text", "action", "unread"), [
    ("sh", "X=1 env /usr/bin/git push origin", "deny", False),
    ("sh", "git pushx", None, False),
    ("sh", "echo 'git push'", None, False),
    ("sh", "git status && echo \"$(git push)\"", "deny", False),
    ("sh", "cat <(git push)", "deny", False),
    ("sh", """bash -c "bash -c 'git push'" """, "deny", False),
    ("sh", "git status; echo 'git", "deny", True),
    ("sh", """eval 'git push'""", "deny", True),
    ("sh", "$program git push", "deny", True),
    ("sh", "echo 'git-status", None, False),
    ("powershell", r"& 'C:\Program Files\Git\git.exe' push", "deny", False),
    ("powershell", "git status; Write-Output $(git push)", "deny", False),
    ("powershell", "Invoke-Expression 'Get-Item one'", "ask", True),
    ("powershell", "powershell -EncodedCommand git", "deny", True),
])
def test_shell_rules_read_compounds_and_keep_limits(dialect, text, action, unread):
    assert shell_rules.reader() is not None
    found = shell_rules.decision(text, dialect, RULES, typed=False)
    assert ((found[0], found[-1]) if found else (None, False)) == (action, unread)


def test_shell_rules_without_turns_use_whole_words(monkeypatch):
    monkeypatch.setattr(shell_rules, "reader", lambda: None)
    assert shell_rules.decision("git deploy", "sh", RULES, typed=False) == (
        "deny", "deny-push", ["git", "push"], True)
    assert shell_rules.decision("git-deploy", "sh", RULES, typed=False) is None


def test_a_muse_ask_wins_over_an_allow_in_either_order(tmp_path):
    platform = "win32" if os.name == "nt" else "posix"
    tool = muse_calls.SHELLS[platform][0]
    program = Path(sysconfig.get_path("scripts"), hook_files.SCRIPT
                   + (".exe" if os.name == "nt" else ""))
    for limits in ({"ask": [["git", "push"]], "allow": [["git", "push"]]},
                   {"allow": [["git", "push"]], "ask": [["git", "push"]]}):
        table = tmp_path / "rules.json"
        table.write_text(json.dumps({"rules": {"guard": limits}}), encoding="utf-8")
        body = json.dumps(muse_call(tool, {"command": "git push"}, tmp_path)).encode()
        result = subprocess.run([program, "muse", str(table), muse_calls.RULES_HOOK],
                                input=body, capture_output=True, timeout=60)
        assert result.returncode == 0, result.stderr
        answer = json.loads(result.stdout)["hookSpecificOutput"]
        assert answer["permissionDecision"] == "ask"


def test_muse_rules_ignore_pis_rules(tmp_path):
    table = tmp_path / "rules.json"
    table.write_text(json.dumps({"rules": {}, "pi_rules": RULES}), encoding="utf-8")
    platform = "win32" if os.name == "nt" else "posix"
    tool = muse_calls.SHELLS[platform][0]
    body = json.dumps(muse_call(tool, {"command": "git push"}, tmp_path)).encode()
    program = Path(sysconfig.get_path("scripts"), hook_files.SCRIPT
                   + (".exe" if os.name == "nt" else ""))
    result = subprocess.run([program, "muse", str(table), muse_calls.RULES_HOOK],
                            input=body, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == b""


@pytest.mark.parametrize(("position", "mode", "text", "decision"), [
    (0, "default", "git status", "ask"),
    (0, "bypassPermissions", "git status", "deny"),
    (1, "default", "git push", "deny"),
    (2, "default", "git", "deny"),
])
def test_muse_rules_through_the_runner_program(tmp_path, position, mode, text, decision):
    table = tmp_path / "rules.json"
    table.write_text(json.dumps({"rules": RULES}), encoding="utf-8")
    platform = "win32" if os.name == "nt" else "posix"
    tool = muse_calls.SHELLS[platform][position]
    fields = {"chars" if position == 2 else "command": text}
    body = json.dumps(muse_call(tool, fields, tmp_path, mode=mode)).encode()
    program = Path(sysconfig.get_path("scripts"), hook_files.SCRIPT
                   + (".exe" if os.name == "nt" else ""))
    result = subprocess.run([program, "muse", str(table), muse_calls.RULES_HOOK],
                            input=body, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)["hookSpecificOutput"]
    assert answer["hookEventName"] == "PreToolUse"
    assert answer["permissionDecision"] == decision
    assert ("deny-push" if position else "ask-git") in answer["permissionDecisionReason"]
    if position == 2:
        assert "couldn't read" in answer["permissionDecisionReason"]
    if mode == "bypassPermissions":
        assert "approvals are off" in answer["permissionDecisionReason"]
