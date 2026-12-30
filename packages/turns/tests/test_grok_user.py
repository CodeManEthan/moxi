"""turns' guards hook in Grok's hooks folder (`grok_user`): the two files it writes, the
script run for real by `sh` when the ping can't answer, the ping on Grok's payload and
under turns' ACP host's mark, placing and removal, `grok_points`, setup's step and the
doctor's two rows. No test starts the machine's `grok`: the doctor's rows ask a stand-in
that prints the shapes Grok 1.0.116's `grok inspect --json` prints."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from conftest import write_config
from moxi_turns import grok_user, guards_ping, harness_setup, run_limit, tool_list
from moxi_turns.guards import (NO_NESTED_AGENTS_DENY, Deny, Found, Guard, Loaded, On,
                               removal, seen)
from moxi_turns.guards.run import GuardRunner

ME = __name__
RM = "cd build && rm -rf *"


def _remedy(row, problem, words, command="moxi install turns"):
    """The row's sentence, and the command when one repairs it."""
    whole = words if command is None else f"{words}. Run: {command}"
    assert (row.problem, row.fix_words, row.fix_command, row.fix) == (
        problem, words, command, whole), row
#: The length of the long path each refusal has to name whole.
LONG_PATH = 120
POSIX = pytest.mark.skipif(os.name == "nt", reason="the POSIX script runs under sh")
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="the .cmd script runs under cmd")


# -- helpers -------------------------------------------------------------------------------


def grok_env(tmp_path: Path, name: str = "grok", **extra) -> dict:
    """The process's environment with a Grok folder of the test's own, made."""
    base = tmp_path / name
    base.mkdir(parents=True, exist_ok=True)
    return {**os.environ, grok_user.GROK_HOME_ENV: str(base), **extra}


def payload(tool, tool_input=None, **extra) -> dict:
    data = {"session_id": "s-1", "cwd": "/work", "tool_name": tool,
            "tool_input": tool_input or {}, "tool_use_id": "call-1",
            "transcript_path": "/t.jsonl", "permission_mode": "default"}
    data.update({"sessionId": data["session_id"], "toolName": tool,
                 "toolInput": data["tool_input"], "toolUseId": "call-1",
                 "transcriptPath": "/t.jsonl", "permissionMode": "default"})
    data.update(extra)
    return data


def program(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)
    return path


def crashing_ping(where: Path) -> Path:
    return program(where / "crash-ping", "#!/bin/sh\necho boom >&2\nexit 3\n")


def record(*, removal_on: bool, nested_on: bool, env=None) -> Path:
    return seen.write_record({"removal": removal_on, "no_nested_agents": nested_on,
                              "ask_step": False}, path=seen.record_path(env))


def run_hook(env, data=None) -> subprocess.CompletedProcess:
    return grok_user.run_hook(env, stdin=json.dumps(data or payload("run_terminal_command",
                                                                     {"command": "ls"})))


def run_script(env, data=None) -> subprocess.CompletedProcess:
    """The script alone, as the hook's `-c` text runs it, its `$0` its own path."""
    return subprocess.run(["/bin/sh", str(grok_user.script_path(env))],
                          input=json.dumps(data or payload("run_terminal_command")),
                          capture_output=True, text=True, timeout=60, env=env, check=False)


def first_line(done) -> str:
    return next((line for line in done.stderr.splitlines() if line.strip()), "")


def answer_of(done) -> dict | None:
    text = done.stdout.strip()
    return json.loads(text) if text else None


def refusal(answer) -> str | None:
    if answer is None:
        return None
    spec = answer["hookSpecificOutput"]
    return spec.get("permissionDecisionReason") \
        if spec.get("permissionDecision") == "deny" else None


