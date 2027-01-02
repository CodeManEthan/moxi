"""The hook runner speaks Claude's contract to the command and loadout's own form to
Pi's extension."""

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

from moxi_loadout import hook_files, hook_runner, muse_calls, pi_calls, stores
from moxi_loadout.hook_reach import reach

TOOLS = {
    "bash": ({"command": "echo one", "timeout": 5}, "Bash", {"command": "echo one"}),
    "powershell": ({"command": "echo one"}, "PowerShell", {"command": "echo one"}),
    "read": ({"path": "one.md", "offset": 2, "limit": 3}, "Read",
             {"file_path": "CWD/one.md", "offset": 2, "limit": 3}),
    "write": ({"path": "CWD/one.md", "content": "a"}, "Write",
              {"file_path": "CWD/one.md", "content": "a"}),
    "edit": ({"path": "one.md", "edits": [{"oldText": "a", "newText": "b"}]}, "Edit",
             {"file_path": "CWD/one.md", "old_string": "a", "new_string": "b"}),
    "grep": ({"pattern": "one", "path": "src", "glob": "*.py", "ignoreCase": True}, "Grep",
             {"pattern": "one", "path": "src", "glob": "*.py"}),
    "find": ({"pattern": "*.py", "path": "src"}, "Glob", {"pattern": "*.py", "path": "src"}),
    "ls": ({"path": "src"}, "LS", {"path": "src"}),
    "mcp__srv__ping": ({"ping": "one"}, "mcp__srv__ping", {"ping": "one"}),
    "codemode": ({"code": "x"}, "codemode", {"code": "x"}),
}


def _python(body: str) -> str:
    encoded = base64.b64encode(body.encode("utf-8")).decode("ascii")
    args = [sys.executable, "-P", "-c", f"import base64; exec(base64.b64decode('{encoded}'))"]
    shell = hook_runner._shell("", dict(os.environ))
    if shell[0] == "powershell.exe":
        return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in args)
    return shlex.join(args)


