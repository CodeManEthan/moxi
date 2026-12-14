"""The trigger gate as turns runs it: the guard value, its switch and sessions function,
what its match covers, that a passing call never imports the gate, failing closed, the
records it keeps, and the shell's `claude --cloud`."""

from __future__ import annotations

import functools
import importlib
import json
import subprocess
import sys
import types

import pytest
from moxi.paths import Layout

from moxi_cloud import gate, settings, triggers

turns = pytest.importorskip("moxi_turns")
guards = importlib.import_module("moxi_cloud.guards")

LINE = "round acme/gate   stage B2   flow full"
ENV = "env_0123"


def write_config(text):
    path = Layout("cloud").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def switches(*, round_on=True, setup_on=False):
    write_config(f'loadout_repo = "acme/loadout"\nenvironment = "{ENV}"\n'
                 f"[triggers_guard]\nround = {str(round_on).lower()}\n"
                 f"setup = {str(setup_on).lower()}\n")


def call(tool, tool_input, *, cwd=None, harness="claude"):
    return turns.ToolCall(harness=harness, session_id="sess-1", agent_id=None, tool=tool,
                          input=tool_input, cwd=cwd)


def trigger(action, body=None, **more):
    found = {"action": action, **more}
    if body is not None:
        found["body"] = body
    return call("RemoteTrigger", found)


def body(brief, urls, env=ENV):
    return {"name": "a task", "run_once_at": "2026-12-08T22:00:00Z", "job_config": {
        "ccr": {"environment_id": env,
                "events": [{"data": {"message": {"content": brief, "role": "user"}}}],
                "session_context": {"sources": [{"git_repository": {"url": url}}
                                                for url in urls]}}}}


def gh(repo):
    return f"https://github.com/{repo}"


def records(name):
    path = gate.state_dir() / name
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture
def stage(monkeypatch):
    """rounds' stage_build stood in for: B2 of acme/gate is an open build in acme/api."""
    read = []

    def stage_build(round_name, stage_id):
        read.append((round_name, stage_id))
        return {"state": "empty", "why": "nothing yet", "repo": "api",
                "origin": "git@github.com:acme/api.git", "origin_why": None,
                "lead": "gate-lead"}

    monkeypatch.setattr(gate, "stage_reader", lambda: (stage_build, ""))
    return read


# -- the guard as turns loads it -----------------------------------------------------

def test_the_guard_value_and_its_switches():
    from moxi.units import switch_problem

    (guard,) = guards.GUARDS
    assert guard.problems() == []
    assert (guard.name, guard.switch, guard.sessions, guard.judge, guard.on_error,
            guard.who) == ("triggers", "triggers_guard.round",
                           "moxi_cloud.guards:setup_on", "moxi_cloud.guards:judge",
                           "deny", "any")
    for key in (settings.ROUND_SWITCH, settings.SETUP_SWITCH):
        assert switch_problem(settings.schema(), key) is None
    read_switch = importlib.import_module("moxi_turns.guards").read_switch
    assert read_switch("cloud", "triggers_guard.round") == (False, None)
    switches(round_on=True)
    assert read_switch("cloud", "triggers_guard.round") == (True, None)


def test_the_sessions_function_reads_the_setup_switch():
    import os

    assert guards.setup_on(dict(os.environ)) is False
    switches(round_on=False, setup_on=True)
    assert guards.setup_on(dict(os.environ)) is True


@pytest.mark.parametrize("on, switch, session, runs", [
    ([], False, False, False), ([], True, False, True), ([], False, True, True),
    (["cloud.triggers"], False, False, True)])
def test_it_runs_by_either_switch_or_by_guards_run_and_is_off_by_default(
        on, switch, session, runs):
    entry = types.SimpleNamespace(name="cloud", load=lambda: guards)
    loaded = turns.guards.load(on, entries=[entry],
                               switches=lambda module, key: (switch, None),
                               sessions=lambda target: (session, None))
    assert (loaded.get("cloud.triggers") is not None) is runs
    assert not loaded.problems


def covered(tool, tool_input, harness="claude"):
    entry_for = pytest.importorskip("moxi_turns.guards.run").entry_for

    entry = types.SimpleNamespace(name="cloud", load=lambda: guards)
    loaded = turns.guards.load(["cloud.triggers"], entries=[entry])
    row = entry_for(loaded.get("cloud.triggers"), harness, 3000)
    return row is not None and row.covers(tool, None, tool_input)


