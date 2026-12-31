"""The hook runner speaks Claude's contract to the command and Antigravity's to agy."""

import base64
import json
import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

import loadout_kit as kit
import pytest

from moxi_loadout import antigravity_calls, hook_runner
from moxi_loadout.hook_reach import reach

CONV = "0b6f3e52-9a1c-4f7e-8d2a-3c4b5a6d7e8f"

#: agy's tool args as the runs of 1.6.7 showed them, Claude's name, and what the guard gets.
TOOLS = {
    "run_command": ({"CommandLine": "printf one", "WaitMsBeforeAsync": 10000,
                     "toolSummary": "s"}, "Bash",
                    {"command": "printf one", "WaitMsBeforeAsync": 10000, "toolSummary": "s"}),
    "read_file": ({"Path": "CWD/one.md", "StartLine": 1, "EndLine": 2}, "Read",
                  {"file_path": "CWD/one.md", "StartLine": 1, "EndLine": 2}),
    "write_file": ({"Path": "CWD/one.md", "Content": "a ünï ✓", "Append": False,
                    "Overwrite": False}, "Write",
                   {"file_path": "CWD/one.md", "content": "a ünï ✓", "Append": False,
                    "Overwrite": False}),
    "edit_file": ({"Path": "CWD/one.md", "Target": "a", "Replacement": "b"}, "Edit",
                  {"file_path": "CWD/one.md", "old_string": "a", "new_string": "b"}),
    "search_web": ({"query": "one", "domain": "example.com"}, "WebSearch",
                   {"query": "one", "domain": "example.com"}),
    "invoke_subagent": ({"Prompt": "p", "Role": "r", "TypeName": "t"}, "Agent",
                        {"prompt": "p", "Role": "r", "TypeName": "t"}),
    "call_mcp_tool": ({"ServerName": "srv", "ToolName": "ping", "Arguments": {"x": 1}},
                      "mcp__srv__ping", {"x": 1}),
    "manage_task": ({"Action": "send_input", "Input": "y\n", "TaskId": "t"}, "manage_task",
                    {"Action": "send_input", "Input": "y\n", "TaskId": "t"}),
    "ask_question": ({"questions": [{"question": "q", "options": ["A"]}]}, "AskUserQuestion",
                     {"questions": [{"question": "q", "options": ["A"]}]}),
}


def agy_call(name, args, cwd, *, event="PreToolUse", **extra):
    """An input in agy's shape, with every common field a run showed."""
    body = dict(artifactDirectoryPath="/brain", conversationId=CONV, cwd=str(cwd),
                hookEventName=event, lastUserInput="go", modelName="m",
                rootConversationId=CONV, stepIdx=2, transcriptPath="/t.jsonl",
                workspacePaths=[str(cwd)], **extra)
    if name is not None:
        body["toolCall"] = {"args": args, "id": "c45", "name": name}
    return body


def _python(body: str) -> str:
    encoded = base64.b64encode(body.encode("utf-8")).decode("ascii")
    args = [sys.executable, "-P", "-c", f"import base64; exec(base64.b64decode('{encoded}'))"]
    shell = hook_runner._shell("", dict(os.environ))
    if shell[0] == "powershell.exe":
        return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in args)
    return shlex.join(args)


def guard(seen: Path, answer: str = "", code: int = 0, stderr: str = "", *,
          answers=None) -> str:
    """A guard that keeps what it got, with its folder, and answers as told; `answers` gives
    one answer for each start, in turn."""
    return _python(f"""
import json, os, sys
data = json.load(sys.stdin)
data['_dir'] = os.getcwd()
with open({str(seen)!r}, 'a+', encoding='utf-8') as fh:
    fh.seek(0)
    n = len(fh.read().splitlines())
    fh.write(json.dumps(data, ensure_ascii=False) + '\\n')
answers = {answers!r}
answer, code = (answers[n] if answers else ({answer!r}, {code}))
sys.stdout.buffer.write(answer.encode())
sys.stderr.buffer.write({stderr.encode()!r})
sys.exit(code)
""")


#: A guard's stderr that starts with the line Git Bash writes at times on Windows: a case
#: with it reads the answer as on Windows, so it runs away from Windows too.
WARNED = f"{kit.GIT_BASH_TMP_WARNING}\n"