def guard(seen: Path, answer: str = "", code: int = 0, stderr: str = "") -> str:
    return _python(f"""
import json, os, sys
data = json.load(sys.stdin)
data['_dir'] = os.getcwd()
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
    program = Path(shutil.copy2(installed, tmp_path / ("pi rünner" + suffix)))
    table = tmp_path / "pi table.json"
    cwd = tmp_path / "wörk"
    cwd.mkdir()
    seen = tmp_path / "seen.jsonl"

    def start(body, *, command=None, event="PreToolUse", matcher="", timeout_s=10,
              answer="", code=0, stderr="", hook="guard", rules=None, previous=None,
              muse_rules=None):
        entry = dict(event=event, command=command or guard(seen, answer, code, stderr),
                     matcher=matcher, timeout=timeout_s)
        if previous is not None:
            entry["previous"] = previous
        table.write_text(json.dumps({"hooks": {}, "pi": {hook: entry},
                                     "rules": muse_rules or {},
                                     "pi_rules": rules or {}}), encoding="utf-8")
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        proc = subprocess.run([program, "pi", str(table), hook], input=body,
                              capture_output=True, timeout=60)
        out = json.loads(proc.stdout) if proc.stdout.strip() else {}
        got = ([json.loads(line) for line in seen.read_text(encoding="utf-8").splitlines()]
               if seen.exists() else [])
        seen.unlink(missing_ok=True)
        return proc, out, got

    return start, cwd


def pi_call(name, fields, cwd, **extra):
    return dict(tool_name=name, tool_input=fields, tool_use_id="c1", cwd=str(cwd),
                session_id="s", transcript_path=None, **extra)


def _fill(value, cwd):
    if isinstance(value, str):
        return str(cwd / value[4:]) if value.startswith("CWD/") else value
    if isinstance(value, dict):
        return {key: _fill(item, cwd) for key, item in value.items()}
    return value


@pytest.mark.parametrize("own", sorted(TOOLS))
def test_each_pi_tool_reaches_the_guard_in_claudes_terms(runner, own):
    start, cwd = runner
    raw, name, fields = TOOLS[own]
    proc, out, got = start(pi_call(own, _fill(raw, cwd), cwd))
    assert proc.returncode == 0, proc.stderr
    assert out == {}
    [seen] = got
    assert seen["tool_name"] == name
    assert seen["tool_input"] == _fill(fields, cwd)
    assert seen["hook_event_name"] == "PreToolUse"


def test_powershell_counts_for_a_bash_matcher(runner):
    start, cwd = runner
    proc, out, got = start(pi_call("powershell", {"command": "echo x"}, cwd),
                           matcher="Bash", code=2, stderr="no")
    assert out == {"decision": "deny", "reason": "no"}
    assert got[0]["tool_name"] == "Bash"


def test_a_changed_input_goes_back_under_pis_names(runner):
    start, cwd = runner
    answer = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                "updatedInput": {"file_path": str(cwd / "one.md"),
                                                                 "content": "b"}}})
    _, out, _ = start(pi_call("write", {"path": str(cwd / "one.md"), "content": "a"}, cwd),
                      answer=answer)
    assert out["updatedInput"] == {"path": str(cwd / "one.md"), "content": "b"}


def test_an_edit_is_asked_once_per_part_and_a_changed_part_goes_to_its_place(runner):
    start, cwd = runner
    seen = cwd.parent / "edit-seen.jsonl"
    command = _python(f"""
import json, sys
data = json.load(sys.stdin)
with open({str(seen)!r}, 'a', encoding='utf-8') as fh:
    fh.write(json.dumps(data, ensure_ascii=False) + '\\n')
out = {{"hookSpecificOutput": {{"hookEventName": "PreToolUse", "updatedInput": {{
    "file_path": data["tool_input"]["file_path"],
    "old_string": data["tool_input"]["old_string"],
    "new_string": data["tool_input"]["old_string"] + "!"}}}}}}
sys.stdout.write(json.dumps(out))
""")
    raw = {"path": "one.md", "edits": [{"oldText": "a", "newText": "b"},
                                       {"oldText": "x", "newText": "y"}]}
    _, out, _ = start(pi_call("edit", raw, cwd), command=command)
    got = [json.loads(line) for line in seen.read_text(encoding="utf-8").splitlines()]
    assert len(got) == 2
    assert out["updatedInput"]["edits"] == [{"oldText": "a", "newText": "a!"},
                                            {"oldText": "x", "newText": "x!"}]


def test_an_ask_with_a_changed_input_is_refused(runner):
    start, cwd = runner
    answer = json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "ask",
        "permissionDecisionReason": "check it",
        "updatedInput": {"command": "echo two"}}})
    _, out, _ = start(pi_call("bash", {"command": "echo one"}, cwd), answer=answer)
    assert out["decision"] == "deny" and "changed the tool input" in out["reason"]


def test_a_crash_gives_one_line_and_no_answer(runner):
    start, cwd = runner
    proc, out, _ = start(pi_call("bash", {"command": "echo one"}, cwd),
                         code=1, stderr="trace\nboom\n")
    assert proc.returncode == 1
    assert out == {}
    assert proc.stderr.decode().startswith("moxi-loadout-hook: PreToolUse hook exited "
                                           "with code 1: boom")


def test_an_unanalysable_matcher_refuses_every_call(runner):
    start, cwd = runner
    proc, out, got = start(pi_call("bash", {"command": "echo one"}, cwd), matcher="Bash(")
    assert proc.returncode == 0, proc.stderr
    assert out["decision"] == "deny"
    assert got == []


def test_off_events_read_off():
    for event, why in pi_calls.OFF_EVENTS.items():
        found = reach("pi", {"event": event, "matcher": ""})
        assert found.off == why


def test_no_pi_hook_reads_ok_yet():
    found = reach("pi", {"event": "PreToolUse", "matcher": "Bash"})
    assert found.partly and not found.off


def test_readme_says_what_pis_runner_takes_from_its_tables():
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    tables: dict[str, list[list[str]]] = {}
    rows = None
    for line in readme.splitlines():
        if not line.startswith("|"):
            rows = None
            continue
        cells = [c.strip().replace("`", "") for c in line.strip().strip("|").split("|")]
        if rows is None:
            rows = tables.setdefault(" | ".join(cells), [])
        elif not set(line) <= set("|-: "):
            rows.append(cells)
    [event_rows] = [r for heading, r in tables.items()
                    if heading.startswith("Event | Coverage through the runner in Pi")]
    assert dict(event_rows) == {
        **{event: f"partly. {why}" for event, why in pi_calls.EVENTS.items()},
        **{event: f"off. {why}" for event, why in pi_calls.OFF_EVENTS.items()},
    }
    [tool_rows] = [r for heading, r in tables.items() if heading.startswith("Pi tool")]
    assert {tuple(row) for row in tool_rows} == {
        (own, ", ".join(call.names),
         ", ".join(f"{before} → {after}"
                   for before, after in sorted((call.fields | call.part_fields).items())))
        for own, call in pi_calls.CALLS.items() if call.fields or call.part_fields
    }
    for own, call in pi_calls.CALLS.items():
        for word in (own, *call.names, call.parts, *call.keep):
            if word:
                assert f"`{word}`" in readme, (own, word)
    for fields in pi_calls.ANSWER_FIELDS.values():
        for name in fields:
            assert name in readme, name


def test_a_replacement_drops_fields_the_hook_omitted(runner):
    start, cwd = runner
    answer = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                "updatedInput": {
                                                    "file_path": str(cwd / "one.md")}}})
    _, out, _ = start(pi_call("read", {"path": str(cwd / "one.md"), "offset": 7,
                                       "limit": 3}, cwd), answer=answer)
    assert out["updatedInput"] == {"path": str(cwd / "one.md")}
    answer = json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                "updatedInput": {"code": "y"}}})
    _, out, _ = start(pi_call("codemode", {"code": "x", "optional": 1}, cwd),
                      answer=answer)
    assert out["updatedInput"] == {"code": "y"}


def test_a_custom_tool_keeps_its_own_name(runner):
    start, cwd = runner
    proc, out, got = start(pi_call("custom__sample", {"a": 1}, cwd),
                           matcher="custom__sample", code=2, stderr="no")
    assert proc.returncode == 0, proc.stderr
    assert out == {"decision": "deny", "reason": "no"}
    assert got[0]["tool_name"] == "custom__sample"
    found = reach("pi", {"event": "PreToolUse", "matcher": "codemode"})
    assert found.partly and not found.off


def test_a_gone_call_dir_falls_back_to_the_session_dir(runner, tmp_path):
    start, cwd = runner
    gone = tmp_path / "gone"
    body = pi_call("bash", {"command": "echo one"}, gone, session_dir=str(cwd))
    proc, out, got = start(body, code=2, stderr="no")
    assert proc.returncode == 0, proc.stderr
    assert out == {"decision": "deny", "reason": "no"}
    assert got[0]["_dir"] == str(cwd)


def test_an_old_event_still_refuses_after_the_hook_moves(runner):
    start, cwd = runner
    body = pi_call("bash", {"command": "echo one"}, cwd, hook_event_name="PreToolUse")
    proc, out, got = start(body, event="PostToolUse", code=2, stderr="no",
                           previous=[["PreToolUse", ""]])
    assert proc.returncode == 0, proc.stderr
    assert out == {"decision": "deny", "reason": "no"}
    assert got and got[0]["hook_event_name"] == "PreToolUse"
    # A call for the new event runs the guard as the new event, not the old one.
    body = pi_call("bash", {"command": "echo one"}, cwd, hook_event_name="PostToolUse")
    _, out, got = start(body, event="PostToolUse", code=2, stderr="no",
                        previous=[["PreToolUse", ""]])
    assert got and got[0]["hook_event_name"] == "PostToolUse"


def test_pi_rules_ignore_muses_rules(runner):
    pytest.importorskip("moxi_turns")
    start, cwd = runner
    muse = {"other": {"deny": [["echo", "muse"]]}}
    pi = {"guard": {"deny": [["echo", "pi"]]}}
    for rules, muse_rules in ((pi, muse), (pi, muse)):
        body = pi_call("bash", {"command": "echo muse"}, cwd)
        _, out, _ = start(body, hook=pi_calls.RULES_HOOK, rules=rules,
                          muse_rules=muse_rules)
        assert out == {}
        body = pi_call("bash", {"command": "echo pi"}, cwd)
        _, out, _ = start(body, hook=pi_calls.RULES_HOOK, rules=rules,
                          muse_rules=muse_rules)
        assert out["decision"] == "deny"


def test_an_ask_wins_over_an_allow_in_either_order(runner):
    pytest.importorskip("moxi_turns")
    start, cwd = runner
    body = pi_call("bash", {"command": "git push"}, cwd)
    for limits in ({"ask": [["git", "push"]], "allow": [["git", "push"]]},
                   {"allow": [["git", "push"]], "ask": [["git", "push"]]}):
        _, out, _ = start(body, hook=pi_calls.RULES_HOOK, rules={"guard": limits})
        assert out["decision"] == "ask"


def _hook_program(tmp_path):
    suffix = ".exe" if os.name == "nt" else ""
    installed = Path(sysconfig.get_path("scripts"), "moxi-loadout-hook" + suffix)
    return Path(shutil.copy2(installed, tmp_path / ("pi rünner" + suffix)))


def _rules_table_without_pi_rules(entries):
    """A rules table with no pi_rules key: empty hooks, muse rules under rules."""
    table = {"hooks": {}}
    table["rules"] = {
        record["item"].removeprefix("permissions:"): record["runner_rules"]
        for record in entries
        if record.get("harness") == "muse" and record.get("runner_rules")}
    table.setdefault("hooks", {})
    table.setdefault("rules", {})
    return (json.dumps(table, indent=2, sort_keys=True) + "\n").encode()


def test_a_pi_session_that_outlives_the_last_pi_rule_ignores_muses_rules(tmp_path):
    pytest.importorskip("moxi_turns")
    muse = {"item": "permissions:other", "harness": "muse",
            "runner_rules": {"deny": [["echo", "muse"]]}}
    pi = {"item": "permissions:guard", "harness": "pi",
          "runner_rules": {"deny": [["echo", "pi"]]}}
    hook_files.write_table({"entries": [muse, pi]}, {"hooks"}, set(), wrote_rules=True)
    hook_files.write_table({"entries": [muse]}, {"hooks"}, set(), wrote_rules=True)
    table = stores.hooks_path()
    data = json.loads(table.read_text(encoding="utf-8"))
    assert "pi_rules" not in data and "muse" not in data
    assert data["rules"] == {"other": {"deny": [["echo", "muse"]]}}
    body = json.dumps(pi_call("bash", {"command": "echo muse"}, tmp_path)).encode()
    proc = subprocess.run([_hook_program(tmp_path), "pi", str(table), pi_calls.RULES_HOOK],
                          input=body, capture_output=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == b""


def test_a_rules_table_without_pi_rules_serves_muse_and_not_pi(tmp_path):
    pytest.importorskip("moxi_turns")
    from test_muse_runner import muse_call

    muse = {"item": "permissions:other", "harness": "muse",
            "runner_rules": {"deny": [["echo", "muse"]]}}
    table = tmp_path / "hooks.json"
    table.write_bytes(_rules_table_without_pi_rules([muse]))
    data = json.loads(table.read_text(encoding="utf-8"))
    assert "pi_rules" not in data and data["hooks"] == {}
    assert data["rules"] == {"other": {"deny": [["echo", "muse"]]}}
    program = _hook_program(tmp_path)
    platform = "win32" if os.name == "nt" else "posix"
    tool = muse_calls.SHELLS[platform][0]
    muse_body = json.dumps(muse_call(tool, {"command": "echo muse"}, tmp_path)).encode()
    muse_proc = subprocess.run(
        [program, "muse", str(table), muse_calls.RULES_HOOK],
        input=muse_body, capture_output=True, timeout=60)
    assert muse_proc.returncode == 0, muse_proc.stderr
    answer = json.loads(muse_proc.stdout)["hookSpecificOutput"]
    assert answer["permissionDecision"] == "deny"
    assert "other" in answer["permissionDecisionReason"]
    pi_body = json.dumps(pi_call("bash", {"command": "echo muse"}, tmp_path)).encode()
    pi_proc = subprocess.run([program, "pi", str(table), pi_calls.RULES_HOOK],
                             input=pi_body, capture_output=True, timeout=60)
    assert pi_proc.returncode == 0, pi_proc.stderr
    assert pi_proc.stdout.strip() == b""


def test_pi_rules_deny_and_ask(runner, monkeypatch):
    pytest.importorskip("moxi_turns")
    start, cwd = runner
    rules = {"guard": {"deny": [["curl"]], "ask": [["git", "push"]]}}
    body = pi_call("bash", {"command": "curl https://example.invalid"}, cwd)
    proc, out, _ = start(body, hook=pi_calls.RULES_HOOK, rules=rules)
    assert proc.returncode == 0, proc.stderr
    assert out["decision"] == "deny"
    body = pi_call("bash", {"command": "git push"}, cwd)
    _, out, _ = start(body, hook=pi_calls.RULES_HOOK, rules=rules)
    assert out["decision"] == "ask"