@pytest.mark.parametrize("tool, tool_input, covers", [
    ("RemoteTrigger", {"action": "list"}, False),
    ("RemoteTrigger", {"action": "create", "body": {}}, True),
    ("RemoteTrigger", {"action": "update", "trigger_id": "trig_01AB",
                       "body": {"enabled": False}}, True),
    ("RemoteTrigger", {"action": "delete-all"}, True),
    ("Bash", {"command": "ls -la", "description": "List files"}, False),
    ("Bash", {"command": "claude --cloud 'Fix it'"}, True),
    ("Bash", {"command": "claude --c\\loud 'Fix it'"}, True),
    ("Read", {"file_path": "/x"}, False),
])
def test_the_match_sends_the_judge_only_what_it_may_judge(tool, tool_input, covers):
    assert covered(tool, tool_input) is covers


def test_it_covers_each_harness_s_shell_call():
    assert covered("Bash", {"command": "claude --cloud x"}, harness="codex")
    assert covered("shell", {"command": "claude --cloud x"}, harness="opencode")
    assert covered("PowerShell", {"command": "claude --cloud 'x'"})
    assert covered("PowerShell", {"command": "& claude --cl`oud 'x'"})
    assert not covered("PowerShell", {"command": "Get-ChildItem -Force"})


def turns_guards():
    """turns' guard loader, whose harness table the declaration reads at import."""
    return importlib.import_module("moxi_turns.guards")


def test_pi_s_shell_calls_are_declared_and_covered_once_turns_lists_pi(monkeypatch):
    known = turns_guards().HARNESSES
    if "pi" not in known:
        monkeypatch.setattr(turns_guards(), "HARNESSES", (*known, "pi"))
    try:
        importlib.reload(guards)
        (guard,) = guards.GUARDS
        assert guard.calls == guards.CALLS
        assert guard.calls["pi"] == ("bash", "powershell")
        assert guard.problems() == []
        assert covered("bash", {"command": "claude --cloud x"}, harness="pi")
        assert covered("powershell", {"command": "& claude --cl`oud 'x'"}, harness="pi")
        assert not covered("bash", {"command": "ls -la"}, harness="pi")
        assert not covered("read", {"path": "/x"}, harness="pi")
    finally:
        monkeypatch.undo()
        importlib.reload(guards)


def test_pi_s_row_is_left_out_while_turns_doesn_t_list_pi(monkeypatch):
    known = turns_guards().HARNESSES
    monkeypatch.setattr(turns_guards(), "HARNESSES", tuple(h for h in known if h != "pi"))
    try:
        importlib.reload(guards)
        (guard,) = guards.GUARDS
        assert "pi" not in guard.calls
        assert guard.calls == {h: c for h, c in guards.CALLS.items() if h != "pi"}
        assert guard.problems() == []
        entry = types.SimpleNamespace(name="cloud", load=lambda: guards)
        loaded = turns.guards.load(["cloud.triggers"], entries=[entry])
        assert loaded.get("cloud.triggers") is not None and not loaded.problems
    finally:
        monkeypatch.undo()
        importlib.reload(guards)


@pytest.mark.parametrize("harness, tool, system, dialect", [
    ("claude", "Bash", "linux", "sh"), ("claude", "Bash", "win32", "sh"),
    ("claude", "PowerShell", "linux", "powershell"),
    ("claude", "PowerShell", "win32", "powershell"),
    ("codex", "Bash", "darwin", "sh"), ("codex", "Bash", "win32", "powershell"),
    ("opencode", "bash", "win32", "sh"),
    ("pi", "bash", "linux", "sh"), ("pi", "bash", "darwin", "sh"),
    ("pi", "bash", "win32", "sh"),
    ("pi", "powershell", "linux", "powershell"), ("pi", "powershell", "win32", "powershell"),
])
def test_a_shell_call_is_read_in_its_host_s_dialect(harness, tool, system, dialect):
    assert guards.shell_dialect(harness, tool, system=system) == dialect


# -- failing closed, and never for a passing call ------------------------------------