def _platform(stderr: str) -> str | None:
    """The system a case reads its guard's stderr as."""
    if not stderr.startswith(WARNED):
        return None
    if sys.platform == "win32":
        pytest.skip("Git Bash may write its own warning there as well")
    return "win32"


def _said(text: str, stderr: str, platform: str | None, *, after: str = "",
          empty: str | None = None) -> str:
    """`text` with one Git Bash warning before the guard's stderr dropped on Windows; there a
    stderr of the warning alone is empty, and reads as `empty`."""
    nothing = not stderr.removeprefix(WARNED)
    return kit.guard_text(text, platform=platform, after=after,
                          alone=empty if nothing else None)


@pytest.fixture
def runner(tmp_path):
    suffix = ".exe" if os.name == "nt" else ""
    installed = Path(sysconfig.get_path("scripts"), "moxi-loadout-hook" + suffix)
    program = Path(shutil.copy2(installed, tmp_path / ("hörk rünner" + suffix)))
    table = tmp_path / "hôök täble.json"
    cwd = tmp_path / "wörk hére"
    cwd.mkdir()
    seen = tmp_path / "seen.jsonl"

    def start(body, *, command=None, event="PreToolUse", matcher="", timeout_s=10,
              answer="", code=0, stderr="", answers=None, run_dir=None):
        entry = dict(event=event, matcher=matcher, timeout=timeout_s,
                     command=command or guard(seen, answer, code, stderr, answers=answers))
        table.write_text(json.dumps({"hooks": {}, "antigravity": {"guard": entry}}),
                         encoding="utf-8")
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        proc = subprocess.run([program, "antigravity", str(table), "guard"], input=body,
                              capture_output=True, timeout=60, cwd=run_dir)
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
def test_each_antigravity_tool_reaches_the_guard_in_claudes_terms(runner, own):
    start, cwd = runner
    raw, name, fields = TOOLS[own]
    proc, out, [got] = start(agy_call(own, _fill(raw, cwd), cwd))
    assert (proc.returncode, out) == (0, {}), proc.stderr
    assert got.pop("_dir") == str(cwd)
    assert got == {"hook_event_name": "PreToolUse", "cwd": str(cwd), "session_id": CONV,
                   "transcript_path": "/t.jsonl", "tool_use_id": "c45", "tool_name": name,
                   "tool_input": _fill(fields, cwd)}


def test_a_matcher_on_claudes_names_finds_agys_calls(runner):
    start, cwd = runner
    deny = json.dumps({"decision": "block", "reason": "no"})
    for own, matcher, meant in (("run_command", "Bash", True), ("read_file", "Bash", False),
                                ("read_file", "Read|Write", True),
                                ("call_mcp_tool", "mcp__srv__ping", True),
                                ("call_mcp_tool", "mcp__other__ping", False),
                                ("manage_task", "Bash", False)):
        raw = _fill(TOOLS[own][0], cwd)
        _, out, got = start(agy_call(own, raw, cwd), matcher=matcher, answer=deny)
        assert bool(got) is meant, (own, matcher)
        assert out == ({"decision": "deny", "reason": "no"} if meant else {})


def test_an_mcp_call_with_a_field_missing_goes_under_agys_own_name(runner):
    start, cwd = runner
    _, _, [got] = start(agy_call("call_mcp_tool", {"ToolName": "ping"}, cwd))
    assert (got["tool_name"], got["tool_input"]) == ("call_mcp_tool", {"ToolName": "ping"})


def test_an_edit_with_several_parts_is_asked_once_per_part(runner):
    start, cwd = runner
    args = {"Path": str(cwd / "a.md"), "Edits": [{"Target": "a", "Replacement": "b"},
                                                {"Target": "c", "Replacement": "d"}]}
    _, out, got = start(agy_call("edit_file", args, cwd))
    assert out == {}
    assert [call["tool_input"] for call in got] == [
        {"file_path": str(cwd / "a.md"), "old_string": "a", "new_string": "b"},
        {"file_path": str(cwd / "a.md"), "old_string": "c", "new_string": "d"}]
    deny = json.dumps({"decision": "block", "reason": "second"})
    _, out, got = start(agy_call("edit_file", args, cwd), answers=[("{}", 0), (deny, 0)])
    assert (len(got), out) == (2, {"decision": "deny", "reason": "second"})


