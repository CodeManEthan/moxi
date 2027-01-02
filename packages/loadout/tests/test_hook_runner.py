"""The hook runner speaks Claude's contract to the command and Grok's to the caller."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest
from loadout_kit import GIT_BASH_TMP_WARNING, guard_text
from test_muse_runner import _python as _portable_python
from test_muse_runner import muse_call

from moxi_loadout import grok_calls, hook_runner
from moxi_loadout.hook_reach import reach


def call(name, fields, cwd, *, event="PreToolUse", **extra):
    return dict(tool_name=name, tool_input=fields, cwd=str(cwd), hook_event_name=event,
                hookEventName=event, sessionId="test", **extra)


_PATCH = ("*** Begin Patch\n*** Add File: new.md\n+hello\n*** Update File: old.md\n"
          "*** Move to: moved.md\n@@\n-old\n+new\n*** Delete File: gone.md\n*** End Patch")

# Input fields from the four Grok tool sets, with Claude names and changed fields.
_NORMAL = {
    "ask_user_question": ({"questions": [{"question": "One?", "multi_select": True}]},
                          "AskUserQuestion", {"questions": [{"question": "One?", "multiSelect": True}]}),
    "enter_plan_mode": ({}, "EnterPlanMode", {}),
    "exit_plan_mode": ({}, "ExitPlanMode", {}),
    "get_command_or_subagent_output": ({"task_ids": ["one"]}, "TaskOutput", {"task_ids": ["one"]}),
    "grep": ({"pattern": "one", "path": "src", "glob": "*.py"}, "Grep", {}),
    "image_edit": ({}, "image_edit", {}),
    "image_gen": ({}, "image_gen", {}),
    "image_to_video": ({}, "image_to_video", {}),
    "kill_command_or_subagent": ({"task_id": "one"}, "TaskStop", {"task_id": "one"}),
    "list_dir": ({"target_directory": "src"}, "LS", {"path": "src"}),
    "lsp": ({}, "LSP", {}),
    "monitor": ({"command": "echo one"}, "Bash", {"command": "echo one"}),
    "read_file": ({"target_file": "one", "offset": 2}, "Read", {"file_path": "one", "offset": 2}),
    "reference_to_video": ({}, "reference_to_video", {}),
    "run_terminal_command": ({"command": "echo one", "description": "one", "block_until_ms": 3},
                             "Bash", {"command": "echo one", "description": "one"}),
    "scheduler_create": ({"prompt": "one"}, "CronCreate", {}),
    "scheduler_delete": ({"task_id": "one"}, "CronDelete", {}),
    "scheduler_list": ({}, "CronList", {}),
    "search_replace": ({"file_path": "one", "old_string": "a", "new_string": "b"}, "Edit",
                       {"file_path": "one", "old_string": "a", "new_string": "b"}),
    "search_tool": ({"query": "one", "limit": 4}, "ToolSearch", {}),
    "send_feedback": ({}, "send_feedback", {}),
    "spawn_subagent": ({"prompt": "one", "description": "one", "subagent_type": "explore"},
                       "Agent", {"subagent_type": "Explore"}),
    "todo_write": ({"todos": [{"content": "one", "status": "pending", "id": "1"}]}, "TodoWrite", {}),
    "use_tool": ({"tool_name": "two-b__ping", "tool_input": {"ping": "one"}},
                 "mcp__two-b__ping", {"ping": "one"}),
    "wait_commands_or_subagents": ({"task_ids": ["one"]}, "TaskOutput", {}),
    "web_fetch": ({}, "WebFetch", {}),
    "web_search": ({}, "WebSearch", {}),
    "workflow": ({"source": "one"}, "Workflow", {}),
    "write": ({"file_path": "one", "content": "a"}, "Write", {"file_path": "one", "content": "a"}),
}
_CURSOR = {
    "AskQuestion": ({"questions": [{"id": "one", "prompt": "One?", "allow_multiple": True}]},
                    "AskUserQuestion", {"questions": [{"id": "one", "question": "One?",
                                                       "multiSelect": True}]}),
    "AwaitShell": ({"shell_id": "one", "block_until_ms": 2, "pattern": "one"}, "TaskOutput", {}),
    "CallMcpTool": ({"server": "two-b", "toolName": "ping", "arguments": {"ping": "one"}},
                    "mcp__two-b__ping", {"ping": "one"}),
    "Delete": ({"path": "one"}, "Delete", {"path": "one"}),
    "EditNotebook": ({"target_notebook": "one", "cell_idx": 2, "new_string": "a"},
                     "NotebookEdit", {"notebook_path": "one", "new_string": "a", "cell_idx": 2}),
    "FetchMcpResource": ({"server": "one", "uri": "two"}, "ReadMcpResourceTool", {}),
    "GenerateImage": ({}, "GenerateImage", {}),
    "Glob": ({"target_directory": "src", "glob_pattern": "*.py"}, "Glob",
             {"path": "src", "pattern": "*.py"}),
    "Grep": ({"pattern": "one", "output_mode": "files_with_matches"}, "Grep", {}),
    "ListMcpResources": ({"server": "one"}, "ListMcpResourcesTool", {}),
    "Read": ({"path": "one", "offset": 2}, "Read", {"file_path": "one", "offset": 2}),
    "Shell": ({"command": "echo one", "working_directory": "src"}, "Bash",
              {"command": "echo one", "cwd": "src"}),
    "StrReplace": ({"path": "one", "old_string": "a", "new_string": "b"}, "Edit",
                   {"file_path": "one", "old_string": "a", "new_string": "b"}),
    "SwitchMode": ({}, "SwitchMode", {}),
    "Task": ({"prompt": "one", "description": "one", "model": "fast"}, "Agent", {"model": "fast"}),
    "TodoWrite": ({"todos": [{"content": "one", "status": "pending"}], "merge": True}, "TodoWrite", {}),
    "Write": ({"path": "one", "contents": "a"}, "Write", {"file_path": "one", "content": "a"}),
    "workflow": _NORMAL["workflow"],
}
_CODEX = {name: _NORMAL[name] for name in (
    "ask_user_question", "enter_plan_mode", "exit_plan_mode", "get_command_or_subagent_output",
    "image_edit", "image_gen", "image_to_video", "kill_command_or_subagent", "reference_to_video",
    "run_terminal_command", "search_tool", "todo_write", "use_tool", "write",
)} | {
    "apply_patch": ({"patch": _PATCH}, "Write", {"file_path": "new.md", "content": "hello\n"}),
    "grep_files": ({"pattern": "one", "include": "*.py"}, "Grep", {"glob": "*.py"}),
    "list_dir": ({"dir_path": "src", "depth": 1}, "LS", {"path": "src"}),
    "read_file": ({"file_path": "one", "mode": "indentation"}, "Read", {"file_path": "one"}),
}
_HASHLINE = {name: example for name, example in _NORMAL.items() if name not in (
    "grep", "read_file", "search_replace",
)} | {
    "hashline_edit": ({"file_path": "one", "edits": [{"op": "insert", "content": "b"}]},
                      "Edit", {"file_path": "one", "new_string": "b"}),
    "hashline_grep": _NORMAL["grep"],
    "hashline_read": _NORMAL["read_file"],
}
_CASES = {"codex": _CODEX, "cursor": _CURSOR, "hashline": _HASHLINE, "normal": _NORMAL}


def test_examples_cover_every_set():
    assert {key: set(cases) for key, cases in _CASES.items()} == {
        key: set(calls) for key, calls in grok_calls.SETS.items()}


@pytest.mark.parametrize("set_name,name", [
    pytest.param(set_name, name, id=f"{set_name}-{name}")
    for set_name, cases in _CASES.items() for name in cases
])
def test_each_grok_tool_reaches_the_guard_in_claudes_terms(tmp_path, set_name, name):
    raw, claude, want = _CASES[set_name][name]
    payload = call("two-b__ping" if name == "CallMcpTool" else name, raw, tmp_path)
    means = hook_runner._matcher(claude)
    translated = list(hook_runner._tool_inputs(payload, [means], str(tmp_path)))
    assert translated
    got = translated[0]
    assert got.name == claude
    assert all(got.fields[key] == (str(tmp_path / value) if key in ("cwd", "file_path", "notebook_path")
                                   else value) for key, value in want.items())
    matcher = {"event": "PreToolUse", "matcher": claude, "command": "true"}
    status = reach("grok", matcher, platform="linux", runner=True)
    if not status.off and not status.partly and name != "apply_patch":
        assert grok_calls.SETS[set_name][name].fields.keys().isdisjoint(
            got.fields.keys() - grok_calls.SETS[set_name][name].fields.values())


@pytest.mark.parametrize(("matcher", "name", "windows", "want"), [
    ("Read, Bash", "monitor", False, "Bash"),
    ("Monitor", "monitor", False, "Monitor"),
    ("PowerShell|Bash", "Shell", True, "Bash"),
    ("PowerShell", "run_terminal_command", True, "PowerShell"),
    ("PowerShell", "run_terminal_command", False, None),
    ("sh", "Shell", False, None),
    ("sh.*", "Shell", False, "Bash"),
])
def test_matcher_selects_names(tmp_path, monkeypatch, matcher, name, windows, want):
    monkeypatch.setattr(hook_runner, "_WINDOWS", windows)
    payload = call(name, {"command": "echo one"}, tmp_path)
    calls = hook_runner._tool_inputs(payload, [hook_runner._matcher(matcher)], str(tmp_path))
    assert next((tool.name for tool in calls), None) == want


@pytest.mark.parametrize(("event", "extra", "want"), [
    ("SessionStart", {"source": "new"}, {"source": "startup"}),
    ("SessionStart", {"source": "load"}, {"source": "resume"}),
    ("SessionEnd", {"reason": "shutdown"}, {"reason": "other"}),
    ("PreCompact", {"source": "manual"}, {"trigger": "manual"}),
    ("PostCompact", {"source": "auto"}, {"trigger": "auto"}),
    ("SubagentStart", {"agent_type": "explore"}, {"agent_type": "Explore"}),
    ("SubagentStop", {"agent_type": "explore"}, {"agent_type": "Explore"}),
])
def test_event_aliases(event, extra, want):
    translated = hook_runner._event_input(event, extra)
    assert all(translated[key] == value for key, value in want.items())


def test_patch_projects_each_file_and_refuses_partial_changes(tmp_path):
    payload = call("apply_patch", {"patch": _PATCH}, tmp_path)
    tools = list(hook_runner._tool_inputs(payload, [hook_runner._matcher("Edit, Write")], str(tmp_path)))
    assert [(tool.name, tool.fields) for tool in tools] == [
        ("Write", {"file_path": str(tmp_path / "new.md"), "content": "hello\n"}),
        ("Edit", {"file_path": str(tmp_path / "old.md")}),
        ("Edit", {"file_path": str(tmp_path / "moved.md")}),
        ("Edit", {"file_path": str(tmp_path / "gone.md")}),
    ]
    assert tools[0].rewrite(tools[0].fields) == payload["tool_input"]
    with pytest.raises(hook_runner.Refuse, match="changed one file"):
        tools[0].rewrite({"file_path": "elsewhere"})


@pytest.mark.parametrize(("name", "raw", "matcher", "update", "want"), [
    ("Write", {"path": "before", "contents": "old"}, "Write",
     {"file_path": "after", "content": "new"}, {"path": "after", "contents": "new"}),
    ("run_terminal_command", {"command": "one", "description": "two", "block_until_ms": 3},
     "Bash", {"command": "four"}, {"command": "four", "description": "two", "block_until_ms": 3}),
    ("two-b__ping", {"tool_name": "two-b__ping", "tool_input": {"ping": "one", "old": True}},
     "mcp__two-b__.*", {"ping": "two"}, {"tool_name": "two-b__ping", "tool_input": {"ping": "two"}}),
    ("two-b__ping", {"server": "two-b", "toolName": "ping", "arguments": {"ping": "one"}},
     "mcp__two-b__ping", {"ping": "two"}, {"server": "two-b", "toolName": "ping", "arguments": {"ping": "two"}}),
    ("AskQuestion", {"questions": [{"id": "one", "prompt": "Before?", "allow_multiple": True}]},
     "AskUserQuestion", {"questions": [{"question": "After?", "multiSelect": False}]},
     {"questions": [{"id": "one", "prompt": "After?", "allow_multiple": False}]}),
    ("hashline_edit", {"file_path": "one", "edits": [{"op": "replace", "content": "old"}]}, "Edit",
     {"file_path": "two", "new_string": "new"}, {"file_path": "two", "edits": [{"op": "replace", "content": "new"}]}),
    ("spawn_subagent", {"subagent_type": "other"}, "Task", {"subagent_type": "Explore"},
     {"subagent_type": "explore"}),
    ("Task", {"subagent_type": "custom"}, "Agent", {"subagent_type": "custom"},
     {"subagent_type": "custom"}),
])
def test_changed_input_is_a_replacement_in_its_native_shape(tmp_path, name, raw, matcher, update, want):
    tool, = hook_runner._tool_inputs(call(name, raw, tmp_path), [hook_runner._matcher(matcher)],
                                     str(tmp_path))
    for decision in ({}, {"permissionDecision": "ask"}, {"permissionDecision": "allow"}):
        output = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": update, **decision}}
        reply = hook_runner._answer("PreToolUse", 0, json.dumps(output).encode(), b"", tool)
        assert reply["hookSpecificOutput"] == {"hookEventName": "PreToolUse", "updatedInput": want, **decision}


@pytest.mark.parametrize(("event", "answer"), [
    ("Notification", {}),
    ("PostCompact", {}),
    ("PostToolUse", {"decision": "block", "reason": "check"}),
    ("PostToolUse", {"hookSpecificOutput": {"updatedToolOutput": "one", "updatedMCPToolOutput": "two"}}),
    ("PostToolUseFailure", {"hookSpecificOutput": {"additionalContext": "context"}}),
    ("PreCompact", {"decision": "block", "reason": "check"}),
    ("PreToolUse", {"hookSpecificOutput": {"permissionDecision": "allow", "additionalContext": "context"}}),
    ("PreToolUse", {"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "check"}}),
    ("PreToolUse", {"decision": "block", "reason": "check"}),
    ("PreToolUse", {"continue": False, "stopReason": "check"}),
    ("SessionEnd", {}),
    ("SessionStart", {"hookSpecificOutput": {"additionalContext": "context"}}),
    ("Stop", {"decision": "block", "reason": "check"}),
    ("Stop", {"continue": False, "stopReason": "check"}),
    ("SubagentStart", {"hookSpecificOutput": {"additionalContext": "context"}}),
    ("SubagentStop", {"decision": "block", "reason": "check"}),
    ("UserPromptSubmit", {"continue": False, "stopReason": "check"}),
    ("UserPromptSubmit", {"decision": "block", "reason": "check"}),
])
def test_json_answers_where_claude_takes_them(event, answer):
    assert hook_runner._answer(event, 0, json.dumps(answer).encode(), b"", None) == answer


@pytest.mark.parametrize("event", sorted(grok_calls.EVENTS))
def test_exit_two_uses_all_stderr_and_the_events_answer(event):
    reason = "téšt\nsecond line"
    got = hook_runner._answer(event, 2, b"", reason.encode() + b"\n", None)
    if event == "PreToolUse":
        assert got["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert got["hookSpecificOutput"]["permissionDecisionReason"] == reason
    elif event in ("PostToolUse", "PreCompact", "Stop", "SubagentStop", "UserPromptSubmit"):
        assert got == {"decision": "block", "reason": reason}
    elif event == "PostToolUseFailure":
        assert got["hookSpecificOutput"]["additionalContext"] == reason
    else:
        assert got == {}


@pytest.fixture
def runner(tmp_path, monkeypatch):
    suffix = ".exe" if os.name == "nt" else ""
    installed = Path(sysconfig.get_path("scripts"), "moxi-loadout-hook" + suffix)
    program = Path(shutil.copy2(installed, tmp_path / ("hörk rünner" + suffix)))
    table = tmp_path / "hôök täble.json"
    call_dir = tmp_path / "wörk hére"
    call_dir.mkdir()
    monkeypatch.setenv("GROK_HOOK_NAME", "test")
    monkeypatch.setenv("GROK_HOOK_FAKE_FIELD", "test")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))

    def start(body, *, command=None, event="PreToolUse", matcher=None, missing=None, args=None,
              timeout_s=10, previous=(), harness="grok"):
        entry = dict(event=event, command=command, matcher=matcher, timeout=timeout_s)
        if previous:
            entry["previous"] = previous
        if missing == "json":
            table.write_text("{", encoding="utf-8")
        elif missing != "table":
            key = "muse" if harness == "muse" else "hooks"
            table.write_text(json.dumps({key: {"guard": entry} if not missing else {},
                                         "rules": {}}), encoding="utf-8")
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        return subprocess.run([program, *(args if args is not None else [harness, table, "guard"])],
                              input=body, capture_output=True, timeout=15)
    return start, call_dir


def _python(body: str) -> str:
    args = [sys.executable, "-P", "-c", body]
    shell = hook_runner._shell("", dict(os.environ))
    if shell[0] == "powershell.exe":
        return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in args)
    return shlex.join(args)


@pytest.mark.parametrize("case", ["args", "table", "json", "hook", "stdin"])
def test_runner_faults_are_a_single_stderr_line_and_exit_one(runner, case):
    start, cwd = runner
    body = b"??" if case == "stdin" else call("write", {}, cwd)
    proc = start(body, command="unused", missing=case if case in ("table", "json", "hook") else None,
                 args=["bad"] if case == "args" else None)
    assert proc.returncode == 1
    assert proc.stdout == b""
    assert len(proc.stderr.splitlines()) == 1
    assert proc.stderr.startswith(b"moxi-loadout-hook: ")


@pytest.mark.parametrize("platform, text, want", [
    ("win32", f"{GIT_BASH_TMP_WARNING}\r\nno\nmore\n", "no\nmore\n"),
    ("win32", f"{GIT_BASH_TMP_WARNING}\nno", "no"),
    ("win32", f"no\n{GIT_BASH_TMP_WARNING}\nmore", None),
    ("win32", f"{GIT_BASH_TMP_WARNING}\nno\n{GIT_BASH_TMP_WARNING}", None),
    ("win32", f"{GIT_BASH_TMP_WARNING}\n{GIT_BASH_TMP_WARNING}\nno", None),
    ("win32", f"{GIT_BASH_TMP_WARNING}\n", None),
    ("win32", f"{GIT_BASH_TMP_WARNING} \nno", None),
    ("linux", f"{GIT_BASH_TMP_WARNING}\nno", None),
])
def test_guard_text_only_drops_a_single_windows_startup_warning(platform, text, want):
    assert guard_text(text, platform=platform) == (text if want is None else want)


@pytest.mark.parametrize("platform, text, after, want", [
    ("win32", GIT_BASH_TMP_WARNING, "", "nothing"),
    ("win32", f"{GIT_BASH_TMP_WARNING}\n", "", None),
    ("win32", f"{GIT_BASH_TMP_WARNING} ", "", None),
    ("win32", f"{GIT_BASH_TMP_WARNING}\nno", "", "no"),
    ("win32", f"said\n\n{GIT_BASH_TMP_WARNING}", "said\n\n", "said\n\nnothing"),
    ("win32", f"said\n\n{GIT_BASH_TMP_WARNING}\r\nno", "said\n\n", "said\n\nno"),
    ("win32", f"said\n\nno\n{GIT_BASH_TMP_WARNING}", "said\n\n", None),
    ("win32", f"said\n\n{GIT_BASH_TMP_WARNING}\nno\n{GIT_BASH_TMP_WARNING}", "said\n\n", None),
    ("win32", f"{GIT_BASH_TMP_WARNING}\nno", "said\n\n", None),
    ("win32", f"said\n{GIT_BASH_TMP_WARNING}", "said\n\n", None),
    ("linux", GIT_BASH_TMP_WARNING, "", None),
    ("linux", f"said\n\n{GIT_BASH_TMP_WARNING}\nno", "said\n\n", None),
])
def test_guard_text_after_a_text_or_alone_drops_only_that_warning(platform, text, after, want):
    got = guard_text(text, platform=platform, after=after, alone="nothing")
    assert got == (text if want is None else want)


@pytest.mark.parametrize("harness", ["muse", "grok"])
@pytest.mark.parametrize("case", ["traceback", "missing-program", "bash-warning"])
def test_a_crashed_guard_reports_one_line(runner, harness, case):
    start, cwd = runner
    body = (muse_call("write_file", {"path": "one"}, cwd) if harness == "muse"
            else call("write", {"file_path": "one"}, cwd))
    if case == "traceback":
        command = _portable_python("import sys; sys.stderr.reconfigure(encoding='utf-8'); "
                                   "print('{\"decision\":\"block\"}'); "
                                   "raise RuntimeError('é' * 220)")
        code, detail = 1, ("RuntimeError: " + "é" * 220)[:200]
    elif case == "missing-program":
        missing = "moxi-loadout-test-no-such-program"
        command = missing
        if hook_runner._shell("", dict(os.environ))[0] == "powershell.exe":
            command = (f"try {{ & {missing} }} catch {{ "
                       "[Console]::Error.WriteLine($_.Exception.Message); exit 127 }")
        code, detail = 127, None
    else:
        command = _portable_python(f"import sys; print({GIT_BASH_TMP_WARNING!r}, "
                                   "file=sys.stderr); sys.exit(1)")
        code, detail = 1, ""

    proc = start(body, command=command, harness=harness)
    assert (proc.returncode, proc.stdout) == (1, b"")
    [line] = proc.stderr.decode("utf-8").splitlines()
    prefix = f"moxi-loadout-hook: PreToolUse hook exited with code {code}"
    if detail is None:
        assert line.startswith(prefix + ": ")
        assert missing in line.removeprefix(prefix + ": ")
    else:
        assert line == (f"{prefix}: {detail}" if detail else prefix)


@pytest.mark.parametrize("harness", ["muse", "grok"])
@pytest.mark.parametrize("crashes_first", [False, True])
def test_a_crash_in_one_part_preserves_the_other_parts_limit(runner, harness, crashes_first):
    start, cwd = runner
    if harness == "muse":
        body = muse_call("edit_file", {"path": "one", "edits": [
            {"find": "a", "replace": "x"}, {"find": "b", "replace": "y"}]}, cwd)
        first = "part['old_string'] == 'a'"
    else:
        patch = "*** Begin Patch\n*** Add File: one\n+x\n*** Add File: two\n+y\n*** End Patch"
        body = call("apply_patch", {"patch": patch}, cwd)
        first = "Path(part['file_path']).name == 'one'"
    command = _portable_python(f"""