PASSING = [
    trigger("list"), trigger("get", trigger_id="trig_01AB"),
    trigger("run", trigger_id="trig_01AB"), trigger("run", {}, trigger_id="trig_01AB"),
    trigger("update", {"enabled": False}, trigger_id="trig_01AB"),
    trigger("update", {"clear_mcp_connections": True}, trigger_id="trig_01AB"),
    trigger("create_webhook_trigger", {"event": "push"}, trigger_id="trig_01AB"),
    trigger("list_runs", trigger_id="trig_01AB"),
    call("Bash", {"command": "ls"}),
    call("bash", {"command": "ls"}, harness="pi"),
    call("powershell", {"command": "Get-ChildItem"}, harness="pi"),
]


def no_gate(monkeypatch):
    """Make any import of moxi_cloud.gate fail."""
    import moxi_cloud

    monkeypatch.delattr(moxi_cloud, "gate", raising=False)
    monkeypatch.setitem(sys.modules, "moxi_cloud.gate", None)


def test_a_passing_call_never_imports_the_gate(monkeypatch):
    no_gate(monkeypatch)
    write_config("this is not toml [")
    for one in PASSING:
        assert guards.judge(one) is None, one.input


def test_a_judged_call_the_gate_can_t_judge_is_refused_naming_the_doctor(monkeypatch):
    no_gate(monkeypatch)
    found = guards.judge(trigger("create", body(LINE, [gh("acme/api")])))
    assert isinstance(found, turns.Deny)
    assert found.reason.startswith("refused (cloud.triggers): the guard could not judge")
    assert "moxi doctor cloud" in found.reason


def test_a_config_that_won_t_read_refuses_a_create(monkeypatch):
    write_config("this is not toml [")
    found = guards.judge(trigger("create", body(LINE, [gh("acme/api")])))
    assert isinstance(found, turns.Deny) and "moxi doctor cloud" in found.reason


# -- the records ---------------------------------------------------------------------

def test_an_admitted_create_is_recorded_with_its_hash_stage_and_lead(stage):
    switches()
    sent = body(f"{LINE}\n\nBuild it.", [gh("acme/api"), gh("acme/loadout")])
    assert guards.judge(trigger("create", sent)) is None
    (one,) = records(gate.ADMITTED)
    assert {key: one[key] for key in ("via", "session", "trigger", "round", "stage",
                                      "flow", "state", "repo", "github", "lead",
                                      "repos")} == {
        "via": "trigger", "session": "sess-1", "trigger": "a task", "round": "acme/gate",
        "stage": "B2", "flow": "full", "state": "empty", "repo": "api",
        "github": "acme/api", "lead": "gate-lead", "repos": ["acme/api", "acme/loadout"]}
    assert one["brief_hash"] == triggers.brief_hash(f"{LINE}\n\nBuild it.")
    assert one["at"].endswith("Z")
    assert stage == [("acme/gate", "B2")]
    assert records(gate.REFUSALS) == []


def test_a_refused_create_is_recorded_with_its_reasons(stage):
    switches()
    found = guards.judge(trigger("create", body("Fix it.", [gh("acme/api")])))
    assert isinstance(found, turns.Deny)
    assert "names no commissioned build" in found.reason
    (one,) = records(gate.REFUSALS)
    assert (one["via"], one["session"], one["trigger"]) == ("trigger", "sess-1", "a task")
    assert one["reasons"] == list(triggers.judge_call(
        "create", body("Fix it.", [gh("acme/api")]),
        triggers.Facts(round_on=True, data_repos=frozenset({"acme/loadout"}))).reasons)


def test_the_time_the_round_half_was_first_on_is_kept(stage):
    assert gate.round_on_since() is None
    switches()
    guards.judge(trigger("create", body("Not a build: x", [gh("acme/loadout")])))
    since = gate.round_on_since()
    assert since is not None
    guards.judge(trigger("create", body("Not a build: y", [gh("acme/loadout")])))
    assert gate.round_on_since() == since


def test_with_the_round_switch_on_and_rounds_absent_a_build_is_refused(monkeypatch):
    monkeypatch.setattr(gate, "stage_reader", lambda: (None, "rounds is not installed"))
    switches()
    found = guards.judge(trigger("create", body(LINE, [gh("acme/api")])))
    assert isinstance(found, turns.Deny) and "rounds is not installed" in found.reason
    assert guards.judge(trigger("create", body("Not a build: a report",
                                               [gh("acme/api")]))) is None