#: Each answer before a call that limits, and the reason agy gets.
PRE_LIMITS = {
    "exit 2": (("", 2, "no from stderr"), "no from stderr"),
    "deny": (({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                      "permissionDecisionReason": "denied"}}, 0, ""), "denied"),
    "block": (({"decision": "block", "reason": "blocked"}, 0, ""), "blocked"),
    "ask": (({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                     "permissionDecisionReason": "check it."}}, 0, ""),
            "check it. Antigravity can't be shown to ask, so loadout refuses the call."),
    "defer": (({"hookSpecificOutput": {"permissionDecision": "defer"}}, 0, ""),
              "The hook deferred its decision, and Antigravity would let the call proceed"),
    "continue false": (({"continue": False, "stopReason": "stopped"}, 0, ""), "stopped"),
    "empty exit 2": (("", 2, ""), "A hook refused the call"),
    "exit 2 after a warning": (("", 2, WARNED + "no from stderr"), "no from stderr"),
    "empty exit 2 after a warning": (("", 2, WARNED), "A hook refused the call"),
}
#: Claude's fields a PreToolUse answer may carry, and one made up.
PRE_FIELDS = {"systemMessage": "s", "suppressOutput": True, "additionalContext": "c",
              "updatedInput": {"command": "other"}, "madeUp": 1}


@pytest.mark.parametrize("beside", [None, *PRE_FIELDS])
@pytest.mark.parametrize("case", sorted(PRE_LIMITS))
def test_every_limit_before_a_call_goes_out_as_agys_one_deny(runner, case, beside):
    start, cwd = runner
    (answer, code, stderr), reason = PRE_LIMITS[case]
    if beside and isinstance(answer, dict):
        answer = json.loads(json.dumps(answer))
        if beside in ("additionalContext", "updatedInput"):
            answer.setdefault("hookSpecificOutput", {})[beside] = PRE_FIELDS[beside]
        else:
            answer[beside] = PRE_FIELDS[beside]
    elif beside:
        pytest.skip("an exit 2 carries no fields")
    text = json.dumps(answer) if isinstance(answer, dict) else answer
    platform = _platform(stderr)
    proc, out, _ = start(agy_call("run_command", {"CommandLine": "rm -rf x"}, cwd), answer=text,
                         code=code, stderr=stderr)
    if code == 2 and isinstance(out.get("reason"), str):
        out["reason"] = _said(out["reason"], stderr, platform, empty=reason)
    assert (proc.returncode, out) == (0, {"decision": "deny", "reason": reason}), proc.stderr


@pytest.mark.parametrize("answer", [
    {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}},
    {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "lost"}},
    {"decision": "approve"}, {}, {"madeUp": True}])
def test_an_allow_or_added_text_before_a_call_gives_no_answer(runner, answer):
    start, cwd = runner
    proc, out, _ = start(agy_call("read_file", {"Path": str(cwd)}, cwd), answer=json.dumps(answer))
    assert (proc.returncode, out, proc.stdout) == (0, {}, b"")


def test_a_changed_command_goes_out_as_agys_overwrite(runner):
    start, cwd = runner
    changed = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                      "updatedInput": {"command": "printf two",
                                                       "WaitMsBeforeAsync": 10000}}}
    _, out, _ = start(agy_call("run_command", {"CommandLine": "printf one",
                                               "WaitMsBeforeAsync": 10000}, cwd),
                      answer=json.dumps(changed))
    assert out == {"decision": "allow", "overwrite": {"CommandLine": "printf two"}}


@pytest.mark.parametrize("own,changed", [
    ("write_file", {"file_path": "/elsewhere", "content": "x"}),
    ("run_command", {"command": "printf one", "description": "d"}),
    ("run_command", {"command": "printf one", "WaitMsBeforeAsync": 1}),
    ("edit_file", {"new_string": "z"}),
    ("call_mcp_tool", {"x": 2}),
])
def test_any_other_changed_input_is_refused(runner, own, changed):
    start, cwd = runner
    raw = _fill(TOOLS[own][0], cwd)
    answer = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": changed}}
    _, out, _ = start(agy_call(own, raw, cwd), answer=json.dumps(answer))
    assert out["decision"] == "deny" and "refuses the call" in out["reason"], out