import json, sys
from pathlib import Path
part = json.load(sys.stdin)['tool_input']
first = {first}
if first == {crashes_first!r}:
    raise RuntimeError('crash')
specific = {{'hookEventName': 'PreToolUse',
             'permissionDecision': 'ask' if first else 'deny',
             'permissionDecisionReason': 'first asks' if first else 'second refused'}}
print(json.dumps({{'hookSpecificOutput': specific}}))
""")
    proc = start(body, command=command, harness=harness)
    assert (proc.returncode, proc.stderr) == (0, b"")
    assert json.loads(proc.stdout) == {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": ("second refused" if crashes_first else
                                     "The hook gave an answer that limits the call and then "
                                     "failed on another part of it"),
    }}


def test_real_runner_accepts_utf8_and_large_stdin_in_the_call_dir(runner):
    start, cwd = runner
    work_dir = cwd / "süb földer"
    work_dir.mkdir()
    body = call("Shell", {"command": "é" * 1_500_000, "working_directory": work_dir.name}, cwd)
    body["workspaceRoot"] = str(cwd.parent)
    command = _python("""
import json, os, sys
from pathlib import Path
body = json.loads(sys.stdin.buffer.read().decode('utf-8'))
assert body['tool_name'] == 'Bash'
assert Path(body['cwd']) == Path(body['tool_input']['cwd']) == Path.cwd()
assert body['tool_input']['command'] == 'é' * 1_500_000
assert Path(os.environ['CLAUDE_PROJECT_DIR']) == Path.cwd().parent.parent
assert not any(key.startswith('GROK_HOOK_') for key in os.environ)
sys.stderr.buffer.write('téšt\\nsecond line\\n'.encode('utf-8'))
sys.exit(2)
""")
    proc = start(body, command=command, matcher="Bash")
    assert proc.returncode == 0, proc.stderr
    reason = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    assert guard_text(reason) == "téšt\nsecond line"


def test_claude_stdin_and_denial_pass_through_with_inherited_grok_variables(runner):
    start, cwd = runner
    body = {"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": str(cwd),
            "tool_input": {"file_path": "already Claude", "content": "é"}}
    body_bytes = json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8")
    command = _python("""