def test_the_setup_half_alone_judges_a_trigger(stage):
    switches(round_on=False, setup_on=True)
    found = guards.judge(trigger("create", body("Fix it.", [gh("acme/api")])))
    assert isinstance(found, turns.Deny)
    assert "lack the loadout repo" in found.reason
    assert "names no commissioned build" not in found.reason
    assert gate.round_on_since() is None


# -- the shell -----------------------------------------------------------------------

@pytest.mark.parametrize("command, tasks", [
    ("claude --cloud 'Fix the bug'", ["Fix the bug"]),
    ('/usr/local/bin/claude --model m --cloud "Fix it"', ["Fix it"]),
    ("cd /x && claude --cloud 'one' ; echo claude --cloud", ["one"]),
    ("bash -c \"claude --cloud 'nested'\"", ["nested"]),
    ("claude --cloud", [None]),
    ("claude -p 'no cloud here'", []),
    ("echo cloud", []),
    ("claude --cloud 'Fix it' --model opus", ["Fix it"]),
    ("claude --cloud 'Fix it' --model 'Not a build: x'", ["Fix it"]),
    ("claude --cloud='Fix it' --model opus", ["Fix it"]),
    ("claude 'Fix it' --cloud", ["Fix it"]),
    ("claude --cloud 'costs $5'; echo \"$HOME\"", ["costs $5"]),
])
def test_the_shell_reader_finds_each_cloud_start_and_its_task(command, tasks):
    assert [one.task for one in gate.shell_starts(command)] == tasks


@pytest.mark.parametrize("command", [
    "claude --cloud --model opus 'Fix it'", "claude --model opus 'Fix it' --cloud"])
def test_a_task_that_isn_t_cloud_s_own_argument_among_other_words_is_refused(command):
    (one,) = gate.shell_starts(command)
    assert one.task is None and "right after --cloud" in one.unreadable


@pytest.mark.parametrize("command, tasks", [
    ("claude --cloud 'Fix it' --model opus", ["Fix it"]),
    ("& claude --cloud 'Fix it'", ["Fix it"]),
    ("& 'C:\\Tools\\claude.exe' --cloud \"Fix it\"", ["Fix it"]),
    ("Set-Location C:\\x; claude.cmd --cloud 'one'", ["one"]),
    ("powershell -Command \"claude --cloud 'nested'\"", ["nested"]),
])
def test_the_shell_reader_reads_powershell(command, tasks):
    assert [one.task for one in gate.shell_starts(command, dialect="powershell")] == tasks


def test_a_powershell_variable_task_is_unreadable():
    (one,) = gate.shell_starts('claude --cloud "$task"', dialect="powershell")
    assert one.unreadable
    (literal,) = gate.shell_starts("claude --cloud '$task'", dialect="powershell")
    assert literal.task == "$task"


@pytest.mark.parametrize("command", [
    'claude --cloud "$TASK"', "claude --cloud $(cat brief.md)", "claude --cloud 'open"])
def test_a_task_the_text_doesn_t_hold_is_unreadable(command):
    assert any(one.unreadable for one in gate.shell_starts(command))


@pytest.mark.parametrize("command, dialect", [
    ("claude --cloud 'Fix the test' > \"$LOG\"", "sh"),
    ("claude --cloud 'Fix the test' 2>> \"$X\"", "sh"),
    ("claude --cloud 'Fix the test' 2>\"$LOG\"", "sh"),
    ("claude --cloud 'Fix the test' >$LOG", "sh"),
    ("claude --cloud 'Fix the test' &> \"$LOG\"", "sh"),
    ("claude --cloud 'Fix the test' <<EOF\n$X\nEOF", "sh"),
    ("LOG=$HOME/x claude --cloud 'Fix the test'", "sh"),
    ("claude --cloud 'Fix the test' --model \"$M\"", "sh"),
    ("claude --cloud 'Fix the test' > $f", "powershell"),
    ("claude --cloud 'Fix the test' 2>> \"$f\"", "powershell"),
    ("claude --cloud 'Fix the test' *> $env:LOG", "powershell"),
    ("claude --cloud 'Fix the test' --model $m", "powershell"),
])
def test_a_dollar_outside_the_task_word_leaves_the_task_readable(command, dialect):
    assert [one.task for one in gate.shell_starts(command, dialect=dialect)] == [
        "Fix the test"]