def files_of(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


# -- the two files -------------------------------------------------------------------------


def test_the_hook_file_names_sh_the_script_and_the_tools_of_every_guard(tmp_path):
    env = grok_env(tmp_path)
    hook = grok_user.wanted_hook(env, windows=False)
    group = hook["hooks"]["PreToolUse"][0]
    assert group["matcher"] == "Shell|Task|monitor|run_terminal_command|spawn_subagent"
    handler = group["hooks"][0]
    assert handler["type"] == "command" and handler["command"] == "/bin/sh"
    assert handler["timeout"] == grok_user.TIMEOUT_S > guards_ping.WAIT_S
    assert handler["args"][0] == "-c" and handler["args"][2:] == [
        "moxi-turns", str(grok_user.script_path(env, windows=False))]
    assert "failClosed" not in handler and "failClosed" not in group


def test_on_windows_the_hook_runs_the_cmd_file_with_no_args(tmp_path):
    env = grok_env(tmp_path)
    handler = grok_user.wanted_hook(env, windows=True)["hooks"]["PreToolUse"][0]["hooks"][0]
    assert handler["command"] == str(grok_user.hooks_dir(env) / "moxi-turns.cmd")
    assert handler["args"] == []


def test_the_matcher_names_the_tools_of_guards_that_are_off(turns_env, tmp_path):
    write_config(turns_env, "[guards]\nremoval = false\nno_nested_agents = false\n")
    assert grok_user.patterns(grok_env(tmp_path)) == [
        "Shell", "Task", "monitor", "run_terminal_command", "spawn_subagent"]


def test_a_stamped_guard_never_makes_it_every_tool_nor_question_mode_names_a_tool(
        turns_env, tmp_path):
    write_config(turns_env, "[guards]\nquestion_mode = true\nremoval = true\n")
    env = grok_env(tmp_path, **{tool_list.TOOLS_ENV: tool_list.stamp(["Read"], None),
                                run_limit.RUN_LIMIT_ENV: run_limit.run_limit_stamp(60, 5)})
    named = grok_user.patterns(env)
    assert "*" not in named and "ask_user_question" not in named
    assert "AskQuestion" not in named
    assert grok_user.matcher(named) == "Shell|Task|monitor|run_terminal_command|spawn_subagent"


def test_a_persons_guard_that_names_every_tool_makes_it_every_tool(turns_env, tmp_path):
    guard = tmp_path / "mine.toml"
    guard.write_text('[[guard]]\nname = "mine"\ndeny = "no"\n[guard.calls]\ngrok = ["*"]\n')
    write_config(turns_env, f"[guards]\nrun = [{json.dumps(str(guard))}]\n")
    assert grok_user.matcher(grok_user.patterns(grok_env(tmp_path))) == "*"


GUARD_TOOLS = "Shell|Task|monitor|run_terminal_command|spawn_subagent"


@pytest.fixture
def with_usage(monkeypatch):
    """The guard group reads usage's entry beside turns', so usage's worker ceiling, which
    names every Grok tool, is among the guards available."""
    pytest.importorskip("moxi_usage.guards")
    from importlib.metadata import entry_points

    from moxi import modules
    from moxi_turns import guards

    offered = [e for e in entry_points(group=guards.GROUP) if e.name in ("turns", "usage")]
    real = modules.extensions
    monkeypatch.setattr(modules, "extensions", lambda group: (
        offered if group == guards.GROUP else real(group)))


def test_the_ceiling_off_leaves_the_matcher_as_the_other_guards_name_it(
        turns_env, tmp_path, with_usage):
    env = grok_env(tmp_path)
    from moxi_turns import guards

    loaded = guards.load(env=env)
    assert [f.guard.patterns("grok") for f in loaded.off if f.id == "usage.ceiling"] == [
        ("*",)]
    assert grok_user.matcher(grok_user.patterns(env)) == GUARD_TOOLS
    write_config(turns_env, "[guards]\nremoval = false\nno_nested_agents = false\n")
    assert grok_user.matcher(grok_user.patterns(env)) == GUARD_TOOLS


def test_a_guard_that_names_every_tool_and_is_off_does_not_widen_the_hook(
        turns_env, tmp_path, monkeypatch):
    from moxi_turns import guards

    wide = Guard(name="wide", calls={"grok": ("*",)}, deny="no", switch="wide.enabled")
    narrow = Guard(name="narrow", calls={"grok": ("read_file",)}, deny="no",
                   switch="narrow.enabled")
    monkeypatch.setattr(guards, "load", lambda **kw: Loaded(off=(
        Found("x.wide", wide, "module", module="x"),
        Found("x.narrow", narrow, "module", module="x"))))
    named = grok_user.patterns(grok_env(tmp_path))
    assert "*" not in named and "read_file" in named
    assert grok_user.matcher(named) == "Shell|Task|monitor|read_file|run_terminal_command|" \
                                       "spawn_subagent"
    monkeypatch.setattr(guards, "load", lambda **kw: Loaded(on=(
        On(Found("x.wide", wide, "module", module="x"), ("switch",)),)))
    assert grok_user.matcher(grok_user.patterns(grok_env(tmp_path))) == "*"


def test_the_ceiling_on_makes_the_hook_written_again_every_tool(turns_env, tmp_path,
                                                                with_usage):
    write_config(turns_env, '[guards]\nrun = ["usage.ceiling"]\n')
    env = grok_env(tmp_path)
    assert grok_user.matcher(grok_user.patterns(env)) == "*"
    grok_user.place(env, ping=str(tmp_path / "ping"))
    assert grok_user.placed_matcher(env) == "*"
    assert grok_user.unnamed("*", env) == []


@POSIX
def test_the_ceiling_on_with_the_old_hook_is_named_as_left_out(turns_env, tmp_path,
                                                               monkeypatch, with_usage):
    env = grok_env(tmp_path)
    ping_file = program(tmp_path / "bin" / "ping", "#!/bin/sh\nexit 0\n")
    grok_user.place(env, ping=str(ping_file))
    assert grok_user.placed_matcher(env) == GUARD_TOOLS
    assert grok_user.grok_points(env) == {"pre": True, "after": False, "reason": ""}
    write_config(turns_env, '[guards]\nrun = ["usage.ceiling"]\n')
    assert grok_user.unnamed(GUARD_TOOLS, env) == [("usage.ceiling", ["*"])]
    assert grok_user.grok_points(env) == {"pre": True, "after": False,
                                          "reason": "usage.ceiling"}
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    with_grok(monkeypatch, fake_grok(tmp_path, inspect_answer(env)))
    row = grok_user.row(env)
    assert row.state == "fail" and "usage.ceiling (*)" in row.detail
    _remedy(row, "Turns' Grok hook leaves out tools that guards cover, so calls to them run unguarded",
            "Install turns again so its Grok hook covers every guarded tool")


@pytest.mark.parametrize(("match", "tool", "selected"), [
    ("monitor|run_terminal_command", "monitor", True),
    ("monitor|run_terminal_command", "run_terminal", False),
    ("monitor, run_terminal_command", "run_terminal_command", True),
    ("*", "anything", True), ("", "anything", True), (None, "anything", True),
    ("^(?:mcp__.*)$", "mcp__x", True), ("^(?:mcp__.*)$", "x_mcp__", False),
])
def test_grok_reads_a_matcher_as_a_list_or_a_regular_expression(match, tool, selected):
    assert grok_user.selects(match, tool) is selected


def test_a_glob_pattern_is_named_only_whole():
    match = grok_user.matcher(["mcp__*", "monitor"])
    assert match == "^(?:mcp__.*|monitor)$"
    assert grok_user.names(match, "mcp__*") and grok_user.names(match, "monitor")
    assert not grok_user.names("monitor", "mcp__*")


def test_the_scripts_say_the_two_lines_with_the_file_first():
    text = grok_user.posix_script("/p/ping", "/s/seen.json")
    assert '"$ping" --guards-only --harness grok 2>/dev/null && exit 0' in text
    assert text.index('[ -e "$file" ] || exit 0') < text.index("MOXI_TURNS_GROK_HOST")
    assert text.index("MOXI_TURNS_GROK_HOST") < text.index("grep -Eq")


# -- a broken Moxi: the script, run for real -----------------------------------------------


@POSIX
@pytest.mark.parametrize("broken", ["missing", "crashing"])
@pytest.mark.parametrize(("removal_on", "nested_on", "code"), [
    (True, False, 2), (False, True, 2), (True, True, 2), (False, False, 1)])
def test_with_the_ping_broken_the_record_decides(tmp_path, broken, removal_on,
                                                 nested_on, code):
    env = grok_env(tmp_path)
    ping = tmp_path / "no-ping" if broken == "missing" else crashing_ping(tmp_path)
    grok_user.place(env, ping=str(ping), windows=False)
    record(removal_on=removal_on, nested_on=nested_on, env=env)
    done = run_hook(env)
    assert done.returncode == code, done.stderr
    line = first_line(done)
    hook = str(grok_user.hook_path(env))
    assert hook in line and str(ping) in line and "moxi install turns" in line
    if code == 2:
        assert "may be off now" in line and "refused" in line
    else:
        assert "goes on" in line
    assert done.stdout == ""


@POSIX
@pytest.mark.parametrize("broken", ["missing", "crashing"])
def test_with_the_ping_broken_and_no_record_or_an_unreadable_one_the_call_runs(
        tmp_path, broken):
    env = grok_env(tmp_path)
    ping = tmp_path / "no-ping" if broken == "missing" else crashing_ping(tmp_path)
    grok_user.place(env, ping=str(ping), windows=False)
    assert run_hook(env).returncode == 1
    path = record(removal_on=True, nested_on=True, env=env)
    path.chmod(0)
    try:
        if os.access(path, os.R_OK):
            pytest.skip("this account reads a file with no read permission")
        done = run_hook(env)
    finally:
        path.chmod(0o644)
    assert done.returncode == 1 and "goes on" in first_line(done)


@POSIX
@pytest.mark.parametrize("broken", ["missing", "crashing"])
def test_the_mark_or_a_hook_file_gone_lets_the_call_run_silently(tmp_path, broken):
    env = grok_env(tmp_path)
    ping = tmp_path / "no-ping" if broken == "missing" else crashing_ping(tmp_path)
    grok_user.place(env, ping=str(ping), windows=False)
    record(removal_on=True, nested_on=True, env=env)
    marked = run_hook({**env, grok_user.HOST_ENV: "1"})
    assert (marked.returncode, marked.stderr) == (0, "")
    grok_user.hook_path(env).unlink()
    gone = run_script(env)
    assert (gone.returncode, gone.stderr) == (0, "")


#: A refusal as the ping prints it, with nothing cmd reads as its own.
REFUSED = '{"decision": "deny"}'


@POSIX
def test_a_hook_file_gone_lets_the_call_run_though_the_ping_would_refuse(tmp_path):
    """An open Grok session keeps the hook it started with, so the script itself has to
    see that the file a refusal names is gone."""
    env = grok_env(tmp_path)
    marker = tmp_path / "ran"
    ping = program(tmp_path / "ping", f"#!/bin/sh\ncat >/dev/null\n: >'{marker}'\n"
                                      f"echo '{REFUSED}'\n")
    grok_user.place(env, ping=str(ping), windows=False)
    record(removal_on=True, nested_on=True, env=env)
    refused = run_hook(env)
    assert (refused.returncode, refused.stdout.strip()) == (0, REFUSED)
    marker.unlink()
    grok_user.hook_path(env).unlink()
    gone = run_script(env)
    assert (gone.returncode, gone.stdout, gone.stderr) == (0, "", "")
    assert not marker.exists()


@POSIX
@pytest.mark.parametrize("shell", ["sh", "dash", "bash"])
def test_the_hook_command_with_its_script_deleted_lets_the_call_run(tmp_path, shell):
    found = shutil.which(shell)
    if found is None:
        pytest.skip(f"no {shell} here")
    env = grok_env(tmp_path)
    grok_user.place(env, ping=str(tmp_path / "no-ping"), windows=False)
    record(removal_on=True, nested_on=True, env=env)
    grok_user.script_path(env).unlink()
    handler = json.loads(grok_user.hook_path(env).read_text())["hooks"]["PreToolUse"][0][
        "hooks"][0]
    done = subprocess.run([found, *handler["args"]], input="{}", capture_output=True,
                          text=True, timeout=30, env=env, check=False)
    assert done.returncode == 1, (shell, done.stderr)
    line = first_line(done)
    assert str(grok_user.hook_path(env)) in line and "goes on" in line


def test_no_path_of_the_hook_ends_with_two_but_the_records_refusal():
    """Read by its text, for a shell that isn't here: the `-c` text ends with 1 when the
    script can't be read, and the script exits 2 only after the record's grep."""
    args = grok_user.hook_command(Path("/h/hooks/moxi-turns.sh"), windows=False)[1]
    assert "exit 1" in args[1] and "exit 2" not in args[1]
    assert args[1].endswith('exec /bin/sh "$1"')
    text = grok_user.posix_script("/p", "/s")
    before, after = text.split("grep -Eq", 1)
    assert "exit 2" not in before and after.count("exit 2") == 1


@POSIX
def test_a_half_done_placing_or_removal_refuses_nothing(tmp_path):
    env = grok_env(tmp_path)
    grok_user.place(env, ping=str(tmp_path / "no-ping"), windows=False)
    record(removal_on=True, nested_on=True, env=env)
    # Placing: the script is written before the hook file.
    grok_user.hook_path(env).unlink()
    assert run_script(env).returncode == 0
    # Removal: the hook file goes first, then the script, then the record.
    grok_user.place(env, ping=str(tmp_path / "no-ping"), windows=False)
    grok_user.hook_path(env).unlink()
    assert run_script(env).returncode == 0
    grok_user.place(env, ping=str(tmp_path / "no-ping"), windows=False)
    seen.record_path(env).unlink()
    assert run_hook(env).returncode == 1


def long_env(root: Path, **extra) -> tuple[dict, str]:
    """An environment whose hook file has a path of `LONG_PATH` characters, and that path."""
    stem = str(root / "x" / ".grok" / "hooks" / "moxi-turns.json")
    pad = LONG_PATH - len(stem)
    assert pad >= 0
    env = {**os.environ, grok_user.GROK_HOME_ENV: str(root / ("x" * (pad + 1)) / ".grok"),
           **extra}
    Path(env[grok_user.GROK_HOME_ENV]).mkdir(parents=True)
    hook = str(grok_user.hook_path(env))
    assert len(hook) == LONG_PATH
    return env, hook


def assert_named_early(line: str, hook: str) -> None:
    assert line.index(hook) + len(hook) <= grok_user.NAMED_WITHIN_CHARS <= 200, line


def test_each_text_names_a_long_file_path_within_200_characters():
    hook = "/" + "x" * (LONG_PATH - 1)
    for text in (grok_user.REFUSAL, grok_user.UNCHECKED, grok_user.BROKEN):
        for quote in ("", '"'):
            named = f"{quote}{hook}{quote}"
            assert_named_early(text.format(file=named, ping="/p", why="w"), hook)


@POSIX
@pytest.mark.parametrize("removal_on", [True, False])
def test_the_script_names_a_long_file_path_within_200_characters(removal_on):
    from moxi_dev.testing import short_dir

    with short_dir("gk-") as root:
        env, hook = long_env(root)
        grok_user.place(env, ping=str(root / "no-ping"), windows=False)
        record(removal_on=removal_on, nested_on=False, env=env)
        done = run_hook(env)
        assert done.returncode == (2 if removal_on else 1)
        line = first_line(done)
        assert_named_early(line, hook)
        assert "moxi install turns" in line and str(root / "no-ping") in line
        assert ("may be off now" in line) is removal_on
        grok_user.script_path(env).unlink()
        gone = run_hook(env)
        assert gone.returncode == 1
        assert_named_early(first_line(gone), hook)


@pytest.mark.parametrize(("broken", "why"), [
    ("config", seen.STAND_IN_REASONS["removal"]),
    ("config-spawn", seen.STAND_IN_REASONS["no_nested_agents"]),
    ("judge", "turns could not check this call with guard turns.removal"),
    ("persons", "turns could not check this call with guard mine.guard"),
    ("wall", guards_ping.CANNOT_CHECK)])
def test_each_refusal_of_a_broken_turns_names_a_long_file_path_within_200_characters(
        turns_env, broken, why):
    from moxi_dev.testing import short_dir

    release = threading.Event()
    data, given = RM_CALL, {}
    with short_dir("gk-") as root:
        env, hook = long_env(root)
        env.pop(grok_user.HOST_ENV, None)
        record(removal_on=True, nested_on=True)
        if broken.startswith("config"):
            write_config(turns_env, "[guards\n")
            if broken == "config-spawn":
                data = payload("spawn_subagent", {"prompt": "p"}, session_id="child-1",
                               sessionId="child-1", subagentType="general")
        elif broken == "judge":
            given["guards"] = stub(removal_like(f"{ME}:judge_raise"))
        elif broken == "persons":
            given["guards"] = stub(persons(f"{ME}:judge_raise"))
        else:
            given.update(guards=stub(load_s=10, release=release), wait_s=1.5)
        try:
            reason = refusal(ping(data, env=env, **given))
        finally:
            release.set()
            for worker in threading.enumerate():
                if worker.name == "turns-guards-ping":
                    worker.join(5)
        assert_named_early(reason, hook)
        assert why in reason and "moxi install turns" in reason


@POSIX
def test_paths_with_awkward_characters_work(tmp_path, monkeypatch):
    odd = tmp_path / "a b 'q' %p &a $x Jörg Ж"
    env = grok_env(odd)
    monkeypatch.setenv("MOXI_TURNS_STATE_HOME", str(odd / "state"))
    env["MOXI_TURNS_STATE_HOME"] = str(odd / "state")
    marker = odd / "ran"
    ping = program(odd / "bin" / "ping it",
                   f"#!/bin/sh\ncat >/dev/null\n: > {shlex.quote(str(marker))}\n")
    grok_user.place(env, ping=str(ping), windows=False)
    assert run_hook(env).returncode == 0 and marker.exists()
    ping.unlink()
    record(removal_on=True, nested_on=False, env=env)
    done = run_hook(env)
    assert done.returncode == 2
    assert str(grok_user.hook_path(env)) in first_line(done)
    assert grok_user.placed_ping(env, windows=False) == str(ping)


# -- the Windows script --------------------------------------------------------------------

USER = "C:\\Users\\J\u00f6rg"
WIN_ENV = {"USERPROFILE": USER, "LOCALAPPDATA": USER + "\\AppData\\Local",
           "APPDATA": USER + "\\AppData\\Roaming"}
HOOKS = USER + "\\.grok\\hooks"


@pytest.mark.parametrize(("path", "env", "written"), [
    ("C:\\tools\\100% & more\\ping.exe", WIN_ENV, "C:\\tools\\100%% & more\\ping.exe"),
    (USER + "\\venv\\Scripts\\moxi-turns-ping.exe", WIN_ENV,
     "%USERPROFILE%\\venv\\Scripts\\moxi-turns-ping.exe"),
    (USER + "\\AppData\\Local\\moxi\\guards-seen.json", {"LOCALAPPDATA": WIN_ENV["LOCALAPPDATA"]},
     "%LOCALAPPDATA%\\moxi\\guards-seen.json"),
    (USER + "\\AppData\\Roaming\\m\\seen.json", {"APPDATA": WIN_ENV["APPDATA"]},
     "%APPDATA%\\m\\seen.json"),
    (USER + "\\.grok\\bin\\ping.exe", {}, "%~dp0..\\bin\\ping.exe"),
])
def test_each_windows_path_is_written_in_ascii(path, env, written):
    got = grok_user.cmd_path(path, HOOKS, env, short_name=lambda p: None)
    assert got == written and got.isascii()


def test_a_windows_path_falls_to_its_short_name_or_is_refused_by_name():
    path = "D:\\\u0416\u0451\\ping.exe"
    assert grok_user.cmd_path(path, HOOKS, WIN_ENV,
                              short_name=lambda p: "D:\\D0F1~1\\ping.exe") == \
        "D:\\D0F1~1\\ping.exe"
    with pytest.raises(grok_user.GrokHookError) as caught:
        grok_user.cmd_path(path, HOOKS, WIN_ENV, short_name=lambda p: None)
    assert path in str(caught.value)


def test_the_cmd_script_is_ascii_with_crlf_and_quotes_every_path_it_echoes():
    data = grok_user.cmd_script("%USERPROFILE%\\venv\\ping.exe", "%LOCALAPPDATA%\\s.json")
    text = data.decode("ascii")
    assert "\r\n" in text and "\n" not in text.replace("\r\n", "")
    assert text.startswith("@echo off\r\n")
    assert '"%ping%" --guards-only --harness grok 2>nul && exit /b 0' in text
    assert 'if not exist "%file%" exit /b 0' in text
    assert text.index('if not exist "%file%"') < text.index('"%ping%" --guards-only')
    assert "if defined MOXI_TURNS_GROK_HOST exit /b 0" in text
    assert '(findstr /c:"\\"removal\\": true" <"%seen%" >nul) 2>nul' in text
    assert '(findstr /c:"\\"no_nested_agents\\": true" <"%seen%" >nul) 2>nul' in text
    echoed = [line for line in text.split("\r\n") if line.startswith("echo ")]
    assert len(echoed) == 2 and all('"%file%"' in e and '"%ping%"' in e for e in echoed)


def test_placing_for_windows_writes_ascii_or_refuses_naming_the_path(tmp_path):
    env = {**grok_env(tmp_path), **WIN_ENV}
    data = grok_user.script_bytes(env, ping=USER + "\\venv\\ping.exe", windows=True,
                                  short_name=lambda p: None)
    assert data.decode("ascii").count("%USERPROFILE%\\venv\\ping.exe") == 1
    with pytest.raises(grok_user.GrokHookError) as caught:
        grok_user.place(env, ping="Q:\\\u0416\\ping.exe", windows=True,
                        short_name=lambda p: None)
    assert "Q:\\\u0416\\ping.exe" in str(caught.value)
    assert not grok_user.hooks_dir(env).exists()


@WINDOWS
@pytest.mark.parametrize("page", ["437", "65001"])
def test_the_cmd_script_runs_under_each_code_page(tmp_path, monkeypatch, page):
    odd = tmp_path / "a b & 100% J\u00f6rg \u0416"
    env = grok_env(odd)
    env["MOXI_TURNS_STATE_HOME"] = str(odd / "state")
    marker = tmp_path / "ran"
    ping = program(tmp_path / "bin" / "ping.cmd",
                   f'@echo off\r\nmore >nul\r\ntype nul > "{marker}"\r\nexit /b 0\r\n')
    grok_user.place(env, ping=str(ping))
    script = grok_user.script_path(env)
    assert script.read_bytes().isascii()

    codec = {"437": "cp437", "65001": "utf-8"}[page]
    # What cmd can print of the path: a letter the code page lacks comes out as `?`.
    hook = str(grok_user.hook_path(env)).encode(codec, "replace").decode(codec)

    def run() -> tuple[int, str]:
        # One string, so cmd gets the inner quotes as they are; /s takes the outer pair off.
        # A console of its own: `chcp` sets the page for every process on a console, and
        # tests that run beside this one share the runner's.
        done = subprocess.run(f'cmd /d /s /c "chcp {page} >nul && "{script}""',
                              input=json.dumps(payload("run_terminal_command")).encode(),
                              capture_output=True, timeout=60, env=env, check=False,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        return done.returncode, done.stderr.decode(codec, "replace")

    code, said = run()
    assert code == 0 and marker.exists(), said
    ping.unlink()
    for ping_path in (ping, Path(sys.executable)):
        # A ping that is missing, then a program that is there and ends badly.
        grok_user.place(env, ping=str(ping_path))
        record(removal_on=True, nested_on=False, env=env)
        code, said = run()
        assert code == 2 and hook in said.splitlines()[0], said
        seen.record_path(env).unlink()
        code, said = run()
        assert code == 1 and hook in said.splitlines()[0], said


@WINDOWS
def test_the_cmd_script_lets_the_call_run_once_the_hook_file_is_gone(tmp_path):
    env = grok_env(tmp_path / "a b & 100%")
    marker = tmp_path / "ran"
    ping = program(tmp_path / "bin" / "ping.cmd",
                   f'@echo off\r\nmore >nul\r\ntype nul > "{marker}"\r\n'
                   f"echo {REFUSED}\r\nexit /b 0\r\n")
    grok_user.place(env, ping=str(ping))
    record(removal_on=True, nested_on=True, env=env)

    def run() -> subprocess.CompletedProcess:
        return subprocess.run(f'cmd /d /s /c ""{grok_user.script_path(env)}""',
                              input=json.dumps(payload("run_terminal_command")),
                              capture_output=True, text=True, timeout=60, env=env,
                              check=False)

    refused = run()
    assert (refused.returncode, refused.stdout.strip()) == (0, REFUSED), refused.stderr
    marker.unlink()
    grok_user.hook_path(env).unlink()
    gone = run()
    assert (gone.returncode, gone.stdout, gone.stderr) == (0, "", "")
    assert not marker.exists()


# -- the ping on Grok's payload ------------------------------------------------------------


def ping(data, *, code: int = 0, **kwargs) -> dict | None:
    out = io.StringIO()
    stream = io.StringIO(data if isinstance(data, str) else json.dumps(data))
    assert guards_ping.run("grok", stream=stream, out=out, **kwargs) == code
    text = out.getvalue()
    return json.loads(text) if text.strip() else None


def test_a_covered_call_is_refused_and_a_safe_one_passes(turns_env):
    write_config(turns_env, "[guards]\nremoval = true\n")
    reason = removal.HARNESS_REASONS["grok"]["T"]
    assert refusal(ping(payload("run_terminal_command", {"command": RM}))) == reason
    assert refusal(ping(payload("monitor", {"command": RM}))) == reason
    assert ping(payload("run_terminal_command", {"command": "ls"})) is None


#: A subagent's call in Grok's payload: its own session, and the type it was started as.
CHILD = {"session_id": "child-1", "sessionId": "child-1", "subagentType": "generalPurpose",
         "agent_type": "generalPurpose"}


@pytest.mark.parametrize("child", [{}, CHILD])
def test_the_cursor_sets_shell_is_refused_and_a_safe_one_passes(turns_env, child):
    write_config(turns_env, "[guards]\nremoval = true\n")
    reason = removal.HARNESS_REASONS["grok"]["T"]
    rm = {"command": RM, "working_directory": "/work", "description": "d"}
    assert refusal(ping(payload("Shell", rm, **child))) == reason
    assert ping(payload("Shell", {**rm, "command": "ls"}, **child)) is None
    # The tool set's other tools are not shells.
    assert ping(payload("Write", {"path": "/work/a", "contents": RM}, **child)) is None


def test_the_cursor_sets_task_is_judged_as_a_subagents_spawn(turns_env):
    write_config(turns_env, "[guards]\nno_nested_agents = true\n")
    spawn = {"description": "d", "prompt": "p", "subagent_type": "generalPurpose"}
    assert refusal(ping(payload("Task", spawn, **CHILD))) == NO_NESTED_AGENTS_DENY
    assert ping(payload("Task", spawn)) is None


def test_the_matcher_selects_the_cursor_sets_names_and_the_normal_ones(tmp_path):
    match = grok_user.wanted_hook(grok_env(tmp_path), windows=False)[
        "hooks"]["PreToolUse"][0]["matcher"]
    for tool in ("Shell", "Task", "monitor", "run_terminal_command", "spawn_subagent"):
        assert grok_user.selects(match, tool), tool
    for tool in ("AskQuestion", "Read", "Write", "shell", "task"):
        assert not grok_user.selects(match, tool), tool


def test_camel_case_alone_is_read():
    data = {"sessionId": "s-1", "toolName": "run_terminal_command",
            "toolInput": {"command": RM}}
    p = guards_ping.GrokPing(env={})
    assert p.fields(data)["tool_name"] == "run_terminal_command"
    assert p.fields(data)["tool_input"] == {"command": RM}


def test_a_subagents_spawn_is_judged_as_a_subagents(turns_env):
    write_config(turns_env, "[guards]\nno_nested_agents = true\n")
    spawn = {"description": "d", "prompt": "p"}
    child = payload("spawn_subagent", spawn, session_id="child-1", sessionId="child-1",
                    subagentType="general", agent_type="general")
    assert refusal(ping(child)) == NO_NESTED_AGENTS_DENY
    assert ping(payload("spawn_subagent", spawn)) is None


@pytest.mark.parametrize("stamp", ["run_limit", "tools", "refuse"])
def test_an_inherited_stamp_refuses_nothing(turns_env, stamp):
    values = {"run_limit": (run_limit.RUN_LIMIT_ENV, run_limit.run_limit_stamp(60, 5)),
              "tools": (tool_list.TOOLS_ENV, tool_list.stamp(["Read"], None)),
              "refuse": (tool_list.REFUSE_ENV,
                         tool_list.refuse_stamp([("child-1", ["run_terminal_command"])]))}
    name, value = values[stamp]
    env = {**os.environ, name: value}
    data = payload("run_terminal_command", {"command": "ls"})
    assert ping(data, env=env) is None
    p = guards_ping.GrokPing(env=env)
    assert name not in p.env
    if stamp == "run_limit":
        # The same stamp refuses a Codex call: it is the drop that lets the call run.
        codex = io.StringIO()
        guards_ping.run("codex", stream=io.StringIO(json.dumps(payload("Bash", {
            "command": "ls"}))), out=codex, env=env)
        assert refusal(json.loads(codex.getvalue())) is not None


def test_no_tool_name_ends_it_with_no_answer(turns_env):
    assert ping({"session_id": "s-1"}, code=guards_ping.NO_ANSWER) is None
    assert ping("not json", code=guards_ping.NO_ANSWER) is None


def test_the_ping_command_takes_grok(turns_env):
    write_config(turns_env, "[guards]\nremoval = true\n")
    code = ("import sys; from moxi_turns.codex_hooks import main; "
            "raise SystemExit(main(sys.argv[1:]))")
    # A cold start on a busy Windows machine can outlast the ping's own 8 seconds.
    done = subprocess.run(
        [sys.executable, "-c", code, "--guards-only", "--harness", "grok", "--wait-s", "50"],
        input=json.dumps(payload("run_terminal_command", {"command": RM})),
        capture_output=True, text=True, timeout=60,
        env={**os.environ, run_limit.RUN_LIMIT_ENV: run_limit.run_limit_stamp(60, 5)})
    assert done.returncode == 0, done.stderr
    assert refusal(json.loads(done.stdout)) == removal.HARNESS_REASONS["grok"]["T"]
    done = subprocess.run([sys.executable, "-c", code, "--guards-only", "--harness", "grok"],
                          input="{}", capture_output=True, text=True, timeout=60,
                          env=dict(os.environ))
    assert done.returncode != 0 and done.stdout == ""


# -- the mark: only a guard's own refusal stops a call -------------------------------------


def judge_hang(call):
    time.sleep(30)


def judge_raise(call):
    raise RuntimeError("judge broke")


def judge_deny(call):
    return Deny("the judge's own no")


def judge_pass(call):
    return None


def stub(*founds: Found, max_wait: int = 3000, load_s: float = 0.0,
         release: threading.Event | None = None) -> GuardRunner:
    def load(on):
        if load_s:
            (release or threading.Event()).wait(load_s)
        return Loaded(on=tuple(On(f, ("list",)) for f in founds))

    return GuardRunner("grok", settings=lambda: ([], max_wait), load=load,
                       record=lambda *a: None, clear=lambda k: None, watched=False)


def removal_like(judge: str) -> Found:
    g = Guard(name="removal", calls={"grok": ("run_terminal_command",)}, who="any",
              match={"command": r"\brm\b"}, judge=judge)
    return Found("turns.removal", g, "module", module="turns")


def persons(judge: str) -> Found:
    g = Guard(name="mine", calls={"grok": ("run_terminal_command",)}, judge=judge,
              on_error="deny")
    return Found("mine.guard", g, "module", module="mine")


def marked(*, on: bool) -> dict:
    env = {k: v for k, v in os.environ.items() if k != grok_user.HOST_ENV}
    return {**env, grok_user.HOST_ENV: "1"} if on else env


RM_CALL = payload("run_terminal_command", {"command": RM})


@pytest.mark.parametrize("make", [
    lambda: stub(removal_like(f"{ME}:judge_hang"), max_wait=200),
    lambda: stub(removal_like(f"{ME}:judge_raise")),
    lambda: stub(removal_like(f"{ME}_no_such_module:judge")),
    lambda: stub(persons(f"{ME}:judge_raise")),
    lambda: stub(persons(f"{ME}:judge_hang"), max_wait=200),
], ids=["hangs", "raises", "doesnt-load", "persons-on-error-deny", "persons-hangs"])
def test_with_the_mark_a_broken_judge_lets_the_call_run(turns_env, tmp_path, make):
    env = marked(on=True)
    assert refusal(ping(RM_CALL, guards=make(), env=env)) is None
    # Without the mark the same break refuses, and names the one file to delete.
    env = {**marked(on=False), grok_user.GROK_HOME_ENV: str(tmp_path / "g")}
    reason = refusal(ping(RM_CALL, guards=make(), env=env))
    assert reason is not None and str(tmp_path / "g" / "hooks" / "moxi-turns.json") in reason
    assert "Why: turns could not check this call" in reason


def test_with_the_mark_a_judges_own_refusal_holds(turns_env):
    for guards in (stub(removal_like(f"{ME}:judge_deny")),
                   stub(removal_like(f"{ME}:judge_raise"), persons(f"{ME}:judge_deny"))):
        assert refusal(ping(RM_CALL, guards=guards, env=marked(on=True))) == \
            "the judge's own no"
    assert refusal(ping(RM_CALL, guards=stub(removal_like(f"{ME}:judge_deny")),
                        env=marked(on=False))) == "the judge's own no"


def test_with_the_mark_a_config_that_wont_read_and_its_stand_ins_pass(turns_env, tmp_path):
    write_config(turns_env, "[guards\n")
    record(removal_on=True, nested_on=True)
    assert refusal(ping(RM_CALL, env=marked(on=True))) is None
    env = {**marked(on=False), grok_user.GROK_HOME_ENV: str(tmp_path / "g")}
    reason = refusal(ping(RM_CALL, env=env))
    assert reason.endswith(f"Why: {seen.STAND_IN_REASONS['removal']}")
    assert str(tmp_path / "g" / "hooks" / "moxi-turns.json") in reason


def test_with_the_mark_the_wall_lets_the_call_run(turns_env):
    record(removal_on=True, nested_on=False)
    release = threading.Event()
    try:
        t0 = time.monotonic()
        assert refusal(ping(RM_CALL, wait_s=1.5, env=marked(on=True),
                            guards=stub(load_s=10, release=release))) is None
        reason = refusal(ping(RM_CALL, wait_s=1.5, env=marked(on=False),
                              guards=stub(load_s=10, release=release)))
        assert reason.endswith(f"Why: {guards_ping.CANNOT_CHECK}")
        assert "moxi-turns.json" in reason
        assert time.monotonic() - t0 < 8
    finally:
        release.set()
        for worker in threading.enumerate():
            if worker.name == "turns-guards-ping":
                worker.join(5)


def test_the_acp_profile_carries_the_mark():
    from moxi_turns.acp import grok

    assert grok.PROFILE.spawn_env[grok_user.HOST_ENV] == "1"
    assert grok.PROFILE.spawn_env["GROK_DISABLE_AUTOUPDATER"] == "1"


def test_the_mark_is_scrubbed_from_what_a_launch_inherits():
    from moxi_turns import module

    assert grok_user.HOST_ENV in module.INTERNAL_ENV
    assert grok_user.HOST_ENV in module.SESSION_ENV


# -- placing and removal -------------------------------------------------------------------


@POSIX
def test_placing_twice_changes_nothing_and_leaves_other_files(tmp_path):
    env = grok_env(tmp_path)
    base = Path(env[grok_user.GROK_HOME_ENV])
    (base / "hooks").mkdir()
    (base / "hooks" / "mine.json").write_text('{"hooks": {}}')
    (base / "config.toml").write_text("[ui]\n")
    before = files_of(base)
    first = grok_user.place(env, ping="/p/ping")
    stamps = {p: p.stat().st_mtime_ns for p in (base / "hooks").iterdir()}
    second = grok_user.place(env, ping="/p/ping")
    assert first.startswith("placed") and second.startswith("turns' Grok guards hook is in")
    notice = "When you run grok by hand, it asks once in each new folder whether you trust it"
    assert first.endswith(notice) and second.endswith(notice)
    assert {p: p.stat().st_mtime_ns for p in (base / "hooks").iterdir()} == stamps
    after = files_of(base)
    assert {k: v for k, v in after.items()
            if k not in ("hooks/moxi-turns.json", "hooks/moxi-turns.sh")} == before


@pytest.mark.parametrize("grok_here", [True, False])
def test_removal_takes_the_two_files_and_the_record_and_nothing_else(
        tmp_path, monkeypatch, grok_here):
    env = grok_env(tmp_path)
    base = Path(env[grok_user.GROK_HOME_ENV])
    (base / "sessions").mkdir()
    (base / "sessions" / "a.jsonl").write_text("{}\n")
    (base / "hooks").mkdir()
    (base / "hooks" / "mine.json").write_text('{"hooks": {}}')
    before = files_of(base)
    if grok_here:
        monkeypatch.setattr(grok_user, "find_program", lambda env=None: "/bin/grok")
    grok_user.place(env, ping="/p/ping", windows=False)
    (base / "hooks" / "moxi-turns.cmd").write_text("old")
    rec = record(removal_on=True, nested_on=False, env=env)
    lines = grok_user.remove(env)
    assert len(lines) == 2 and not rec.exists()
    assert files_of(base) == before
    assert grok_user.remove(env) == []


def test_setup_without_grok_or_old_files_writes_nothing_and_makes_no_hook_dir(
        tmp_path, monkeypatch, capsys):
    base = tmp_path / "nowhere" / ".grok"
    monkeypatch.setenv(grok_user.GROK_HOME_ENV, str(base))
    assert harness_setup._grok_step() is False
    assert f"turns: {grok_user.SKIPPED}" in capsys.readouterr().out
    assert "no Grok guards hook placed" in grok_user.SKIPPED
    assert not base.exists() and not base.parent.exists()


def test_setup_with_grok_but_no_grok_dir_yet_makes_no_hook(tmp_path, monkeypatch, capsys):
    base = tmp_path / ".grok"
    monkeypatch.setenv(grok_user.GROK_HOME_ENV, str(base))
    monkeypatch.setattr(grok_user, "find_program", lambda env=None: "/bin/grok")
    assert harness_setup._grok_step() is False
    out = capsys.readouterr().out
    assert "no Grok guards hook placed" in out and "Run grok once" in out
    assert "runs the ping" not in out
    assert not base.exists()


@POSIX
@pytest.mark.parametrize("grok_here", [True, False])
def test_setup_places_and_runs_the_hook_and_leaves_a_record(
        turns_env, tmp_path, monkeypatch, capsys, grok_here):
    base = tmp_path / ".grok"
    base.mkdir()
    monkeypatch.setenv(grok_user.GROK_HOME_ENV, str(base))
    if grok_here:
        monkeypatch.setattr(grok_user, "find_program", lambda env=None: "/bin/grok")
    else:
        # Only turns' old files are there: setup rewrites them.
        (base / "hooks").mkdir()
        (base / "hooks" / "moxi-turns.json").write_text("{}")
    monkeypatch.setenv(grok_user.HOST_ENV, "1")
    assert not seen.record_path().exists()
    assert harness_setup._grok_step() is False, capsys.readouterr().err
    out = capsys.readouterr().out
    assert grok_user.TRUST_LINE in out and "runs the ping" in out
    assert seen.read_record() is not None
    assert json.loads((base / "hooks" / "moxi-turns.json").read_text()) == \
        grok_user.wanted_hook()


@POSIX
def test_setup_fails_the_step_when_the_hook_doesnt_end_with_0(
        tmp_path, monkeypatch, capsys):
    base = tmp_path / ".grok"
    base.mkdir()
    monkeypatch.setenv(grok_user.GROK_HOME_ENV, str(base))
    monkeypatch.setattr(grok_user, "find_program", lambda env=None: "/bin/grok")
    monkeypatch.setattr(grok_user, "ping_path", lambda: tmp_path / "no-ping")
    assert harness_setup._grok_step() is True
    err = capsys.readouterr().err
    assert "doesn't run" in err and "goes on unchecked" in err


def test_an_uninstall_that_cant_remove_the_hook_names_the_file(tmp_path, monkeypatch,
                                                               capsys):
    from moxi_turns import codex_user, opencode_plugin, pi_setup

    monkeypatch.setenv(grok_user.GROK_HOME_ENV, str(tmp_path / ".grok"))
    for module in (codex_user, opencode_plugin, pi_setup):
        monkeypatch.setattr(module, "remove", lambda env=None: [])
    monkeypatch.setattr(codex_user, "take_switches", lambda env=None: ([], []))

    def fail(env=None):
        raise OSError("read-only")

    monkeypatch.setattr(grok_user, "remove", fail)
    assert harness_setup.teardown() == 1
    err = capsys.readouterr().err
    assert "--skip-teardown" in err and str(tmp_path / ".grok" / "hooks" /
                                            "moxi-turns.json") in err


# -- grok_points ---------------------------------------------------------------------------


@POSIX
def test_points_read_the_files_and_the_ping_and_start_no_process(turns_env, tmp_path,
                                                                 monkeypatch):
    env = grok_env(tmp_path)
    monkeypatch.setattr(subprocess, "Popen", None)
    got = grok_user.grok_points(env)
    assert got["pre"] is False and got["after"] is False and "is not in" in got["reason"]
    ping_file = program(tmp_path / "bin" / "ping", "#!/bin/sh\nexit 0\n")
    grok_user.place(env, ping=str(ping_file))
    assert grok_user.grok_points(env) == {"pre": True, "after": False, "reason": ""}
    ping_file.unlink()
    got = grok_user.grok_points(env)
    assert got["pre"] is False and str(ping_file) in got["reason"]


@POSIX
def test_points_name_a_guard_on_whose_tool_the_matcher_lacks(turns_env, tmp_path):
    import moxi_turns

    env = grok_env(tmp_path)
    ping_file = program(tmp_path / "bin" / "ping", "#!/bin/sh\nexit 0\n")
    grok_user.place(env, ping=str(ping_file))
    hook = grok_user.hook_path(env)
    data = json.loads(hook.read_text())
    data["hooks"]["PreToolUse"][0]["matcher"] = "spawn_subagent"
    hook.write_text(json.dumps(data))
    write_config(turns_env, "[guards]\nremoval = true\n")
    assert moxi_turns.grok_points(env) == {"pre": True, "after": False,
                                           "reason": "turns.removal"}


# -- the doctor ----------------------------------------------------------------------------


def fake_grok(tmp_path: Path, answer: object | None = None, *, mode: str = "json") -> str:
    """A stand-in `grok` whose `inspect --json` prints `answer`, hangs, or prints text."""
    answer_file = tmp_path / "inspect.json"
    answer_file.write_text(json.dumps(answer) if answer is not None else "")
    body = {"json": f"cat '{answer_file}'", "hang": "exec sleep 30",
            "text": "echo 'no json here'", "fail": "echo broke >&2; exit 4"}[mode]
    return str(program(tmp_path / "fakebin" / "grok", f"#!/bin/sh\n{body}\n"))


def inspect_answer(env, matcher=None, *, managed: bool = False) -> dict:
    hook = {"event": "pre_tool_use", "hookType": "command", "target": "/bin/sh",
            "source": {"type": "user", "path": str(grok_user.hooks_dir(env))},
            "matcher": matcher or grok_user.placed_matcher(env),
            "waitsForFolderTrust": True}
    data = {"hooks": [hook], "permissions": {"enforced": []}}
    if managed:
        data["permissions"]["enforced"].append(
            {"setting": "nonManagedHooks", "enabled": False, "source": "/etc/grok/req.toml"})
    return data


@pytest.fixture
def placed(turns_env, tmp_path, monkeypatch):
    env = grok_env(tmp_path)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    grok_user.place(env)
    return env


def with_grok(monkeypatch, path):
    monkeypatch.setattr(grok_user, "find_program", lambda env=None: path)


def test_the_row_is_off_where_grok_isnt_installed(placed):
    row = grok_user.row(placed)
    assert row.state == "off" and grok_user.NOT_INSTALLED in row.detail
    assert grok_user.run_row(placed).state == "off"


@POSIX
def test_the_row_passes_when_grok_lists_the_current_hook(placed, tmp_path, monkeypatch):
    with_grok(monkeypatch, fake_grok(tmp_path, inspect_answer(placed)))
    row = grok_user.row(placed)
    assert row.state == "ok", row
    assert "/hooks" in row.detail and grok_user.UNSEEN in row.detail


@pytest.mark.parametrize("missing", [grok_user.hook_path, grok_user.script_path])
def test_the_row_fails_when_a_file_is_missing(placed, monkeypatch, missing):
    with_grok(monkeypatch, "stand-in-grok")
    path = missing(placed)
    path.unlink()
    row = grok_user.row(placed)
    assert row.state == "fail" and str(path) in row.detail
    _remedy(row, "Turns' Grok hook or its script is missing, so Grok runs every call unguarded",
            "Install turns again so it places the Grok hook; if Grok has never run here, run grok once first")


@POSIX
def test_the_row_fails_when_grok_doesnt_list_it(placed, tmp_path, monkeypatch):
    with_grok(monkeypatch, fake_grok(tmp_path, {"hooks": []}))
    row = grok_user.row(placed)
    assert row.state == "fail" and "doesn't list" in row.detail
    _remedy(row, "Grok does not list turns' hook, so every call runs unguarded",
            "Install turns again so it places the Grok hook")


@POSIX
def test_the_row_fails_naming_the_tools_of_a_guard_on_it_doesnt_name(
        placed, turns_env, tmp_path, monkeypatch):
    hook = grok_user.hook_path(placed)
    data = json.loads(hook.read_text())
    data["hooks"]["PreToolUse"][0]["matcher"] = "spawn_subagent"
    hook.write_text(json.dumps(data))
    write_config(turns_env, "[guards]\nremoval = true\n")
    with_grok(monkeypatch, fake_grok(tmp_path, inspect_answer(placed)))
    row = grok_user.row(placed)
    assert row.state == "fail"
    assert "turns.removal (run_terminal_command, monitor, Shell)" in row.detail
    _remedy(row, "Turns' Grok hook leaves out tools that guards cover, so calls to them run unguarded",
            "Install turns again so its Grok hook covers every guarded tool")


@POSIX
def test_the_row_warns_when_the_hook_is_out_of_date(placed, tmp_path, monkeypatch):
    script = grok_user.script_path(placed)
    script.write_bytes(script.read_bytes().replace(b"# turns'", b"# older turns'", 1))
    with_grok(monkeypatch, fake_grok(tmp_path, inspect_answer(placed)))
    row = grok_user.row(placed)
    assert row.state == "warn" and "out of date" in row.detail
    _remedy(row, "Turns' Grok hook files are out of date",
            "Install turns again so it rewrites the Grok hook")


@pytest.mark.parametrize("grok_answers", [True, False])
def test_the_row_distinguishes_an_unknown_hook_version_from_stale_files(
        placed, monkeypatch, grok_answers):
    with_grok(monkeypatch, "stand-in-grok")

    def missing_ping():
        raise FileNotFoundError("no ping in this install")

    def inspect(program, **kwargs):
        if not grok_answers:
            raise grok_user.GrokHookError("no inspect result")
        return inspect_answer(placed)

    monkeypatch.setattr(grok_user, "ping_path", missing_ping)
    monkeypatch.setattr(grok_user, "inspect", inspect)
    row = grok_user.row(placed)
    assert row.state == "warn" and "no ping in this install" in row.detail
    if grok_answers:
        problem = "Turns could not tell whether its Grok hook files are up to date"
    else:
        assert "could not ask Grok" in row.detail
        problem = ("Grok could not be asked, and turns could not tell whether its hook "
                   "files are up to date")
    _remedy(row, problem, "Fix what the details name, then install turns again", command=None)


def test_the_row_still_offers_install_when_grok_cannot_answer_but_the_files_are_stale(
        placed, monkeypatch, tmp_path):
    with_grok(monkeypatch, str(tmp_path / "gone" / "grok"))
    script = grok_user.script_path(placed)
    script.write_bytes(script.read_bytes() + b"\n")
    row = grok_user.row(placed)
    assert row.state == "warn" and "out of date" in row.detail
    _remedy(row, "Grok could not be asked and the hook files are out of date",
            "Install turns again so it rewrites the Grok hook")


@POSIX
def test_the_row_fails_under_a_managed_hooks_only_policy(placed, tmp_path, monkeypatch):
    with_grok(monkeypatch, fake_grok(tmp_path, inspect_answer(placed, managed=True)))
    row = grok_user.row(placed)
    assert row.state == "fail" and "/etc/grok/req.toml" in row.detail
    assert "no install fixes it" in row.detail
    _remedy(row, "A policy lets Grok run managed hooks only, so turns' hook never runs",
            "Ask whoever manages that policy to allow hooks other than managed ones",
            command=None)


@POSIX
@pytest.mark.parametrize("mode", ["hang", "text", "fail"])
def test_a_grok_that_hangs_prints_no_json_or_fails_never_raises(placed, tmp_path,
                                                                monkeypatch, mode):
    with_grok(monkeypatch, fake_grok(tmp_path, mode=mode))
    t0 = time.monotonic()
    row = grok_user.row(placed, timeout_s=1.0)
    assert time.monotonic() - t0 < 10
    assert row.state == "warn" and "could not ask Grok" in row.detail
    _remedy(row, "Grok could not be asked whether it lists turns' hook",
            "Try the turns checks again", command="moxi doctor turns")


def test_a_grok_that_isnt_there_never_raises(placed, monkeypatch, tmp_path):
    with_grok(monkeypatch, str(tmp_path / "gone" / "grok"))
    row = grok_user.row(placed)
    assert row.state == "warn"
    _remedy(row, "Grok could not be asked whether it lists turns' hook",
            "Try the turns checks again", command="moxi doctor turns")


@POSIX
def test_the_run_row_runs_the_hook_and_fails_with_its_own_line(placed, tmp_path,
                                                               monkeypatch):
    with_grok(monkeypatch, fake_grok(tmp_path, inspect_answer(placed)))
    monkeypatch.setenv(grok_user.HOST_ENV, "1")
    row = grok_user.run_row(placed)
    assert row.state == "ok", row
    grok_user.place(placed, ping=str(tmp_path / "no-ping"))
    row = grok_user.run_row(placed)
    assert row.state == "fail" and "goes on unchecked" in row.detail
    _remedy(row, "Turns' Grok hook could not run its guards, so calls go on unchecked",
            "Install turns again so it rewrites the Grok hook")


def test_the_run_row_suggests_retrying_after_a_timeout(placed, monkeypatch):
    with_grok(monkeypatch, "stand-in-grok")

    def timed_out(*args, **kwargs):
        raise subprocess.TimeoutExpired("stand-in-grok", grok_user.TIMEOUT_S)

    monkeypatch.setattr(grok_user, "run_hook", timed_out)
    row = grok_user.run_row(placed)
    assert row.state == "fail" and "did not end within" in row.detail
    _remedy(row, "Turns' Grok hook did not finish in time, so calls can go on unchecked",
            "Try the turns checks again", command="moxi doctor turns")


def test_the_run_row_names_a_hook_file_that_cannot_be_run(placed, monkeypatch):
    with_grok(monkeypatch, "stand-in-grok")
    grok_user.hook_path(placed).write_text("not json")
    row = grok_user.run_row(placed)
    assert row.state == "fail" and "doesn't hold turns' hook" in row.detail
    _remedy(row, "Turns found no hook it can run in its Grok hook file",
            "Install turns again so it rewrites the Grok hook")


def test_the_run_row_names_a_hook_that_cannot_start(placed, monkeypatch):
    with_grok(monkeypatch, "stand-in-grok")

    def no_start(*args, **kwargs):
        raise OSError("could not start the program")

    monkeypatch.setattr(grok_user, "run_hook", no_start)
    row = grok_user.run_row(placed)
    assert row.state == "fail" and "can't be run" in row.detail
    _remedy(row, "Turns' Grok hook could not be started, so calls can go on unchecked",
            "Install turns again so it rewrites the Grok hook")


@pytest.mark.parametrize(("stderr", "problem"), [
    ("call refused", "Turns' Grok hook refuses calls, because its guards cannot run"),
    ("script error", "Turns' Grok hook ended with an error, so Grok may refuse calls or run them unchecked"),
])
def test_the_run_row_reports_a_hook_that_exits_with_an_error(placed, monkeypatch, stderr, problem):
    with_grok(monkeypatch, "stand-in-grok")
    monkeypatch.setattr(grok_user, "run_hook", lambda *args, **kwargs:
                        subprocess.CompletedProcess(["stand-in-grok"], 2, "", stderr))
    row = grok_user.run_row(placed)
    assert row.state == "fail" and f"ended with 2: {stderr}" in row.detail
    _remedy(row, problem, "Install turns again so it rewrites the Grok hook")


def test_the_doctor_shows_the_rows_after_pis_and_counts_grok_in_the_guard_rows():
    from moxi_turns import doctor

    assert doctor.ADAPTER_ROWS.index("moxi_turns.grok_user:rows") == \
        doctor.ADAPTER_ROWS.index("moxi_turns.pi_setup:rows") + 1
    assert doctor.GUARD_PLUGINS["grok"] == "moxi_turns.grok_user:is_placed"
    assert doctor.GUARD_SETUPS["grok"] == "moxi_turns.grok_user"
    assert [row.name for row in grok_user.rows()] == [grok_user.ROW, grok_user.RUN_ROW]


@POSIX
def test_the_guard_rows_say_where_a_guard_runs_in_grok(placed, turns_env, monkeypatch):
    from moxi_turns import doctor

    with_grok(monkeypatch, "/bin/grok")
    write_config(turns_env, "[guards]\nremoval = true\nquestion_mode = true\n")
    rows = {row.name: row for row in doctor._guards(None)}
    assert "grok behind the hook" in rows["guards"].detail
    left = rows["guard turns.question-mode: grok"]
    assert "leaves it out" in left.detail