import os, sys
assert not any(key.startswith('GROK_HOOK_') for key in os.environ)
sys.stdout.buffer.write(sys.stdin.buffer.read())
sys.stderr.buffer.write(b'guard refusal\\n')
sys.exit(2)
""")
    proc = start(body_bytes, command=command, matcher="Read")
    assert (proc.returncode, proc.stdout, guard_text(proc.stderr.decode("utf-8"))) == (
        2, body_bytes, "guard refusal\n")


@pytest.mark.parametrize(("name", "fields", "event", "matcher", "extra"), [
    ("run_terminal_command", {"command": "false"}, "PostToolUse", "Bash",
     {"tool_response": {"exit_code": 3}}),
    ("", {}, "Stop", "ignored", {"reason": "shutdown"}),
    ("", {}, "Stop", "ignored", {"reason": "channel_closed"}),
    ("", {}, "SessionStart", "resume", {"source": "new"}),
    ("Write", {"path": "one", "contents": "a"}, "PreToolUse", "Read", {}),
])
def test_a_call_outside_the_contract_does_not_run_the_hook(runner, name, fields, event, matcher, extra):
    start, cwd = runner
    proc = start(call(name, fields, cwd, event=event, **extra),
                 command=_python("raise SystemExit(2)"), matcher=matcher, event=event)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, b"", b"")


@pytest.mark.parametrize("reason", ["end_turn", "another_reason"])
def test_stop_runs_for_other_reasons(runner, reason):
    start, cwd = runner
    proc = start(call("", {}, cwd, event="Stop", reason=reason), event="Stop",
                 command=_python("import sys; sys.stderr.write('refused'); sys.exit(2)"))
    assert proc.returncode == 0, proc.stderr
    answer = json.loads(proc.stdout)
    answer["reason"] = guard_text(answer["reason"])
    assert answer == {"decision": "block", "reason": "refused"}


@pytest.mark.parametrize("tool", ["Agent", "Task"])
def test_explore_reaches_a_claude_guard_by_name(runner, tool):
    start, cwd = runner
    guard = _python("""