def test_an_ask_with_a_changed_command_is_refused(runner):
    start, cwd = runner
    answer = {"hookSpecificOutput": {"permissionDecision": "ask",
                                     "updatedInput": {"command": "printf two"}}}
    _, out, _ = start(agy_call("run_command", {"CommandLine": "printf one"}, cwd),
                      answer=json.dumps(answer))
    assert out["decision"] == "deny"


def test_a_changed_command_with_half_an_emoji_is_refused(runner):
    start, cwd = runner
    answer = ('{"hookSpecificOutput": {"updatedInput": {"command": "printf \\ud83d"}}}')
    _, out, _ = start(agy_call("run_command", {"CommandLine": "printf one"}, cwd), answer=answer)
    assert out["decision"] == "deny" and "Unicode" in out["reason"]


def _post(cwd, result="the result", error=""):
    return agy_call("read_file", {"Path": str(cwd / "a.md")}, cwd, event="PostToolUse",
                    result=result, error=error)


#: Each answer after a call, and the result agy's model then gets; None for no answer.
POST = {
    "replaced": (({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                          "updatedToolOutput": "other"}}, 0, ""), "other"),
    "replaced mcp": (({"hookSpecificOutput": {"updatedMCPToolOutput": {"a": 1}}}, 0, ""),
                     '{"a": 1}'),
    "block": (({"decision": "block", "reason": "look again"}, 0, ""),
              "the result\n\nlook again"),
    "exit 2": (("", 2, "from stderr"), "the result\n\nfrom stderr"),
    "exit 2 after a warning": (("", 2, WARNED + "from stderr"), "the result\n\nfrom stderr"),
    "context": (({"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                         "additionalContext": "note"}}, 0, ""),
                "the result\n\nnote"),
    "deny": (({"decision": "deny", "reason": "x"}, 0, ""), None),
    "empty": (({}, 0, ""), None),
    "made up": (({"madeUp": "x", "suppressOutput": True}, 0, ""), None),
}


@pytest.mark.parametrize("case", sorted(POST))
def test_after_a_call_agy_gets_a_replaced_result_alone(runner, case):
    start, cwd = runner
    (answer, code, stderr), result = POST[case]
    text = json.dumps(answer) if isinstance(answer, dict) else answer
    platform = _platform(stderr)
    proc, out, [got] = start(_post(cwd), event="PostToolUse", answer=text, code=code,
                             stderr=stderr)
    assert got["tool_response"] == "the result"
    assert proc.returncode == 0, proc.stderr
    if code == 2 and isinstance(out.get("overwriteResult"), str):
        out["overwriteResult"] = _said(out["overwriteResult"], stderr, platform,
                                       after="the result\n\n")
    assert out == ({} if result is None else {"overwriteResult": result})


@pytest.mark.parametrize("result,error", [(None, ""), ("", "it failed")])
def test_text_after_a_failed_call_or_none_is_dropped_with_one_line(runner, result, error):
    start, cwd = runner
    body = _post(cwd, error=error)
    if result is None:
        del body["result"]
    else:
        body["result"] = result
    proc, out, _ = start(body, event="PostToolUse",
                         answer=json.dumps({"decision": "block", "reason": "r"}))
    assert (proc.returncode, out) == (0, {})
    assert proc.stderr.decode().count("\n") == 1 and "dropped" in proc.stderr.decode()


#: A stop after a call, and the text that follows the result.
STOP_SAID = ("A hook asked to stop, and nothing after a call stops Antigravity, so the session "
             "goes on")
STOPS = {
    "reason": ({"continue": False, "stopReason": "stop here"}, "stop here"),
    "no reason": ({"continue": False}, STOP_SAID),
    "reason not text": ({"continue": False, "stopReason": 3}, STOP_SAID),
    "and a block": ({"continue": False, "stopReason": "stop here", "decision": "block",
                     "reason": "look"}, "look\nstop here"),
}


@pytest.mark.parametrize("case", sorted(STOPS))
def test_a_stop_after_a_call_follows_the_result_as_text(runner, case):
    start, cwd = runner
    answer, text = STOPS[case]
    proc, out, _ = start(_post(cwd), event="PostToolUse", answer=json.dumps(answer))
    assert proc.returncode == 0, proc.stderr
    assert out == {"overwriteResult": f"the result\n\n{text}"}
    assert not proc.stderr


def test_a_stop_after_a_failed_call_is_dropped_with_one_line(runner):
    start, cwd = runner
    proc, out, _ = start(_post(cwd, result="", error="it failed"), event="PostToolUse",
                         answer=json.dumps({"continue": False, "stopReason": "stop here"}))
    assert (proc.returncode, out) == (0, {})
    assert proc.stderr.decode().count("\n") == 1 and "dropped" in proc.stderr.decode()


@pytest.mark.parametrize("answer,code,steps", [
    (json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                        "additionalContext": "ctx"}}), 0, "ctx"),
    ("plain text\n", 0, "plain text"),
    (json.dumps({"decision": "block", "reason": "r"}), 0, None),
    (json.dumps({"continue": False}), 0, None),
    ("", 2, None),
])
def test_session_start_gives_added_text_as_one_system_step(runner, answer, code, steps):
    start, cwd = runner
    proc, out, [got] = start(agy_call(None, None, cwd, event="SessionStart"),
                             event="SessionStart", answer=answer, code=code)
    assert "source" not in got and proc.returncode == 0
    assert out == ({} if steps is None else
                   {"injectSteps": [{"systemMessage": {"systemMessage": steps}}]})