@pytest.mark.parametrize("command, dialect", [
    ('claude --cloud "$TASK" > "$LOG"', "sh"),
    ("claude --cloud $(cat brief.md) 2> err.txt", "sh"),
    ("claude --cloud \"Fix $X\">out.txt", "sh"),
    ('claude --cloud "$task" > $f', "powershell"),
    ("claude --cloud $(Get-Content brief.md) > out.txt", "powershell"),
])
def test_a_task_given_as_a_variable_or_substitution_is_unreadable_beside_a_redirect(
        command, dialect):
    (one,) = gate.shell_starts(command, dialect=dialect)
    assert one.task is None and "literal text" in one.unreadable


@pytest.fixture
def repo_dir(tmp_path):
    root = tmp_path / "api"
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "remote", "add", "origin", "git@github.com:acme/api.git"],
                   cwd=root, check=True)
    return str(root)


def test_a_shell_start_is_judged_against_the_cwd_s_repo(stage, repo_dir):
    switches()
    refused = guards.judge(call("Bash", {"command": "claude --cloud 'Fix it'"},
                                cwd=repo_dir))
    assert isinstance(refused, turns.Deny)
    assert "attaches acme/api" in refused.reason
    assert guards.judge(call("Bash", {"command": f"claude --cloud '{LINE}'"},
                             cwd=repo_dir)) is None
    assert records(gate.ADMITTED)[0]["via"] == "shell"
    assert guards.judge(call("Bash", {"command": "claude --cloud 'Not a build: look'"},
                             cwd=repo_dir)) is None
    unread = guards.judge(call("Bash", {"command": 'claude --cloud "$TASK"'},
                               cwd=repo_dir))
    assert isinstance(unread, turns.Deny) and "literal text" in unread.reason


def test_a_powershell_start_is_judged_against_the_cwd_s_repo(stage, repo_dir):
    switches()
    refused = guards.judge(call("PowerShell", {"command": "claude --cloud 'Fix it'"},
                                cwd=repo_dir))
    assert isinstance(refused, turns.Deny)
    assert "attaches acme/api" in refused.reason
    admitted = call("PowerShell", {"command": f"& claude --cloud '{LINE}' --model opus"},
                    cwd=repo_dir)
    assert guards.judge(admitted) is None
    assert records(gate.ADMITTED)[0]["via"] == "shell"


@pytest.mark.parametrize("tool, command", [
    ("bash", "claude --cloud 'Fix it'"),
    ("powershell", "& claude --cloud 'Fix it'"),
])
def test_a_pi_shell_start_is_judged_against_the_cwd_s_repo(stage, repo_dir, tool,
                                                           command):
    """A Pi `bash` or `powershell` call, the model's or one a `codemode` script makes
    (which reaches the judge as the same call), is judged as any shell start is."""
    switches()
    refused = guards.judge(call(tool, {"command": command}, cwd=repo_dir, harness="pi"))
    assert isinstance(refused, turns.Deny)
    assert "attaches acme/api" in refused.reason
    admitted = call(tool, {"command": f"claude --cloud '{LINE}'"}, cwd=repo_dir,
                    harness="pi")
    assert guards.judge(admitted) is None
    assert records(gate.ADMITTED)[0]["via"] == "shell"


def test_a_codex_shell_call_on_windows_is_read_as_powershell(stage, repo_dir,
                                                              monkeypatch):
    read = []
    real = gate.shell_starts

    def shell_starts(command, *, dialect="sh", depth=0):
        read.append(dialect)
        return real(command, dialect=dialect, depth=depth)

    monkeypatch.setattr(gate, "shell_starts", shell_starts)
    monkeypatch.setattr(guards, "shell_dialect",
                        functools.partial(guards.shell_dialect, system="win32"))
    switches()
    refused = guards.judge(call("Bash", {"command": "claude --cloud 'Fix it'"},
                                cwd=repo_dir, harness="codex"))
    assert isinstance(refused, turns.Deny) and "attaches acme/api" in refused.reason
    assert read == ["powershell"]


def test_a_shell_start_passes_with_the_round_half_off(stage, repo_dir):
    switches(round_on=False, setup_on=True)
    assert guards.judge(call("Bash", {"command": "claude --cloud 'Fix it'"},
                             cwd=repo_dir)) is None