import json, sys
call = json.load(sys.stdin)
if call["tool_name"] in ("Agent", "Task") and call["tool_input"]["subagent_type"] == "Explore":
    sys.exit(2)
""")
    proc = start(call("spawn_subagent", {"subagent_type": "explore"}, cwd),
                 matcher=tool, command=guard)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_previous_matcher_keeps_its_tool_name_during_a_hook_update(runner):
    start, cwd = runner
    guard = _python("import json,sys; sys.exit(2 if json.load(sys.stdin)['tool_name'] == 'Monitor' else 0)")
    proc = start(call("monitor", {"command": "echo checked"}, cwd), command=guard,
                 matcher="Bash", previous=[["PreToolUse", "Monitor"]])
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize(("event", "denied"), [("PreToolUse", True), ("PostToolUse", False)])
def test_truncated_inputs_are_refused_before_use(runner, event, denied):
    start, cwd = runner
    guard = _python("print('{\"decision\":\"block\",\"reason\":\"ran the guard\"}')")
    proc = start(call("write", {"content": "cut"}, cwd, event=event, toolInputTruncated=True),
                 command=guard, event=event, matcher="Write")
    assert proc.returncode == 0, proc.stderr
    answer = json.loads(proc.stdout)
    if denied:
        assert answer["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert "128 KiB" in answer["hookSpecificOutput"]["permissionDecisionReason"]
    else:
        assert answer["reason"] == "ran the guard"


@pytest.mark.parametrize(("source", "want"), [
    ("print(r'{\"hookSpecificOutput\":{\"permissionDecision\":\"deny\","
     "\"permissionDecisionReason\":\"cut \\ud83d\"}}')",
     {"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "cut �"}}),
    ("print(r'{\"decision\":\"block\",\"reason\":\"cut \\ud83d\"}')",
     {"decision": "block", "reason": "cut �"}),
    ("print(r'{\"hookSpecificOutput\":{\"additionalContext\":\"cut \\ud83d\","
     "\"updatedInput\":{\"content\":\"intact\"}}}')",
     {"hookSpecificOutput": {"additionalContext": "cut �", "updatedInput": {"content": "intact"}}}),
    ("import sys; sys.stderr.buffer.write(b'cut \\xed\\xa0\\xbd'); sys.exit(2)",
     {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                             "permissionDecisionReason": "cut �"}}),
    ("print(r'{\"hookSpecificOutput\":{\"updatedInput\":{\"content\":\"cut \\ud83d\"}}}')",
     {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
           "permissionDecisionReason": "The hook returned an updatedInput with an incomplete Unicode character"}}),
])
def test_incomplete_unicode_keeps_the_guard_answer(runner, source, want):
    start, cwd = runner
    proc = start(call("write", {}, cwd), command=_python(source))
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    specific = got.get("hookSpecificOutput", {})
    if "permissionDecisionReason" in specific:
        specific["permissionDecisionReason"] = guard_text(specific["permissionDecisionReason"])
    assert got == want


@pytest.mark.parametrize("answer", ["exit-two", "json", "claude"])
def test_ended_guards_answer_while_children_hold_pipes(runner, answer):
    start, cwd = runner
    body = call("write", {}, cwd)
    if answer == "claude":
        body.pop("hookEventName")
        body.pop("sessionId")
    reply = ('print(\'{"hookSpecificOutput":{"permissionDecision":"deny"}}\')'
             if answer == "json" else "sys.stderr.write('refused'); sys.exit(2)")
    command = _python(f"""