@pytest.mark.parametrize("answer,code,stderr,reason", [
    (json.dumps({"decision": "block", "reason": "go on"}), 0, "", "go on"),
    ("", 2, "from stderr", "from stderr"),
    ("", 2, "", "A hook asked for one more turn"),
    pytest.param("", 2, WARNED + "from stderr", "from stderr", id="exit 2 after a warning"),
    pytest.param("", 2, WARNED, "A hook asked for one more turn",
                 id="empty exit 2 after a warning"),
    (json.dumps({"decision": "deny", "reason": "x"}), 0, "", None),
    (json.dumps({"hookSpecificOutput": {"additionalContext": "x"}}), 0, "", None),
    (json.dumps({"decision": "block", "reason": "go on", "madeUp": 1,
                 "systemMessage": "s"}), 0, "", "go on"),
])
def test_a_block_at_stop_goes_out_as_agys_continue(runner, answer, code, stderr, reason):
    start, cwd = runner
    platform = _platform(stderr)
    proc, out, [got] = start(agy_call(None, None, cwd, event="Stop", continuationActive=True),
                             event="Stop", answer=answer, code=code, stderr=stderr)
    assert got["stop_hook_active"] is True and proc.returncode == 0
    if code == 2 and isinstance(out.get("reason"), str):
        out["reason"] = _said(out["reason"], stderr, platform, empty=reason)
    assert out == ({} if reason is None else {"decision": "continue", "reason": reason})


@pytest.mark.parametrize("command,code", [(None, 1), ("no-such-program-loadout-probe", 127)])
def test_a_guard_that_crashes_lets_the_call_go_on_with_one_line(runner, command, code):
    start, cwd = runner
    proc, out, _ = start(agy_call("run_command", {"CommandLine": "x"}, cwd), command=command,
                         answer="Traceback", code=code, stderr="Boom: last line")
    assert (proc.returncode, out) == (1, {})
    line = proc.stderr.decode("utf-8")
    assert line.startswith("moxi-loadout-hook: PreToolUse hook exited with code ")
    assert line.count("\n") == 1


def test_a_refusal_before_a_crash_still_refuses(runner):
    start, cwd = runner
    args = {"Path": str(cwd / "a.md"), "Edits": [{"Target": "a", "Replacement": "b"},
                                                {"Target": "c", "Replacement": "d"}]}
    _, out, _ = start(agy_call("edit_file", args, cwd),
                      answers=[(json.dumps({"decision": "block", "reason": "first"}), 0),
                               ("", 1)])
    assert out == {"decision": "deny", "reason": "first"}
    _, out, _ = start(agy_call("edit_file", args, cwd),
                      answers=[("", 1), (json.dumps({"decision": "block", "reason": "two"}), 0)])
    assert out == {"decision": "deny", "reason": "two"}