import subprocess, sys
subprocess.Popen([sys.executable, '-P', '-c', 'import time; time.sleep(10)'])
{reply}
""")
    proc = start(body, command=command, timeout_s=3)
    if answer == "claude":
        assert (proc.returncode, guard_text(proc.stderr.decode("utf-8"))) == (2, "refused")
    else:
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows closes the job instead")
def test_process_group_permission_error_keeps_the_refusal(tmp_path, monkeypatch):
    def denied(*args):
        raise PermissionError("process group no longer available")

    monkeypatch.setattr(os, "killpg", denied)
    result = hook_runner._run_command(["sh", "-c", "printf refused >&2; exit 2"], b"",
                                      str(tmp_path), dict(os.environ), 3)
    assert result == (2, b"", b"refused")


def test_patch_preserves_an_ask_when_a_later_guard_times_out(runner):
    start, cwd = runner
    guard = _python("""
import json, sys, time
from pathlib import Path
if Path(json.load(sys.stdin)['tool_input']['file_path']).name != 'new.md':
    time.sleep(10)
print('{"hookSpecificOutput":{"permissionDecision":"ask","permissionDecisionReason":"first file"}}')
""")
    proc = start(call("apply_patch", {"patch": _PATCH}, cwd), command=guard, timeout_s=3)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["hookSpecificOutput"] == {
        "permissionDecision": "ask", "permissionDecisionReason": "first file"}


@pytest.mark.parametrize(("source", "want"), [
    ("print('a line of ordinary stdout')", ""),
    ("print('{broken JSON')", ""),
    ("print('{\"hookSpecificOutput\":{\"permissionDecision\":\"defer\"}}')",
     "The hook deferred its decision and Grok would let the call proceed"),
])
def test_defer_is_refused_and_other_unusable_answers_let_the_call_proceed(runner, source, want):
    start, cwd = runner
    proc = start(call("write", {"file_path": "one", "content": "a"}, cwd), command=_python(source))
    assert proc.returncode == 0, proc.stderr
    if want:
        assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"] == want
    else:
        assert proc.stdout == b""


def test_unreadable_patch_is_refused_for_either_file_guard(runner):
    start, cwd = runner
    for matcher in ("Edit", "Write"):
        proc = start(call("apply_patch", {"patch": _PATCH.replace("*** Delete File:", "*** Wrong:")}, cwd),
                     command=_python("print('unreachable')"), matcher=matcher)
        assert proc.returncode == 0, proc.stderr
        assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_patch_runs_each_guard_once_and_a_later_refusal_beats_an_ask(runner):
    start, cwd = runner
    guard = _python("""
import json, sys
from pathlib import Path
name = Path(json.load(sys.stdin)['tool_input']['file_path']).name
with open('seen', 'a') as file:
    print(name, file=file)
if name == 'new.md':
    print('{"hookSpecificOutput":{"permissionDecision":"ask"}}')
if name == 'gone.md':
    sys.stderr.write('refused')
    sys.exit(2)
""")
    proc = start(call("apply_patch", {"patch": _PATCH}, cwd), command=guard, matcher="Edit, Write")
    assert proc.returncode == 0, proc.stderr
    reason = json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    assert guard_text(reason) == "refused"
    assert (cwd / "seen").read_text().splitlines() == ["new.md", "old.md", "moved.md", "gone.md"]


def test_runner_imports_no_moxi_services_or_configuration():
    probe = """
import sys
before = set(sys.modules)
from moxi_loadout.hook_runner import main
print(' '.join(sorted(set(sys.modules) - before)))
"""
    proc = subprocess.run([sys.executable, "-P", "-c", probe], text=True, capture_output=True, check=True)
    loaded = proc.stdout.split()
    assert [name for name in loaded if name.startswith("moxi")] == [
        "moxi_loadout", "moxi_loadout.hook_calls", "moxi_loadout.hook_runner"]
    assert {"asyncio", "tomllib", "typing", "yaml"}.isdisjoint(loaded)


def test_a_grok_call_loads_only_groks_table(tmp_path):
    table = tmp_path / "t.json"
    table.write_text(json.dumps({"hooks": {"g": {"event": "PreToolUse", "command": "exit 0",
                                                 "matcher": "", "timeout": 5}}}))
    body = json.dumps(call("write", {"file_path": "x", "content": ""}, tmp_path))
    probe = f"""