def test_a_guard_starts_when_the_calls_cwd_is_gone(runner, tmp_path):
    start, cwd = runner
    gone = tmp_path / "gone"
    proc, _, [got] = start(agy_call("run_command", {"CommandLine": "x"}, gone),
                           run_dir=tmp_path)
    assert proc.returncode == 0
    assert got["cwd"] == str(gone) and Path(got["_dir"]).samefile(tmp_path)


def test_a_matcher_loadout_cant_translate_refuses_every_call(runner):
    start, cwd = runner
    _, out, got = start(agy_call("read_file", {"Path": str(cwd)}, cwd), matcher="(?i)read")
    assert not got and out["decision"] == "deny"
    assert "could not translate" in out["reason"]


def test_an_antigravity_call_loads_only_its_tables(tmp_path):
    table = tmp_path / "t.json"
    table.write_text(json.dumps({"antigravity": {"g": {"event": "PreToolUse",
                                                       "command": "exit 0", "matcher": "",
                                                       "timeout": 5}}}))
    body = json.dumps(agy_call("run_command", {"CommandLine": "x"}, tmp_path))
    probe = f"""
import io, sys
before = set(sys.modules)
sys.argv = ['moxi-loadout-hook', 'antigravity', {str(table)!r}, 'g']
sys.stdin = io.TextIOWrapper(io.BytesIO({body.encode()!r}))
from moxi_loadout.hook_runner import main
code = main()
sys.stderr.write(' '.join(sorted(set(sys.modules) - before)))
sys.exit(code)
"""
    proc = subprocess.run([sys.executable, "-P", "-c", probe], text=True, capture_output=True,
                          timeout=60)
    assert proc.returncode == 0, proc.stderr
    expected = ["moxi_loadout", "moxi_loadout.antigravity_calls",
                "moxi_loadout.antigravity_runner", "moxi_loadout.hook_calls",
                "moxi_loadout.hook_runner"]
    if os.name == "nt":
        expected.append("moxi_loadout.hook_windows")
    assert [name for name in proc.stderr.split() if name.startswith("moxi")] == expected


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_a_hook_on_bash_says_that_typed_text_doesnt_reach_it(platform):
    said = reach("antigravity", {"event": "PreToolUse", "matcher": "Bash"}, platform=platform)
    assert said.partly and not said.off
    assert "manage_task" in said.partly
    if platform == "win32":
        assert said.partly.startswith("Antigravity sends PowerShell commands")


def test_a_hook_on_bash_refuses_through_the_runner_or_its_row_says_it_doesnt(runner):
    start, cwd = runner
    said = reach("antigravity", {"event": "PreToolUse", "matcher": "Bash"})
    deny = json.dumps({"decision": "block", "reason": "no"})
    for own, call in antigravity_calls.CALLS.items():
        raw = _fill(TOOLS[own][0], cwd) if own in TOOLS else {}
        _, out, _ = start(agy_call(own, raw, cwd), matcher="Bash", answer=deny)
        if "Bash" in call.names:
            assert out == {"decision": "deny", "reason": "no"}, own
        elif own == antigravity_calls.TASK_TOOL:
            assert out == {} and own in said.partly


@pytest.mark.parametrize("event,matcher,off", [
    ("SessionStart", "startup", True), ("SessionStart", "", False), ("Stop", "", False),
    ("PostToolUse", "Read", False), ("UserPromptSubmit", "", True), ("Notification", "", True),
    ("PreToolUse", "NotebookEdit", True)])
def test_what_reaches_a_hook_in_antigravity(event, matcher, off):
    said = reach("antigravity", {"event": event, "matcher": matcher}, platform="linux")
    assert bool(said.off) is off and bool(said.partly) is not off, said
    if not off:
        assert said.partly.count(". ") <= 1, said.partly


def test_no_event_of_antigravitys_reads_ok_on_windows():
    for event in antigravity_calls.EVENTS:
        said = reach("antigravity", {"event": event, "matcher": ""}, platform="win32")
        assert said.partly and not said.off