import io, sys
before = set(sys.modules)
sys.argv = ['moxi-loadout-hook', 'grok', {str(table)!r}, 'g']
sys.stdin = io.TextIOWrapper(io.BytesIO({body.encode()!r}))
from moxi_loadout.hook_runner import main
code = main()
sys.stderr.write(' '.join(sorted(set(sys.modules) - before)))
sys.exit(code)
"""
    proc = subprocess.run([sys.executable, "-P", "-c", probe], text=True, capture_output=True)
    assert proc.returncode == 0, proc.stderr
    expected = ["moxi_loadout", "moxi_loadout.grok_calls", "moxi_loadout.hook_calls",
                "moxi_loadout.hook_runner"]
    if os.name == "nt":
        expected.append("moxi_loadout.hook_windows")
    assert [name for name in proc.stderr.split() if name.startswith("moxi")] == expected


def test_timeout_ends_the_hook_and_its_child(runner):
    start, cwd = runner
    # The child holds a file lock until it dies. The lock also proves that it started.
    child = """
import os, time
with open('lock', 'wb') as file:
    file.write(b'x')
    file.flush()
    file.seek(0)
    if os.name == 'nt':
        import msvcrt
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(file.fileno(), fcntl.LOCK_EX)
    time.sleep(60)
"""
    guard = _python(f"""
import subprocess, sys
proc = subprocess.Popen([sys.executable, '-P', '-c', {child!r}])
proc.wait()
""")
    proc = start(call("write", {}, cwd), command=guard, timeout_s=3)
    assert proc.returncode == 1
    assert proc.stdout == b""
    assert b"timed out" in proc.stderr
    with (cwd / "lock").open("r+b") as fh:
        assert fh.read() == b"x"
        fh.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
